import ctypes as c
import errno
import json
from fractions import Fraction

import pytest

from avforge import cli, v4l2
from avforge._native import _Device, _Frame, _Mode
from avforge.media import (
    DeviceKind,
    EncodedPacket,
    MediaDevice,
    PixelFormat,
    TimestampDomain,
    VideoFormat,
)


@pytest.mark.parametrize(
    ("previous", "current", "expected"),
    [
        (None, 9, (0, False)),
        (0xFFFFFFFF, 0, (0, False)),
        (0xFFFFFFFE, 1, (2, True)),
        (12, 12, (0, True)),
        (12, 3, (0, True)),
        (12, 15, (2, True)),
    ],
)
def test_sequence_arithmetic(previous, current, expected):
    assert v4l2._sequence_gap(previous, current) == expected


def test_codec_roles():
    device = _Device()
    device.flags = 0x8001
    assert v4l2._kind(device) is DeviceKind.CODEC
    device.codec_kind = 1
    assert v4l2._kind(device) is DeviceKind.DECODER
    device.codec_kind = 2
    assert v4l2._kind(device) is DeviceKind.ENCODER
    device.flags = 0x00800000
    assert v4l2._kind(device) is DeviceKind.METADATA


def test_serial_ambiguity(monkeypatch):
    device = MediaDevice(
        "/dev/video9", "Camera", DeviceKind.CAPTURE, serial="repeat", duplicate_serial=True
    )
    monkeypatch.setattr(v4l2, "devices", lambda: (device,))
    with pytest.raises(ValueError, match="Ambiguous"):
        v4l2._resolve("serial:repeat")


class FakeCapture:
    def __init__(self, setup_status=0):
        self.setup_status = setup_status
        self.closes = 0
        self.reads = iter(
            [
                (0, 3, 8),
                (0x40, 6, 0),
                (0, 7, 8),
                (errno.ENODEV, 0, 0),
            ]
        )

    def avf_open(self, path, writable, pointer):
        c.cast(pointer, c.POINTER(c.c_void_p)).contents.value = 1
        return 0

    def avf_start(self, handle, request, actual):
        if self.setup_status:
            return self.setup_status
        config = c.cast(request, c.POINTER(_Mode)).contents
        output = c.cast(actual, c.POINTER(_Mode)).contents
        output.width = config.width // 2
        output.height = config.height // 2
        output.num, output.den = 1, 15
        output.capacity, output.buffers = 16, 4
        return 0

    def avf_close(self, handle):
        self.closes += 1

    def avf_read(self, handle, timeout, storage, capacity, pointer):
        code, sequence, size = next(self.reads)
        if code in (errno.ENODEV, errno.ETIMEDOUT):
            return code
        frame = c.cast(pointer, c.POINTER(_Frame)).contents
        frame.sequence = sequence
        frame.timestamp_ns = sequence * 10_000_000
        frame.flags = code | 0x2000
        frame.size = size
        c.memset(storage, sequence, size)
        return 0


def test_capture_lifecycle_and_telemetry(monkeypatch):
    fake = FakeCapture()
    monkeypatch.setattr(v4l2, "_library", lambda: fake)
    with v4l2.Capture("/dev/video9", VideoFormat(PixelFormat.MJPEG, 640, 480, Fraction(30))) as cap:
        first = cap.read()
        assert isinstance(first, EncodedPacket)
        assert first.timestamp.domain is TimestampDomain.MONOTONIC
        assert first.sequence == 3
        with pytest.raises(OSError, match="corrupt"):
            cap.read()
        second = cap.read()
        assert first.data == bytes([3]) * 8 and second.data == bytes([7]) * 8
        with pytest.raises(OSError) as caught:
            cap.read()
        assert caught.value.errno == errno.ENODEV
        stats = cap.telemetry()
        assert (stats.requested.width, stats.negotiated.width) == (640, 320)
        assert (stats.requested.fps, stats.negotiated.fps) == (30, 15)
        assert stats.dropped == 2 and stats.discontinuities == 1
        assert stats.frames == stats.packets == stats.errors == 2
        assert stats.corrupt_frames == 1 and stats.connected is False
        assert stats.peak_payload_fraction == 0.5
    assert fake.closes == 1


def test_start_failure_closes_handle(monkeypatch):
    fake = FakeCapture(setup_status=errno.EBUSY)
    monkeypatch.setattr(v4l2, "_library", lambda: fake)
    with pytest.raises(OSError) as caught:
        v4l2.Capture("/dev/video9", VideoFormat(PixelFormat.MJPEG, 640, 480, Fraction(30)))
    assert caught.value.errno == errno.EBUSY
    assert fake.closes == 1


def test_json_commands(monkeypatch, capsys):
    monkeypatch.setattr(cli, "devices", lambda: ())
    assert cli.main(["devices", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["benchmark", "/bad", "--seconds", "nan", "--json"]) == 1
    assert "Duration" in json.loads(capsys.readouterr().err)["error"]


def test_native_binding_rejects_non_device():
    library = v4l2._library()
    info = _Device()
    assert library.avf_probe(b"/dev/null", c.byref(info)) == errno.ENOTTY


def test_raw_capture_preserves_unclassified_clock_and_owns_data(monkeypatch):
    fake = FakeCapture()
    fake.reads = iter([(0x4000, 0, 8)])
    monkeypatch.setattr(v4l2, "_library", lambda: fake)
    mode = VideoFormat(PixelFormat.YUYV, 640, 480, Fraction(30))
    with v4l2.Capture("/dev/video9", mode) as capture:
        frame = capture.read()
        assert capture.telemetry().latency_s is None
    assert frame.timestamp.domain is TimestampDomain.UNKNOWN
    assert frame.timestamp.observed_monotonic_ns is not None
    assert frame.data == bytes(8)


def test_final_poll_expiry_is_not_an_acquisition_error(monkeypatch):
    fake = FakeCapture()
    fake.reads = iter([(errno.ETIMEDOUT, 0, 0), (errno.ETIMEDOUT, 0, 0)])
    monkeypatch.setattr(v4l2, "_library", lambda: fake)
    mode = VideoFormat(PixelFormat.MJPEG, 640, 480, Fraction(30))
    with v4l2.Capture("/dev/video9", mode) as capture:
        with pytest.raises(TimeoutError):
            capture.read(0.01, timeout_is_error=False)
        assert capture.telemetry().errors == 0
        with pytest.raises(TimeoutError):
            capture.read(2.0)
        assert capture.telemetry().errors == 1
