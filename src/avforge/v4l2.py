"""! @brief Linux video node discovery, capabilities and bounded capture."""

import ctypes as c
import errno
import math
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
from types import TracebackType

from ._native import _check, _Control, _Device, _Frame, _library, _Mode, _Range
from .media import (
    CameraControl,
    DeviceCapabilities,
    DeviceKind,
    EncodedPacket,
    FrameSize,
    MediaDevice,
    PixelFormat,
    RationalRange,
    Telemetry,
    Timestamp,
    TimestampDomain,
    VideoCapability,
    VideoFormat,
    VideoFrame,
)


def _kind(device: _Device) -> DeviceKind:
    if device.flags & 0xC000:
        return {1: DeviceKind.DECODER, 2: DeviceKind.ENCODER}.get(
            device.codec_kind, DeviceKind.CODEC
        )
    if device.flags & 0x1001:
        return DeviceKind.CAPTURE
    if device.flags & 0x00800000:
        return DeviceKind.METADATA
    return DeviceKind.OTHER


def _usb_identity(node: Path) -> tuple[str | None, Path | None]:
    sysfs_device = Path("/sys/class/video4linux", node.name, "device").resolve()
    for parent in (sysfs_device, *sysfs_device.parents):
        if (parent / "idVendor").is_file() and (parent / "idProduct").is_file():
            try:
                return (parent / "serial").read_text().strip() or None, parent
            except OSError:
                return None, parent
    return None, None


def devices() -> tuple[MediaDevice, ...]:
    """! @brief Discover V4L2 nodes and persistent USB and topology information.
    @return Device list including nodes whose capabilities could not be queried.
    """
    aliases: dict[Path, list[str]] = {}
    for directory in ("by-id", "by-path"):
        for link in sorted(Path("/dev/v4l", directory).glob("*")):
            if link.is_symlink():
                aliases.setdefault(link.resolve(), []).append(str(link))
    serial_locations: dict[str, set[Path]] = {}
    for port in Path("/sys/bus/usb/devices").glob("*"):
        try:
            port_serial = (port / "serial").read_text().strip()
        except OSError:
            continue
        if port_serial and (port / "idVendor").is_file():
            serial_locations.setdefault(port_serial, set()).add(port.resolve())
    found = []
    for node in sorted(Path("/dev").glob("video*")):
        if not node.name[5:].isdigit():
            continue
        info = _Device()
        serial, location = _usb_identity(node)
        if serial and location:
            serial_locations.setdefault(serial, set()).add(location)
        try:
            _check(_library().avf_probe(os.fsencode(node), c.byref(info)), "VIDIOC_QUERYCAP")
            device = MediaDevice(
                str(node), os.fsdecode(info.name), _kind(info), os.fsdecode(info.bus)
            )
        except OSError as error:
            device = MediaDevice(str(node), node.name, DeviceKind.UNAVAILABLE, error=str(error))
        found.append(replace(device, persistent_paths=tuple(aliases.get(node, ())), serial=serial))
    return tuple(
        replace(
            device,
            duplicate_serial=bool(device.serial and len(serial_locations[device.serial]) > 1),
            persistent_paths=tuple(
                path
                for path in device.persistent_paths
                if not (
                    "/by-id/" in path and device.serial and len(serial_locations[device.serial]) > 1
                )
            ),
        )
        for device in found
    )


def _resolve(selector: str) -> str:
    if selector.startswith("serial:"):
        serial = selector.removeprefix("serial:")
        matches = [
            item for item in devices() if item.serial == serial and item.kind == DeviceKind.CAPTURE
        ]
        if not matches:
            raise OSError(errno.ENODEV, "Capture serial was not found", selector)
        if len(matches) != 1 or matches[0].duplicate_serial:
            raise ValueError(f"Ambiguous capture serial {serial!r}. Select a by-path link or node.")
        return matches[0].path
    if selector.startswith("/dev/v4l/by-id/"):
        for item in devices():
            if item.duplicate_serial and item.path == os.path.realpath(selector):
                raise ValueError("Ambiguous by-id link. Select a by-path link or node.")
    return selector


