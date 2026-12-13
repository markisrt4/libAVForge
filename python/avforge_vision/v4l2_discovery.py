# SPDX-FileCopyrightText: 2026 Mark G. Russell
# SPDX-License-Identifier: MIT
"""Enumerate Linux video capture nodes without starting camera streams."""

import os
import struct
from pathlib import Path


def capture_devices() -> list[str]:
    """Return accessible streaming capture nodes, preferring USB cameras.

    QUERYCAP distinguishes video capture from UVC metadata and output nodes.
    Probe failures are skipped; the camera reports unavailable if none remain.
    """
    import fcntl

    candidates: list[tuple[bool, int, str]] = []
    for path in Path("/dev").glob("video*"):
        suffix = path.name.removeprefix("video")
        if not suffix.isdecimal():
            continue
        try:
            fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
            try:
                capability = bytearray(104)  # struct v4l2_capability
                fcntl.ioctl(fd, 0x80685600, capability, True)  # VIDIOC_QUERYCAP
            finally:
                os.close(fd)
        except OSError:
            continue
        capabilities, device_caps = struct.unpack_from("=II", capability, 84)
        if capabilities & 0x80000000:  # V4L2_CAP_DEVICE_CAPS
            capabilities = device_caps
        capture = capabilities & (0x00000001 | 0x00001000)
        streaming = capabilities & 0x04000000
        if capture and streaming:
            usb = bytes(capability[48:80]).startswith(b"usb")
            candidates.append((not usb, int(suffix), str(path)))
    return [path for _, _, path in sorted(candidates)]
