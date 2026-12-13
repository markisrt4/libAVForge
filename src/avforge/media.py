"""! @brief Hardware-independent media values and backend interfaces."""

from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from typing import Protocol, TypeVar


class PixelFormat(str, Enum):
    """! @brief Supported acquisition formats."""

    ## H.264 compressed video.
    H264 = "H264"
    ## Motion JPEG compressed video.
    MJPEG = "MJPG"
    ## Packed YUYV 4:2:2 video.
    YUYV = "YUYV"


class TimestampDomain(str, Enum):
    """! @brief Clock domain associated with a source timestamp."""

    ## Kernel monotonic clock.
    MONOTONIC = "monotonic"
    ## Unspecified source clock.
    UNKNOWN = "unknown"
    ## Timestamp copied by the driver.
    COPIED = "copied"


class BufferOwnership(str, Enum):
    """! @brief Media buffers are immutable storage owned by their Python value."""

    ## Immutable storage owned by the media value.
    OWNED = "owned"


@dataclass(frozen=True)
class Timestamp:
    """! @brief Original acquisition timestamp in nanoseconds and its clock domain."""

    ns: int
    domain: TimestampDomain
    ## Original flags identifying the kernel timestamp source.
    source_flags: int = 0
    ## Host monotonic read-completion time in nanoseconds, when available.
    observed_monotonic_ns: int | None = None


@dataclass(frozen=True)
class VideoFormat:
    """! @brief Video dimensions in pixels, nominal frame rate in Hz and stride in bytes."""

    pixel_format: PixelFormat
    width: int
    height: int
    ## Nominal frame rate in Hz, when reported.
    fps: Fraction | None
    ## Row stride in bytes, when reported.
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
    ## Lifetime and ownership of the payload.
    ownership: BufferOwnership = BufferOwnership.OWNED


@dataclass(frozen=True)
class VideoFrame:
    """! @brief Owned raw frame including any row padding."""

    data: bytes
    format: VideoFormat
    timestamp: Timestamp
    sequence: int
    ## Lifetime and ownership of the payload.
    ownership: BufferOwnership = BufferOwnership.OWNED


@dataclass(frozen=True)
class AudioSamples:
    """! @brief Owned audio block with the timestamp of its first sample."""

    data: bytes
    format: AudioFormat
    timestamp: Timestamp
    samples_per_channel: int
    ## Lifetime and ownership of the payload.
    ownership: BufferOwnership = BufferOwnership.OWNED


class DeviceKind(str, Enum):
    """! @brief Functional classification of a media node."""

    ## Independent video capture node.
    CAPTURE = "capture"
    ## Metadata capture node.
    METADATA = "metadata"
    ## Video decoder node.
    DECODER = "decoder"
    ## Video encoder node.
    ENCODER = "encoder"
    ## Codec with an indeterminate role.
    CODEC = "codec"
    ## Other V4L2 node.
    OTHER = "other"
    ## Node whose capabilities could not be queried.
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class MediaDevice:
    """! @brief Discovered node identity and its optional persistent selectors."""

    ## Output path for this recording.
    path: str
    name: str
    kind: DeviceKind
    ## Driver-reported bus identifier.
    bus: str = ""
    ## Device aliases that can survive node renumbering.
    persistent_paths: tuple[str, ...] = ()
    ## USB serial number, if present.
    serial: str | None = None
    ## Whether multiple devices use this serial number.
    duplicate_serial: bool = False
    ## Probe error, if any.
    error: str | None = None


@dataclass(frozen=True)
class RationalRange:
    """! @brief V4L2 frame period range in seconds, including its optional step."""

    ## Lower bound of the reported range.
    minimum: Fraction
    ## Upper bound of the reported range.
    maximum: Fraction
    ## Increment between supported values, when reported.
    step: Fraction | None


@dataclass(frozen=True)
class FrameSize:
    """! @brief Discrete dimensions or a continuous or stepwise pixel range."""

    ## Lower bound of the reported range.
    minimum: tuple[int, int]
    ## Upper bound of the reported range.
    maximum: tuple[int, int]
    ## Increment between supported values, when reported.
    step: tuple[int, int]
    ## Supported frame periods at discrete dimensions.
    periods: tuple[RationalRange, ...] = ()