@contextmanager
def _open(selector: str, writable: bool = False) -> Iterator[c.c_void_p]:
    handle = c.c_void_p()
    _check(_library().avf_open(os.fsencode(_resolve(selector)), writable, c.byref(handle)), "open")
    try:
        yield handle
    finally:
        _library().avf_close(handle)


def _periods(handle: c.c_void_p, fourcc: int, width: int, height: int) -> Iterator[RationalRange]:
    mode = _Mode()
    mode.fourcc, mode.width, mode.height = fourcc, width, height
    value = _Range()
    index = 0
    while True:
        status = _library().avf_interval(handle, c.byref(mode), index, c.byref(value))
        if status in (errno.EINVAL, errno.ENOTTY):
            return
        _check(status, "VIDIOC_ENUM_FRAMEINTERVALS")
        if not all((value.min_num, value.min_den, value.max_num, value.max_den)):
            raise OSError(errno.EPROTO, "driver returned invalid frame period")
        yield RationalRange(
            Fraction(value.min_num, value.min_den),
            Fraction(value.max_num, value.max_den),
            Fraction(value.step_num, value.step_den) if value.step_den else None,
        )
        index += 1


def _sizes(handle: c.c_void_p, fourcc: int) -> Iterator[FrameSize]:
    value = _Range()
    index = 0
    while True:
        status = _library().avf_size(handle, fourcc, index, c.byref(value))
        if status in (errno.EINVAL, errno.ENOTTY):
            return
        _check(status, "VIDIOC_ENUM_FRAMESIZES")
        minimum = value.min_width, value.min_height
        maximum = value.max_width, value.max_height
        periods = tuple(_periods(handle, fourcc, *minimum)) if value.type == 1 else ()
        yield FrameSize(minimum, maximum, (value.step_width, value.step_height), periods)
        index += 1


def _formats(handle: c.c_void_p) -> Iterator[VideoCapability]:
    fourcc = c.c_uint32()
    index = 0
    while True:
        status = _library().avf_format(handle, index, c.byref(fourcc))
        if status == errno.EINVAL:
            return
        _check(status, "VIDIOC_ENUM_FMT")
        name = fourcc.value.to_bytes(4, "little").decode("ascii", errors="backslashreplace")
        yield VideoCapability(name, tuple(_sizes(handle, fourcc.value)))
        index += 1


def _controls(handle: c.c_void_p) -> Iterator[CameraControl]:
    value = _Control()
    previous = 0
    while True:
        status = _library().avf_next_control(handle, previous, c.byref(value))
        if status in (errno.EINVAL, errno.ENOTTY):
            return
        _check(status, "VIDIOC_QUERY_EXT_CTRL")
        if value.id <= previous:
            raise OSError(errno.EPROTO, "driver did not advance control enumeration")
        previous = value.id
        yield CameraControl(
            value.id,
            os.fsdecode(value.name),
            value.type,
            value.flags,
            value.minimum,
            value.maximum,
            value.step,
            value.default,
        )


def capabilities(selector: str) -> DeviceCapabilities:
    """! @brief Query the driver's single-planar video modes and controls.
    @param selector Device path or serial selector.
    @return Driver data including ranges where reported.
    """
    with _open(selector) as handle:
        return DeviceCapabilities(tuple(_formats(handle)), tuple(_controls(handle)))


def frame_periods(
    selector: str, pixel_format: PixelFormat, width: int, height: int
) -> tuple[RationalRange, ...]:
    """! @brief Query timing for a specific size including dimensions in a size range.
    @param selector Device path or serial selector.
    @param pixel_format Capture format.
    @param width Frame width in pixels.
    @param height Frame height in pixels.
    @return Frame periods reported for these exact dimensions.
    """
    if not 0 < width < 2**32 or not 0 < height < 2**32:
        raise ValueError("Dimensions must be positive 32-bit integers")
    with _open(selector) as handle:
        return tuple(
            _periods(handle, int.from_bytes(pixel_format.value.encode(), "little"), width, height)
        )


