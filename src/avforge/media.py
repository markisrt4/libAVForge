"""! @brief Hardware-independent media values and backend interfaces."""

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Protocol, TypeVar


class PixelFormat(str, Enum):
    """! @brief Supported acquisition formats."""

    H264 = "H264"
    MJPEG = "MJPG"
    YUYV = "YUYV"


class TimestampDomain(str, Enum):
    """! @brief Clock domain associated with a source timestamp."""

    MONOTONIC = "monotonic"
    UNKNOWN = "unknown"
    COPIED = "copied"


class BufferOwnership(str, Enum):
    """! @brief Media buffers are immutable storage owned by their Python value."""

    OWNED = "owned"


@dataclass(frozen=True)
class Timestamp:
    """! @brief Original acquisition timestamp in nanoseconds and its clock domain."""

    ns: int
    domain: TimestampDomain
    source_flags: int = 0
    observed_monotonic_ns: int | None = None


@dataclass(frozen=True)
class VideoFormat:
    """! @brief Video dimensions in pixels, nominal frame rate in Hz and stride in bytes."""

    pixel_format: PixelFormat
    width: int
    height: int
    fps: Fraction | None
    stride: int = 0


@dataclass(frozen=True)
class AudioFormat:
    """! @brief Audio sample rate in Hz, channel count and sample encoding."""

    sample_rate_hz: int
    channels: int
    encoding: str


@dataclass(frozen=True)
class EncodedPacket:
    """! @brief Owned compressed video access unit with source timing."""

    data: bytes
    format: VideoFormat
    timestamp: Timestamp
    sequence: int
    keyframe: bool
    ownership: BufferOwnership = BufferOwnership.OWNED


@dataclass(frozen=True)
class VideoFrame:
    """! @brief Owned raw frame including any row padding."""

    data: bytes
    format: VideoFormat
    timestamp: Timestamp
    sequence: int
    ownership: BufferOwnership = BufferOwnership.OWNED


@dataclass(frozen=True)
class AudioSamples:
    """! @brief Owned audio block with the timestamp of its first sample."""

    data: bytes
    format: AudioFormat
    timestamp: Timestamp
    samples_per_channel: int
    ownership: BufferOwnership = BufferOwnership.OWNED


class DeviceKind(str, Enum):
    """! @brief Functional classification of a media node."""

    CAPTURE = "capture"
    METADATA = "metadata"
    DECODER = "decoder"
    ENCODER = "encoder"
    CODEC = "codec"
    OTHER = "other"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class MediaDevice:
    """! @brief Discovered node identity and its optional persistent selectors."""

    path: str
    name: str
    kind: DeviceKind
    bus: str = ""
    persistent_paths: tuple[str, ...] = ()
    serial: str | None = None
    duplicate_serial: bool = False
    error: str | None = None


@dataclass(frozen=True)
class RationalRange:
    """! @brief V4L2 frame period range in seconds, including its optional step."""

    minimum: Fraction
    maximum: Fraction
    step: Fraction | None


@dataclass(frozen=True)
class FrameSize:
    """! @brief Discrete dimensions or a continuous or stepwise pixel range."""

    minimum: tuple[int, int]
    maximum: tuple[int, int]
    step: tuple[int, int]
    periods: tuple[RationalRange, ...] = ()


@dataclass(frozen=True)
class VideoCapability:
    """! @brief Driver-reported FOURCC and its frame size entries."""

    fourcc: str
    sizes: tuple[FrameSize, ...]


@dataclass(frozen=True)
class CameraControl:
    """! @brief Driver-reported scalar or extended control descriptor."""

    id: int
    name: str
    type: int
    flags: int
    minimum: int
    maximum: int
    step: int
    default: int


@dataclass(frozen=True)
class DeviceCapabilities:
    """! @brief Device capability report."""

    video: tuple[VideoCapability, ...]
    controls: tuple[CameraControl, ...]


@dataclass(frozen=True)
class Telemetry:
    """! @brief Capture counters, timing, throughput and process measurements."""

    requested: VideoFormat
    negotiated: VideoFormat
    frames: int
    packets: int
    dropped: int
    discontinuities: int
    errors: int
    corrupt_frames: int
    measured_fps: float | None
    bitrate_bps: float | None
    latency_s: float | None
    mapped_buffers: int
    peak_payload_fraction: float
    connected: bool | None
    cpu_core_fraction: float | None
    resident_memory_bytes: int | None


ReadValue = TypeVar("ReadValue", covariant=True)
WriteValue = TypeVar("WriteValue", contravariant=True)


class MediaSource(Protocol[ReadValue]):
    """! @brief Synchronous bounded media source."""

    def read(self, timeout_s: float = 2.0) -> ReadValue:
        """! @brief Read one value within @p timeout_s seconds.
        @param timeout_s Poll timeout in seconds.
        @return Owned media value.
        """
        ...


class AcquisitionSession(MediaSource[EncodedPacket | VideoFrame], Protocol):
    """! @brief Active video acquisition session with explicit lifecycle."""

    def close(self) -> None:
        """! @brief Release acquisition resources."""
        ...

    def telemetry(self) -> Telemetry:
        """! @brief Collect current health and performance measurements.
        @return Snapshot of counters and gauges.
        """
        ...


class MediaSink(Protocol[WriteValue]):
    """! @brief Synchronous backpressure-aware media consumer."""

    def write(self, value: WriteValue) -> None:
        """! @brief Consume one value or raise an exception.
        @param value Owned media value.
        """
        ...

    def close(self) -> None:
        """! @brief Finalize and release resources."""
        ...


class DecoderBackend(Protocol):
    """! @brief Stateful video decoder extension point."""

    def decode(self, packet: EncodedPacket) -> tuple[VideoFrame, ...]:
        """! @brief Submit a compressed access unit.
        @param packet Encoded input.
        @return Frames available after submission.
        """
        ...

    def flush(self) -> tuple[VideoFrame, ...]:
        """! @brief Drain delayed output.
        @return Remaining frames.
        """
        ...


class EncoderBackend(Protocol):
    """! @brief Stateful video encoder extension point."""

    def encode(self, frame: VideoFrame) -> tuple[EncodedPacket, ...]:
        """! @brief Submit a raw frame.
        @param frame Uncompressed input.
        @return Packets available after submission.
        """
        ...

    def flush(self) -> tuple[EncodedPacket, ...]:
        """! @brief Drain delayed output.
        @return Remaining packets.
        """
        ...


class RecordingBackend(MediaSink[EncodedPacket], Protocol):
    """! @brief Encoded container sink finalized on close."""


class TransportBackend(MediaSink[EncodedPacket | AudioSamples], Protocol):
    """! @brief Transport sink with implementation-specific packetization."""


class ClockMapper(Protocol):
    """! @brief Maps source timestamps onto a common synchronization timeline."""

    def map_timestamp(self, timestamp: Timestamp) -> Timestamp:
        """! @brief Translate a timestamp without modifying the source value.
        @param timestamp Original timestamp.
        @return Timestamp in the synchronization clock domain.
        """
        ...