@dataclass(frozen=True)
class VideoCapability:
    """! @brief Driver-reported FOURCC and its frame size entries."""

    fourcc: str
    ## Supported dimensions for this format.
    sizes: tuple[FrameSize, ...]


@dataclass(frozen=True)
class CameraControl:
    """! @brief Driver-reported scalar or extended control descriptor."""

    id: int
    name: str
    type: int
    flags: int
    ## Lower bound of the reported range.
    minimum: int
    ## Upper bound of the reported range.
    maximum: int
    ## Increment between supported values, when reported.
    step: int
    default: int


@dataclass(frozen=True)
class DeviceCapabilities:
    """! @brief Device capability report."""

    ## Available video formats.
    video: tuple[VideoCapability, ...]
    ## Available driver controls.
    controls: tuple[CameraControl, ...]


@dataclass(frozen=True)
class Telemetry:
    """! @brief Capture counters, timing, throughput and process measurements."""

    ## Requested capture format.
    requested: VideoFormat
    ## Driver-verified capture format.
    negotiated: VideoFormat
    frames: int
    packets: int
    dropped: int
    discontinuities: int
    errors: int
    corrupt_frames: int
    ## Measured capture delivery rate in Hz.
    measured_fps: float | None
    ## Average payload bitrate in bits per second.
    bitrate_bps: float | None
    ## Time from kernel timestamp to read completion in seconds, when comparable.
    latency_s: float | None
    mapped_buffers: int
    peak_payload_fraction: float
    ## Last known device connection status.
    connected: bool | None
    ## Process CPU time as a fraction of one core.
    cpu_core_fraction: float | None
    ## Process resident memory in bytes, when available.
    resident_memory_bytes: int | None


## Covariant type produced by a media source.
ReadValue = TypeVar("ReadValue", covariant=True)
## Contravariant type consumed by a media sink.
WriteValue = TypeVar("WriteValue", contravariant=True)


class MediaSource(Protocol[ReadValue]):
    """! @brief Synchronous bounded media source."""

    def read(self, timeout_s: float = 2.0) -> ReadValue:
        """! @brief Read one value within @p timeout_s seconds.
        @param self Instance of this class.
        @param timeout_s Poll timeout in seconds.
        @return Owned media value.
        """
        ...


class AcquisitionSession(MediaSource[EncodedPacket | VideoFrame], Protocol):
    """! @brief Active video acquisition session with explicit lifecycle."""

    def close(self) -> None:
        """! @brief Release acquisition resources.
        @param self Instance of this class.
        @retval None No value is returned.
        """
        ...

    def telemetry(self) -> Telemetry:
        """! @brief Collect current health and performance measurements.
        @param self Instance of this class.
        @return Snapshot of counters and gauges.
        """
        ...


class MediaSink(Protocol[WriteValue]):
    """! @brief Synchronous backpressure-aware media consumer."""

    def write(self, value: WriteValue) -> None:
        """! @brief Consume one value or raise an exception.
        @param self Instance of this class.
        @param value Owned media value.
        @retval None No value is returned.
        """
        ...

    def close(self) -> None:
        """! @brief Finalize and release resources.
        @param self Instance of this class.
        @retval None No value is returned.
        """
        ...


class DecoderBackend(Protocol):
    """! @brief Stateful video decoder extension point."""

    def decode(self, packet: EncodedPacket) -> tuple[VideoFrame, ...]:
        """! @brief Submit a compressed access unit.
        @param self Instance of this class.
        @param packet Encoded input.
        @return Frames available after submission.
        """
        ...

    def flush(self) -> tuple[VideoFrame, ...]:
        """! @brief Drain delayed output.
        @param self Instance of this class.
        @return Remaining frames.
        """
        ...


class EncoderBackend(Protocol):
    """! @brief Stateful video encoder extension point."""

    def encode(self, frame: VideoFrame) -> tuple[EncodedPacket, ...]:
        """! @brief Submit a raw frame.
        @param self Instance of this class.
        @param frame Uncompressed input.
        @return Packets available after submission.
        """
        ...

    def flush(self) -> tuple[EncodedPacket, ...]:
        """! @brief Drain delayed output.
        @param self Instance of this class.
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
        @param self Instance of this class.
        @param timestamp Original timestamp.
        @return Timestamp in the synchronization clock domain.
        """
        ...