def set_control(selector: str, control: int, value: int) -> int:
    """! @brief Write and verify a readable scalar control.
    @param selector Device path or serial selector.
    @param control Driver control ID.
    @param value Requested control value.
    @return Actual value returned by the driver.
    """
    if not 0 <= control < 2**32 or not -(2**63) <= value < 2**63:
        raise ValueError("Control ID or value out of range")
    actual = c.c_int64()
    with _open(selector, writable=True) as handle:
        _check(
            _library().avf_set_control(handle, control, value, c.byref(actual)),
            "set/read camera control",
        )
    return actual.value


def _sequence_gap(previous: int | None, current: int) -> tuple[int, bool]:
    if previous is None:
        return 0, False
    delta = (current - previous) & 0xFFFFFFFF
    return (delta - 1 if 1 < delta < 2**31 else 0), delta != 1


def _timestamp(frame: _Frame, observed_ns: int) -> Timestamp:
    domain = {
        0x2000: TimestampDomain.MONOTONIC,
        0x4000: TimestampDomain.COPIED,
    }.get(frame.flags & 0xE000, TimestampDomain.UNKNOWN)
    return Timestamp(frame.timestamp_ns, domain, frame.flags & 0x70000, observed_ns)


def _resident_memory() -> int | None:
    try:
        pages = int(Path("/proc/self/statm").read_text().split()[1])
        return int(pages * os.sysconf("SC_PAGE_SIZE"))
    except (OSError, IndexError, ValueError):
        return None


