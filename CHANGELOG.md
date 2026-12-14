# Changelog

## 0.1.0

- Added the native Linux V4L2 library and typed Python bindings for device
  discovery, capability queries, control readback, and H.264, MJPEG and YUYV
  capture. Capture preserves kernel timestamps and sequence numbers and
  reports negotiated modes, measured frame rates and acquisition errors.
- Added optional compressed recording through PyAV. Supported outputs are
  H.264 Baseline in MPEG-TS and MJPEG in NUT. Recording preserves relative
  packet timing and waits for a decodable H.264 starting point.
- Added the `avforge` CLI, Debian and Ubuntu setup, and a six-mode hardware
  benchmark. Audio acquisition, codec acceleration and streaming transports
  remain extension points.
- Added CMake and Python packaging, native and Python regression tests, and
  mixed-language Forge CI validation.

Hosted Forge CI passed on the code revision preceding these release metadata
changes. Hardware smoke tests exercised MJPEG capture and recording on a Linux
VM, a six-mode capture matrix, and H.264 recording and reconnect on the
Renegade. The Renegade recording reported five dropped frames in one sequence
gap. See the validation evidence and acceptance procedure below.

[Hosted validation](https://github.com/markisrt4/forge-ci/actions/runs/49317561325) ·
[Hardware acceptance](docs/hardware.md) · [Dependency licensing](docs/dependencies.md)
