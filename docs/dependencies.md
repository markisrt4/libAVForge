# Dependency and licensing assessment

| Dependency | Use | Distribution considerations |
| --- | --- | --- |
| C runtime and Linux V4L2 UAPI | Native acquisition on Linux | System runtime and exported kernel headers with the Linux syscall exception |
| CPython and setuptools | Python runtime and package build | PSF License for CPython, MIT for setuptools |
| PyAV | Optional Python adapter for FFmpeg packet and container APIs | BSD-3-Clause. Installed separately through the recording extra |
| FFmpeg libraries | Optional MPEG-TS and NUT muxing | LGPL-2.1-or-later in the default upstream configuration. GPL components, other flags and external libraries can change redistribution obligations |
| CMake, Doxygen, Ruff, mypy, pytest and Forge CI | Build, documentation and checks | Build-time or development-only tools. No runtime dependency on Forge packages |

This repository does not vendor multimedia binaries, ship encoder libraries, or
invoke an encoder in its recording path. PyAV binary distributions can embed
FFmpeg with different build flags. Before redistributing a dependency or a
bundled application, inspect the exact FFmpeg configuration, linkage, notices
and corresponding-source obligations. In particular, GPL-enabled builds and
nonfree configurations need separate review. The H.264 license and patent
position depends on deployment and jurisdiction. An appropriately configured
system FFmpeg build may be used with a compatible source build of PyAV.

MPEG-TS recording uses Annex B access units and a container-selected time
base. NUT carries MJPEG with per-packet PTS. The recorder normalizes time to
the first sample and then rescales to container ticks. It accepts H.264
Baseline and starts at the first IDR with available SPS and PPS. Parameter
sets from earlier buffers are retained within a 64 KiB limit. The CLI reports
startup packets skipped before the IDR separately from capture drops. The
recorder assigns DTS equal to PTS.
Keep acquisition timestamps separately if the original absolute clock
origin or sub-tick precision is needed. The recorder checks available disk
space before muxing and propagates mux, sync and close failures. An output
affected by a write failure can remain incomplete.

libAVForge is released under the [MIT license](../LICENSE). Third-party
components retain their own licenses and distribution terms.
See the [FFmpeg legal notes](https://ffmpeg.org/legal.html) and
[PyAV license](https://github.com/PyAV-Org/PyAV/blob/v17.0.0/LICENSE.txt).
