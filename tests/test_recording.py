import errno
import shutil
import subprocess
from fractions import Fraction
from types import SimpleNamespace

import pytest

from avforge import recording
from avforge.media import EncodedPacket, PixelFormat, Timestamp, TimestampDomain, VideoFormat


def _packet(blob, mode, time_ns):
    return EncodedPacket(blob, mode, Timestamp(time_ns, TimestampDomain.MONOTONIC), 1, True)


@pytest.mark.parametrize(
    ("pixel_format", "codec", "raw_format", "suffix"),
    [
        (PixelFormat.MJPEG, "mjpeg", "mjpeg", ".nut"),
        (PixelFormat.H264, "libx264", "h264", ".ts"),
    ],
)
def test_ffmpeg_passthrough_preserves_payload_and_intervals(
    tmp_path, pixel_format, codec, raw_format, suffix
):
    av = pytest.importorskip("av")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        pytest.skip("FFmpeg executable is needed to generate an independent test fixture")
    arguments = [
        ffmpeg,
        "-v",
        "error",
        "-f",
        "lavfi",
        "-i",
        "color=size=64x64:rate=30",
        "-frames:v",
        "1",
        "-threads",
        "1",
        "-c:v",
        codec,
    ]
    if pixel_format == PixelFormat.H264:
        arguments += ["-profile:v", "baseline", "-tune", "zerolatency"]
    elementary = subprocess.check_output([*arguments, "-f", raw_format, "pipe:1"], timeout=10)
    path = tmp_path / ("sample" + suffix)
    mode = VideoFormat(pixel_format, 64, 64, Fraction(30))
    with recording.Recorder(path, mode, min_free_bytes=0) as target:
        for stamp in (1_000_000_000, 1_040_000_000, 1_120_000_000):
            target.write(_packet(elementary, mode, stamp))
    with av.open(str(path)) as result:
        packets = [packet for packet in result.demux(video=0) if packet.size]
        assert len(packets) == 3
        times = [packet.pts * packet.time_base for packet in packets]
        assert [time - times[0] for time in times] == [0, Fraction(1, 25), Fraction(3, 25)]
        for packet in packets:
            if pixel_format == PixelFormat.MJPEG:
                assert bytes(packet) == elementary
            else:
                # MPEG-TS may add an access-unit delimiter ahead of the unchanged picture.
                assert bytes(packet).endswith(elementary)


class FakeMuxer:
    def __init__(self):
        self.closed = False
        self.packets = []

    def open(self, file, *, mode, format):
        return self

    def add_mux_stream(self, codec_name, rate, **kwargs):
        return object()

    def close(self):
        self.closed = True

    def mux(self, packet):
        self.packets.append(packet)

    class Packet:
        def __init__(self, data):
            self.data = data


def test_recorder_rejects_invalid_timing_and_reports_disk_full(tmp_path, monkeypatch):
    muxer = FakeMuxer()
    monkeypatch.setattr(recording, "_load_muxer", lambda: muxer)
    mode = VideoFormat(PixelFormat.MJPEG, 64, 64, Fraction(30))
    with recording.Recorder(tmp_path / "video.nut", mode, min_free_bytes=0) as recorder:
        recorder.write(_packet(b"jpeg", mode, 123))
        with pytest.raises(ValueError, match="increase"):
            recorder.write(_packet(b"jpeg", mode, 123))
        monkeypatch.setattr(shutil, "disk_usage", lambda path: SimpleNamespace(free=0))
        with pytest.raises(OSError) as caught:
            recorder.write(_packet(b"jpeg", mode, 124))
        assert caught.value.errno == errno.ENOSPC
        with pytest.raises(ValueError, match="failed"):
            recorder.write(_packet(b"jpeg", mode, 125))
    assert muxer.closed and len(muxer.packets) == 1
    assert muxer.packets[0].pts == 0


def test_recording_never_overwrites_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(recording, "_load_muxer", FakeMuxer)
    path = tmp_path / "video.nut"
    path.write_bytes(b"existing")
    mode = VideoFormat(PixelFormat.MJPEG, 64, 64, Fraction(30))
    with pytest.raises(FileExistsError):
        recording.Recorder(path, mode, min_free_bytes=0)
    assert path.read_bytes() == b"existing"


def test_recorder_checks_initial_h264_access_unit(tmp_path, monkeypatch):
    muxer = FakeMuxer()
    monkeypatch.setattr(recording, "_load_muxer", lambda: muxer)
    mode = VideoFormat(PixelFormat.H264, 64, 64, Fraction(30))
    with recording.Recorder(tmp_path / "video.ts", mode, min_free_bytes=0) as recorder:
        recorder.write(_packet(b"\x00\x00\x01\x65\xff", mode, 1))
        assert recorder.startup_skipped_packets == 1
        with pytest.raises(ValueError, match="Baseline"):
            recorder.write(_packet(b"\x00\x00\x01\x67\x64", mode, 1))
        access_unit = b"\x00\x00\x01\x67\x42\x00\x00\x01\x68\x01\x00\x00\x01\x65\xff"
        recorder.write(_packet(access_unit, mode, 2))
    assert muxer.packets[0].data == access_unit
    assert muxer.packets[0].is_keyframe


def test_h264_start_waits_for_idr_and_retains_separate_parameter_sets(tmp_path, monkeypatch):
    muxer = FakeMuxer()
    monkeypatch.setattr(recording, "_load_muxer", lambda: muxer)
    mode = VideoFormat(PixelFormat.H264, 64, 64, Fraction(30))
    sps = bytes.fromhex("0000016742ff")
    pps = bytes.fromhex("00000168ff")
    inter = bytes.fromhex("00000141ff")
    idr = bytes.fromhex("00000165ff")
    with recording.Recorder(tmp_path / "video.ts", mode, min_free_bytes=0) as recorder:
        for time, payload in enumerate((inter, sps, pps, inter, idr, inter)):
            recorder.write(_packet(payload, mode, time * 33_333_333))
        assert recorder.startup_skipped_packets == 4
    assert [packet.data for packet in muxer.packets] == [sps + pps + idr, inter]
    assert [packet.pts for packet in muxer.packets] == [0, 33_333_333]
