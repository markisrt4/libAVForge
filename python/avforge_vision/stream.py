# SPDX-FileCopyrightText: 2026 Mark G. Russell
# SPDX-License-Identifier: MIT

"""Bounded OpenCV/FFmpeg network decoder."""

from typing import Any


def open_stream(url: str, open_timeout_ms: int, read_timeout_ms: int) -> Any:
    try:
        import cv2
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "OpenCV with FFmpeg support is required for video streaming"
        ) from exc
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "OpenCV is installed but its native libraries cannot load. "
            "On Termux, update and reinstall matching OpenCV/libprotobuf packages."
        ) from exc
    registry = getattr(cv2, "videoio_registry", None)
    if (
        registry is None
        or not hasattr(registry, "hasBackend")
        or not registry.hasBackend(cv2.CAP_FFMPEG)
        or not hasattr(cv2, "CAP_PROP_OPEN_TIMEOUT_MSEC")
        or not hasattr(cv2, "CAP_PROP_READ_TIMEOUT_MSEC")
    ):
        raise RuntimeError(
            "This OpenCV build needs an FFmpeg backend with stream timeout support"
        )
    try:
        capture = cv2.VideoCapture(
            url,
            cv2.CAP_FFMPEG,
            [
                cv2.CAP_PROP_OPEN_TIMEOUT_MSEC,
                open_timeout_ms,
                cv2.CAP_PROP_READ_TIMEOUT_MSEC,
                read_timeout_ms,
            ],
        )
    except (cv2.error, TypeError) as exc:
        raise RuntimeError(
            "OpenCV could not create the bounded video decoder"
        ) from exc
    return capture