class Capture:
    """! @brief Context-managed single-threaded capture with immutable output buffers."""

    def __init__(self, selector: str, requested: VideoFormat, buffers: int = 4) -> None:
        """! @brief Open and start a capture session.
        @param self Instance of this class.
        @param selector Device path or serial selector.
        @param requested Desired mode including a positive frame rate.
        @param buffers Requested bounded MMAP buffer count.
        """
        fps = requested.fps
        if (
            fps is None
            or not 0 < fps.numerator < 2**32
            or not 0 < fps.denominator < 2**32
            or not 0 < requested.width < 2**32
            or not 0 < requested.height < 2**32
            or not 2 <= buffers <= 32
        ):
            raise ValueError("Invalid capture dimensions, frame rate or buffer count")
        ## Requested capture format.
        self.requested = requested
        self._handle = c.c_void_p()
        self._mode = _Mode()
        self._previous: int | None = None
        self._latency: float | None = None
        self._connected: bool | None = True
        self._frames = self._packets = self._dropped = self._discontinuities = 0
        self._errors = self._corrupt = self._bytes = 0
        self._peak_payload = 0
        self._first: float | None = None
        self._last: float | None = None

        request = _Mode()
        request.fourcc = int.from_bytes(requested.pixel_format.value.encode(), "little")
        request.width, request.height = requested.width, requested.height
        request.num, request.den, request.buffers = fps.denominator, fps.numerator, buffers
        _check(
            _library().avf_open(os.fsencode(_resolve(selector)), True, c.byref(self._handle)),
            "open capture",
        )
        try:
            _check(
                _library().avf_start(self._handle, c.byref(request), c.byref(self._mode)),
                "start capture",
            )
            mode = self._mode
            negotiated_fps = Fraction(mode.den, mode.num) if mode.num and mode.den else None
            ## Driver-verified capture format.
            self.negotiated = VideoFormat(
                requested.pixel_format, mode.width, mode.height, negotiated_fps, mode.stride
            )
            self._storage = c.create_string_buffer(mode.capacity)
        except BaseException:
            self.close()
            raise
        self._start = time.monotonic()
        self._cpu_start = time.process_time()
        self._end: tuple[float, float] | None = None

    def __enter__(self) -> "Capture":
        """! @brief Enter the active session.
        @param self Instance of this class.
        @return Active capture session.
        """
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """! @brief Release the session on context exit.
        @param self Instance of this class.
        @param exc_type Exception class, if any.
        @param exc Exception value, if any.
        @param traceback Exception traceback, if any.
        """
        self.close()

    def close(self) -> None:
        """! @brief Release the device and all kernel buffers.
        @param self Instance of this class.
        @retval None No value is returned.
        """
        if self._handle:
            _library().avf_close(self._handle)
            self._handle = c.c_void_p()
            self._end = time.monotonic(), time.process_time()

    def read(
        self, timeout_s: float = 2.0, *, timeout_is_error: bool = True
    ) -> EncodedPacket | VideoFrame:
        """! @brief Copy one frame into immutable storage and return its kernel metadata.
        @param self Instance of this class.
        @param timeout_s Poll timeout in seconds.
        @param timeout_is_error Count an expired poll as an acquisition error.
        @return Raw frame or compressed packet.
        """
        if not self._handle:
            raise ValueError("Capture session is closed")
        if not 0 <= timeout_s <= 2_147_483:
            raise ValueError("Invalid capture timeout")
        frame = _Frame()
        status = _library().avf_read(
            self._handle,
            math.ceil(timeout_s * 1000),
            self._storage,
            self._mode.capacity,
            c.byref(frame),
        )
        if status:
            if status != errno.ETIMEDOUT or timeout_is_error:
                self._errors += 1
            if status in (errno.ENODEV, errno.ENXIO):
                self._connected = False
                self.close()
            elif status not in (errno.EAGAIN, errno.ETIMEDOUT, errno.EINTR):
                self._connected = None
                self.close()
            _check(status, "read capture")
        observed_ns = time.monotonic_ns()
        now = observed_ns / 1e9
        missing, discontinuity = _sequence_gap(self._previous, frame.sequence)
        self._previous = frame.sequence
        self._dropped += missing
        self._discontinuities += discontinuity
        if frame.flags & 0x40 or not frame.size:
            self._errors += 1
            self._corrupt += 1
            raise OSError(errno.EBADMSG, "Driver returned an empty or corrupt frame")
        timestamp = _timestamp(frame, observed_ns)
        latency = (observed_ns - timestamp.ns) / 1e9
        self._latency = (
            latency if timestamp.domain == TimestampDomain.MONOTONIC and latency >= 0 else None
        )
        self._first = now if self._first is None else self._first
        self._last = now
        self._frames += 1
        self._bytes += frame.size
        self._peak_payload = max(self._peak_payload, frame.size)
        data = c.string_at(self._storage, frame.size)
        if self.negotiated.pixel_format == PixelFormat.YUYV:
            return VideoFrame(data, self.negotiated, timestamp, frame.sequence)
        self._packets += 1
        return EncodedPacket(
            data,
            self.negotiated,
            timestamp,
            frame.sequence,
            self.negotiated.pixel_format == PixelFormat.MJPEG or bool(frame.flags & 8),
        )

    def telemetry(self) -> Telemetry:
        """! @brief Report rates measured from samples and current process utilization.
        @param self Instance of this class.
        @return Capture telemetry snapshot.
        """
        now, cpu = self._end or (time.monotonic(), time.process_time())
        elapsed = now - self._start
        span = self._last - self._first if self._last is not None and self._first is not None else 0
        return Telemetry(
            self.requested,
            self.negotiated,
            self._frames,
            self._packets,
            self._dropped,
            self._discontinuities,
            self._errors,
            self._corrupt,
            (self._frames - 1) / span if span else None,
            8 * self._bytes / elapsed if elapsed else None,
            self._latency,
            self._mode.buffers if self._handle else 0,
            self._peak_payload / self._mode.capacity,
            self._connected if self._handle else (False if self._connected is False else None),
            (cpu - self._cpu_start) / elapsed if elapsed else None,
            _resident_memory(),
        )
