"""Single-producer video processing with independent bounded subscribers."""

from collections import deque
from math import isfinite
from threading import Condition, Lock
from typing import Literal, Protocol

from .camera_frame_processor import CameraFrameProcessor
from .camera_if import CameraFrame


class FrameSink(Protocol):
    def submit(self, frame: CameraFrame) -> None:
        """Enqueue without waiting for processing to finish."""


class Subscription:
    """One reader. Frames are shared references and must be treated as immutable."""

    def __init__(self, capacity: int, overflow: Literal["oldest", "newest"], fps: float) -> None:
        if capacity < 1 or overflow not in ("oldest", "newest"):
            raise ValueError("Expected positive capacity and oldest or newest overflow")
        if not isfinite(fps) or fps < 0:
            raise ValueError("Invalid frame rate")
        self._frames: deque[CameraFrame] = deque(maxlen=capacity)
        self._overflow = overflow
        self._interval = 1 / fps if fps else 0
        self._due: float | None = None
        self._condition = Condition()
        self._closed = False
        self.dropped = 0
        self.skipped = 0

    def submit(self, frame: CameraFrame) -> None:
        with self._condition:
            if self._closed:
                return
            if self._interval and self._due is not None and frame.timestamp_s + 1e-9 < self._due:
                self.skipped += 1
                return
            if len(self._frames) == self._frames.maxlen:
                self.dropped += 1
                if self._overflow == "newest":
                    return
            self._frames.append(frame)
            self._due = frame.timestamp_s + self._interval
            self._condition.notify()

    def take(self, timeout: float | None = 0) -> CameraFrame | None:
        """Poll by default. None as timeout waits until a frame or closure."""
        with self._condition:
            self._condition.wait_for(lambda: self._closed or bool(self._frames), timeout)
            return self._frames.popleft() if self._frames else None

    def close(self) -> None:
        """Wake blocked readers. Previously accepted frames can still be drained."""
        with self._condition:
            self._closed = True
            self._condition.notify_all()


class VideoPipeline:
    """Call publish from one capture loop. The caller owns the camera and sinks."""

    def __init__(self, processor: CameraFrameProcessor | None = None) -> None:
        self._processor = processor
        self._lock = Lock()
        self._subscriptions: list[Subscription] = []
        self._closed = False

    def subscribe(self, *, capacity: int = 1, overflow: Literal["oldest", "newest"] = "oldest",
                  fps: float = 0) -> Subscription:
        channel = Subscription(capacity, overflow, fps)
        with self._lock:
            if self._closed:
                raise RuntimeError("Pipeline is closed")
            self._subscriptions.append(channel)
        return channel

    def unsubscribe(self, channel: Subscription) -> None:
        with self._lock:
            self._subscriptions.remove(channel)
            channel.close()

    def publish(self, frame: CameraFrame, *, inference: FrameSink | None = None) -> CameraFrame:
        """Process once, enqueue for subscribers and inference, and return the preview."""
        with self._lock:
            if self._closed:
                raise RuntimeError("Pipeline is closed")
            if self._processor is not None:
                image = self._processor.process(frame.image)
                if image is not frame.image:
                    frame = CameraFrame(image, frame.timestamp_s, frame.sequence)
            for channel in self._subscriptions:
                channel.submit(frame)
        if inference is not None:
            inference.submit(frame)
        return frame

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for channel in self._subscriptions:
                channel.close()
            self._subscriptions.clear()
