"""Bridge the optional C++ streaming backend to the camera contract."""

from importlib import import_module
from typing import Protocol

from .camera_if import CameraFrame, CameraIf
from .v4l2_discovery import capture_devices


class _NativeCamera(Protocol):
    @property
    def is_open(self) -> bool: ...
    def open(self) -> None: ...
    def read(self) -> CameraFrame: ...
    def close(self) -> None: ...


class NativeCamera(CameraIf):
    """Use BGR24/YUYV mmap streaming. Keep the native frame alive via the NumPy view."""

    def __init__(self, device: str | None = None, *, width: int = 640,
                 height: int = 480, fps: int = 0) -> None:
        self._device = device
        self._mode = (width, height, fps)
        self._camera: _NativeCamera | None = None

    @property
    def is_open(self) -> bool:
        return self._camera is not None and self._camera.is_open

    def open(self) -> None:
        if self.is_open:
            return
        try:
            factory = import_module("avforge").V4L2Camera
        except (ImportError, AttributeError) as error:
            raise RuntimeError("Install the Linux libAVForge native wheel") from error
        last_error = None
        for device in [self._device] if self._device is not None else capture_devices():
            camera: _NativeCamera = factory(device, *self._mode)
            try:
                camera.open()
            except RuntimeError as error:
                camera.close()
                last_error = error
                continue
            self._camera = camera
            return
        raise RuntimeError(f"No usable native camera: {last_error or 'no devices'}") from last_error

    def read(self) -> CameraFrame:
        if self._camera is None:
            raise RuntimeError("Camera is closed")
        frame = self._camera.read()
        return CameraFrame(frame.image, frame.timestamp_s, frame.sequence)

    def close(self) -> None:
        if self._camera is not None:
            self._camera.close()
            self._camera = None
