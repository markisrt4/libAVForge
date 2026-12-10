# Hardware acceptance

## Baseline observations

The initial platform was a Libre Computer Renegade ROC-RK3328-CC with a
Rockchip RK3328, AArch64 Debian Bookworm and Linux 6.12.73. A UVC camera with
USB VID:PID `32e4:2210` ran over USB 2.0 high-speed. The camera produced
native H.264 Baseline. Earlier testing also observed approximately 15 FPS
despite a 30 FPS request under different camera or lighting conditions.

| Format | Resolution | Sustained FPS | Capture process CPU |
| --- | --- | ---: | ---: |
| H.264 | 1920×1080 | 30.00 | 0.76% |
| H.264 | 1280×720 | 30.00 | 0.67% |
| H.264 | 640×480 | 30.00 | 0.55% |
| MJPEG | 1920×1080 | 30.04 | 0.79% |
| MJPEG | 1280×720 | 30.03 | 0.67% |
| MJPEG | 640×480 | 30.02 | 0.63% |

CPU percentages represent a single core and exclude some system processing.
These short observations predate library acceptance.

## Prepare a Debian or Ubuntu host

Run the host setup script from the repository root. It installs the compiler,
CMake, Linux userspace headers, Python tooling, USB and V4L2 diagnostics, and
FFmpeg. Pass `--list` to inspect the package list. Only system package
installation uses elevated privileges.

```sh
bash scripts/setup_host.sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install '.[record]'
```

If your virtual environment is already active, reuse it and run the pip
command there after host setup. Choose a device marked `capture` in
`avforge devices --json`. A node marked `metadata` can share the same camera
identity and return empty video capabilities.

## Physical procedure

1. Record the library revision, board, operating system, kernel, camera USB
   identity, negotiated USB speed, lighting and filesystem. Use existing
   device permissions. Run `avforge doctor --json`, `devices --json` and
   `capabilities DEVICE --json`. Compare modes and device roles with an
   independent `v4l2-ctl --list-formats-ext` query.
2. Run `bash scripts/benchmark_matrix.sh DEVICE` to request 30 FPS for all
   six baseline modes, 60 seconds each. Pass a second argument to change the
   duration per mode. The script prints negotiated mode, measured FPS, CPU,
   captured and dropped frames, and acquisition errors. It saves the raw
   telemetry, stderr and exit statuses in the printed evidence directory.
   It continues after failed modes and exits nonzero if any mode fails, has
   acquisition errors, or negotiates different dimensions. Compare measured
   FPS and drops against your acceptance criteria. Exercise a 15 FPS
   condition and confirm the telemetry reflects it.
3. Use `avforge capture DEVICE --format yuyv --width 640 --height 480
   --seconds 10 --output raw.yuyv --json`. Verify raw lengths against stride and
   frame height. Set and read back a documented scalar control using
   `--control ID=VALUE`, then restore the initial setting.
4. Record H.264 and MJPEG to their supported containers. Inspect streams and
   packet timestamps with `ffprobe -v error -show_streams -show_packets FILE`
   and independently decode the complete recording for inspection. Verify
   packet timing against an instrumented Python source and check playback on
   normal exit and SIGINT. Repeat on an isolated, capacity-limited filesystem.
5. Open repeated sessions, unplug during capture, and verify error reporting,
   cleanup and subsequent manual reopening. Test identical serial numbers
   across USB devices, and verify that unique topology aliases still work.
   Saturate a test sink to exercise sequence-gap reporting and confirm memory
   use stays bounded. Keep the JSON evidence with the tested revision.
