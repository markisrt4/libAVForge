# libAVForge

libAVForge 0.1.0 provides a native Linux V4L2 capture library, typed Python
media contracts, the `avforge` CLI and optional compressed recording.
The V4L2 backend targets embedded and desktop Linux. The Python contracts and
recorder can also be used with independent media sources on other platforms.

| Feature | 0.1.0 scope |
| --- | --- |
| Discovery | V4L2 capture, metadata and memory-to-memory node classification, udev aliases and USB serial ambiguity detection |
| Capabilities | Driver-reported FOURCCs, discrete and ranged dimensions, frame periods and extended control descriptors |
| Acquisition | Single-planar streaming MMAP with H.264, MJPEG or YUYV |
| Recording | H.264 Baseline Annex B to MPEG-TS and MJPEG to NUT through optional PyAV |
| Extension contracts | Audio, synchronization, acquisition, codecs, recording and transport |

Python 3.11 or later and a C compiler with Linux V4L2 headers are needed for
the Linux package. Video device permissions are managed by the host. A
separate CMake build installs the shared library and C header.

On Debian or Ubuntu, run `bash scripts/setup_host.sh` to install the system
packages for building and hardware acceptance. Install the Python package
from your virtual environment.

```sh
python -m pip install '.[record]'
avforge doctor --json
avforge devices --json
avforge capabilities /dev/video0 --json
avforge capture /dev/video0 --format yuyv --width 640 --height 480 --seconds 2
avforge benchmark /dev/video0 --format mjpeg --seconds 30 --json
avforge record /dev/video0 --format h264 --seconds 10 --output capture.ts
avforge record /dev/video0 --format mjpeg --seconds 10 --output capture.nut
```

Select a unique `serial:SERIAL` or a `/dev/v4l/by-path/...` alias when device
numbers can change. A plain capture can optionally save concatenated payloads
using `--output`. Use recording when the output must preserve media timing.
The CLI reports actual capture rates independently of the negotiated frame
period. JSON output includes a nonzero exit status for fatal errors or when a
capture yields zero valid frames.

- [Architecture and interface contracts](docs/architecture.md)
- [Development and Forge CI](docs/development.md)
- [Hardware baseline and acceptance procedure](docs/hardware.md)
- [Dependency and licensing assessment](docs/dependencies.md)
- [Changelog](CHANGELOG.md)
- [MIT license](LICENSE)
- [Release roadmap](docs/roadmap.md)
