# SPDX-FileCopyrightText: 2026 Mark G. Russell
# SPDX-License-Identifier: MIT

"""Named controls for devices managed by an external capture backend."""

import subprocess


def set_control(device: str, name: str, value: int) -> None:
    """Apply one V4L2 control without taking ownership of the video stream."""
    try:
        completed = subprocess.run(
            [
                "v4l2-ctl",
                "-d",
                device,
                "--set-ctrl",
                f"{name}={value}",
            ],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("v4l2-ctl is required for camera hardware controls") from exc

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(f"Unable to set {name}={value}: {detail}")
