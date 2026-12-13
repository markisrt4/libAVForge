"""! @brief Private ctypes declarations for the packaged C ABI."""

import ctypes as c
import errno
import importlib.util
import os
from functools import cache


class _Device(c.Structure):
    _fields_ = [
        ("flags", c.c_uint32),
        ("name", c.c_char * 32),
        ("bus", c.c_char * 32),
        ("codec_kind", c.c_uint32),
    ]
    codec_kind: int
    flags: int
    name: bytes
    bus: bytes


class _Mode(c.Structure):
    _fields_ = [
        (name, c.c_uint32)
        for name in ("fourcc", "width", "height", "stride", "num", "den", "buffers", "capacity")
    ]
    fourcc: int
    width: int
    height: int
    stride: int
    num: int
    den: int
    buffers: int
    capacity: int


class _Range(c.Structure):
    _fields_ = [
        (name, c.c_uint32)
        for name in (
            "type",
            "min_width",
            "max_width",
            "step_width",
            "min_height",
            "max_height",
            "step_height",
            "min_num",
            "min_den",
            "max_num",
            "max_den",
            "step_num",
            "step_den",
        )
    ]
    type: int
    min_width: int
    max_width: int
    step_width: int
    min_height: int
    max_height: int
    step_height: int
    min_num: int
    min_den: int
    max_num: int
    max_den: int
    step_num: int
    step_den: int


class _Control(c.Structure):
    _fields_ = [
        ("id", c.c_uint32),
        ("type", c.c_uint32),
        ("flags", c.c_uint32),
        ("minimum", c.c_int64),
        ("maximum", c.c_int64),
        ("default", c.c_int64),
        ("step", c.c_uint64),
        ("name", c.c_char * 32),
    ]
    id: int
    type: int
    flags: int
    minimum: int
    maximum: int
    default: int
    step: int
    name: bytes


class _Frame(c.Structure):
    _fields_ = [
        ("size", c.c_size_t),
        ("timestamp_ns", c.c_int64),
        ("sequence", c.c_uint32),
        ("flags", c.c_uint32),
    ]
    size: int
    timestamp_ns: int
    sequence: int
    flags: int


@cache
def _library() -> c.CDLL:
    spec = importlib.util.find_spec("avforge._capture")
    path = os.environ.get("AVFORGE_NATIVE_LIBRARY") or (spec.origin if spec else None)
    if not path:
        raise OSError(errno.ENOSYS, "V4L2 native backend is unavailable")
    library = c.CDLL(path)
    signatures = {
        "avf_probe": [c.c_char_p, c.POINTER(_Device)],
        "avf_open": [c.c_char_p, c.c_int, c.POINTER(c.c_void_p)],
        "avf_close": [c.c_void_p],
        "avf_format": [c.c_void_p, c.c_uint32, c.POINTER(c.c_uint32)],
        "avf_size": [c.c_void_p, c.c_uint32, c.c_uint32, c.POINTER(_Range)],
        "avf_interval": [c.c_void_p, c.POINTER(_Mode), c.c_uint32, c.POINTER(_Range)],
        "avf_next_control": [c.c_void_p, c.c_uint32, c.POINTER(_Control)],
        "avf_set_control": [c.c_void_p, c.c_uint32, c.c_int64, c.POINTER(c.c_int64)],
        "avf_start": [c.c_void_p, c.POINTER(_Mode), c.POINTER(_Mode)],
        "avf_read": [c.c_void_p, c.c_int, c.c_void_p, c.c_size_t, c.POINTER(_Frame)],
    }
    for name, arguments in signatures.items():
        function = getattr(library, name)
        function.argtypes = arguments
        function.restype = None if name == "avf_close" else c.c_int
    return library


def _check(status: int, operation: str) -> None:
    if status:
        raise OSError(status, f"{operation}: {os.strerror(status)}")
