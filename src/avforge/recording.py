"""! @brief Optional FFmpeg-backed compressed passthrough recording through PyAV."""

import errno
import importlib
import os
import re
import shutil
from fractions import Fraction
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Protocol, cast

from .media import EncodedPacket, PixelFormat, TimestampDomain, VideoFormat

_TIME_BASE = Fraction(1, 1_000_000_000)
_START_CODE = re.compile(rb"\x00\x00\x00?\x01([^\x00])", re.DOTALL)


class _Packet(Protocol):
    """! @brief An external PyAV packet."""

    stream: object
    time_base: Fraction
    pts: int
    dts: int
    is_keyframe: bool


class _Container(Protocol):
    """! @brief The PyAV output container operations used by this adapter."""

    def add_mux_stream(self, codec_name: str, rate: Fraction | None, **kwargs: int) -> object:
        """! @brief Create a stream for pre-encoded media.
        @param codec_name FFmpeg codec name.
        @param rate Nominal frame rate in Hz or None.
        @param kwargs Video dimension properties.
        @return Opaque output stream.
        """
        ...

    def mux(self, packet: _Packet) -> None:
        """! @brief Write an existing encoded packet.
        @param packet Encoded access unit with container timing.
        """
        ...

    def close(self) -> None:
        """! @brief Complete the container and release PyAV resources."""
        ...


class _PyAV(Protocol):
    """! @brief Minimal optional PyAV dependency boundary."""

    def open(self, file: BinaryIO, *, mode: str, format: str) -> _Container:
        """! @brief Open a file for muxing.
        @param file Exclusive output stream.
        @param mode Access mode.
        @param format FFmpeg container name.
        @return Output muxer.
        """
        ...

    def Packet(self, data: bytes) -> _Packet:
        """! @brief Wrap compressed payload.
        @param data Encoded access unit.
        @return Muxable media packet.
        """
        ...


def _load_muxer() -> _PyAV:
    try:
        return cast(_PyAV, importlib.import_module("av"))
    except ImportError as error:
        raise RuntimeError("Recording requires PyAV. Install libAVForge[record].") from error


class Recorder:
    """! @brief Synchronous timestamped muxing of compressed video to a new file."""

    def __init__(
        self, path: Path, video: VideoFormat, min_free_bytes: int = 16 * 1024 * 1024
    ) -> None:
        """! @brief Create an exclusive output and configure its compressed stream.
        @param path New .ts path for H.264 or .nut path for MJPEG.
        @param video Negotiated source format.
        @param min_free_bytes Minimum free filesystem space to keep available.
        """
        profiles = {
            PixelFormat.H264: ("h264", "mpegts", ".ts"),
            PixelFormat.MJPEG: ("mjpeg", "nut", ".nut"),
        }
        profile = profiles.get(video.pixel_format)
        if profile is None:
            raise ValueError("Recording requires H.264 or MJPEG camera output")
        codec, container_name, suffix = profile
        if path.suffix.lower() != suffix or min_free_bytes < 0:
            raise ValueError(f"{codec} recording requires {suffix} and a nonnegative reserve")
        self.path = path
        self.video = video
        self._reserve = min_free_bytes
        self._av = _load_muxer()
        self._first: int | None = None
        self._last: int | None = None
        self._domain: TimestampDomain | None = None
        self._closed = False
        self._failed = False
        self._space_check(0)
        self._file = path.open("xb")
        container = None
        try:
            container = self._av.open(self._file, mode="w", format=container_name)
            self._stream = container.add_mux_stream(
                codec, rate=video.fps, width=video.width, height=video.height
            )
        except BaseException:
            try:
                if container is not None:
                    container.close()
            finally:
                self._file.close()
                path.unlink()
            raise
        self._container = container

    def _space_check(self, payload_bytes: int) -> None:
        if shutil.disk_usage(self.path.parent).free < self._reserve + payload_bytes:
            raise OSError(errno.ENOSPC, "Recording filesystem reserve reached", self.path)

    def __enter__(self) -> "Recorder":
        """! @brief Enter the recording context.
        @return Open recorder.
        """
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """! @brief Finalize recording at context exit.
        @param exc_type Exception class, if any.
        @param exc Exception value, if any.
        @param traceback Exception traceback, if any.
        """
        try:
            self.close()
        except Exception as error:
            if exc is None:
                raise
            exc.add_note(f"Recording finalization also failed: {error}")

    def write(self, value: EncodedPacket) -> None:
        """! @brief Mux a complete access unit using its acquisition timestamp.
        @param value Encoded input from the configured stream.
        """
        if self._closed or self._failed:
            raise ValueError("Recorder is closed or failed")
        if value.format != self.video or not value.data:
            raise ValueError("Packet does not match the recording stream")
        if self._domain is not None and value.timestamp.domain != self._domain:
            raise ValueError("Recording timestamp domain changed")
        if self._last is not None and value.timestamp.ns <= self._last:
            raise ValueError("Recording timestamps must increase")
        keyframe = value.keyframe
        if self.video.pixel_format == PixelFormat.H264:
            headers = list(_START_CODE.finditer(value.data))
            nals = {match[1][0] & 31 for match in headers}
            if not nals:
                raise ValueError("Expected an Annex B H.264 access unit")
            for header in headers:
                profile = value.data[header.end() : header.end() + 1]
                if header[1][0] & 31 == 7 and profile != b"\x42":
                    raise ValueError("H.264 passthrough requires Baseline SPS without reordering")
            keyframe = 5 in nals
            if self._first is None and not {5, 7, 8} <= nals:
                raise ValueError("H.264 recording must start with an IDR containing SPS and PPS")
        origin = value.timestamp.ns if self._first is None else self._first
        packet = self._av.Packet(value.data)
        packet.stream = self._stream
        packet.time_base = _TIME_BASE
        packet.pts = packet.dts = value.timestamp.ns - origin
        packet.is_keyframe = keyframe
        try:
            self._space_check(len(value.data))
            self._container.mux(packet)
        except BaseException:
            self._failed = True
            raise
        self._first, self._last, self._domain = origin, value.timestamp.ns, value.timestamp.domain

    def close(self) -> None:
        """! @brief Write the trailer, flush and sync the output, then release resources."""
        if self._closed:
            return
        self._closed = True
        try:
            self._container.close()
            self._file.flush()
            os.fsync(self._file.fileno())
            if self._first is None:
                raise ValueError("Recording contains no media packets")
        finally:
            self._file.close()
