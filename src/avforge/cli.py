"""! @brief Command-line discovery, capture, recording and diagnostics."""

import argparse
import errno
import importlib.util
import json
import math
import os
import platform
import signal
import sys
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, is_dataclass
from fractions import Fraction
from pathlib import Path
from typing import TextIO, cast

from ._native import _library
from .media import EncodedPacket, PixelFormat, VideoFormat
from .recording import Recorder
from .v4l2 import Capture, capabilities, devices, set_control


def _json_default(value: object) -> object:
    if isinstance(value, Fraction):
        return {"numerator": value.numerator, "denominator": value.denominator}
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _emit(result: object, machine: bool, *, stream: TextIO | None = None) -> None:
    print(json.dumps(result, default=_json_default, indent=None if machine else 2), file=stream)


def _doctor() -> dict[str, object]:
    try:
        _library()
        native = True
        error = None
    except (OSError, AttributeError) as exc:
        native = False
        error = str(exc)
    return {
        "version": "0.1.0",
        "platform": platform.platform(),
        "v4l2_available": native,
        "v4l2_error": error,
        "record_dependency_present": importlib.util.find_spec("av") is not None,
        "devices": devices(),
    }


@contextmanager
def _stop_on_signal() -> Iterator[None]:
    previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        yield
    finally:
        signal.signal(signal.SIGTERM, previous)


def _run_capture(args: argparse.Namespace) -> int:
    pixel_format = {"h264": PixelFormat.H264, "mjpeg": PixelFormat.MJPEG, "yuyv": PixelFormat.YUYV}
    mode = VideoFormat(pixel_format[args.format], args.width, args.height, Fraction(args.fps))
    if args.seconds <= 0 or not math.isfinite(args.seconds):
        raise ValueError("Duration must be finite and positive")
    if args.command == "record" and mode.pixel_format == PixelFormat.YUYV:
        raise ValueError("Recording needs compressed camera output. Select h264 or mjpeg.")
    selector = cast(str, args.device)
    metrics = None
    recorder = None
    failure = None
    try:
        for control in args.control:
            key, value = control.split("=", 1)
            expected = int(value, 0)
            actual = set_control(selector, int(key, 0), expected)
            if actual != expected:
                raise ValueError(f"Control {key} was set to {actual}, requested {expected}")
        with _stop_on_signal(), Capture(selector, mode, args.buffers) as session:
            try:
                with ExitStack() as stack:
                    recorder = (
                        stack.enter_context(Recorder(Path(args.output), session.negotiated))
                        if args.command == "record"
                        else None
                    )
                    output = (
                        stack.enter_context(Path(args.output).open("xb"))
                        if args.command == "capture" and args.output
                        else None
                    )
                    deadline = time.monotonic() + args.seconds
                    while (remaining := deadline - time.monotonic()) > 0:
                        try:
                            frame = session.read(
                                min(remaining, 2.0), timeout_is_error=remaining > 2.0
                            )
                        except OSError as error:
                            if error.errno in (errno.EAGAIN, errno.EBADMSG, errno.ETIMEDOUT):
                                continue
                            raise
                        if output is not None:
                            output.write(frame.data)
                        if recorder is not None:
                            if not isinstance(frame, EncodedPacket):
                                raise ValueError("Recording source returned an uncompressed frame")
                            recorder.write(frame)
            except KeyboardInterrupt:
                pass
            finally:
                metrics = session.telemetry()
    except (OSError, ValueError, RuntimeError) as error:
        failure = str(error)
    if failure is None and metrics is not None and not metrics.frames:
        failure = "Capture produced no frames"
    result: dict[str, object] = {"telemetry": metrics, "error": failure}
    if recorder is not None:
        result["recording_startup_skipped_packets"] = recorder.startup_skipped_packets
    _emit(result, args.json)
    return int(failure is not None)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="avforge")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("devices", "capabilities", "capture", "record", "benchmark", "doctor"):
        command = commands.add_parser(name)
        command.add_argument("--json", action="store_true", help="Output compact JSON")
        if name == "capabilities":
            command.add_argument("device")
        if name in ("capture", "record", "benchmark"):
            command.add_argument("device")
            command.add_argument("--format", choices=("h264", "mjpeg", "yuyv"), default="h264")
            command.add_argument("--width", type=int, default=1920)
            command.add_argument("--height", type=int, default=1080)
            command.add_argument("--fps", default="30", help="Nominal rate, e.g. 30000/1001")
            command.add_argument("--buffers", type=int, default=4)
            command.add_argument("--seconds", type=float, default=10)
            command.add_argument("--control", action="append", default=[], metavar="ID=VALUE")
        if name in ("capture", "record"):
            command.add_argument("--output", required=name == "record")
    return parser


def main(argv: list[str] | None = None) -> int:
    """! @brief Parse CLI arguments and execute the selected command.
    @param argv Arguments, or None to use process arguments.
    @return Process exit status.
    """
    args = _parser().parse_args(argv)
    try:
        if args.command == "devices":
            _emit(devices(), args.json)
        elif args.command == "capabilities":
            _emit(capabilities(os.fspath(args.device)), args.json)
        elif args.command == "doctor":
            _emit(_doctor(), args.json)
        else:
            return _run_capture(args)
    except (OSError, ValueError, RuntimeError, ZeroDivisionError) as error:
        _emit({"error": str(error)}, args.json, stream=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
