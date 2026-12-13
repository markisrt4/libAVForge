# libAVForge
Hardware-independent audio and video acquisition, processing, encoding, decoding, recording, and streaming framework with native hardware acceleration.

## Vision migration

The first C++20 component is a header-only frame type and a thread-safe
single-slot handoff for live perception. Link the avforge_core CMake target
and include <avforge/frame.hpp>. To build and run the standalone test:

```sh
cmake -S . -B build
cmake --build build
ctest --test-dir build --output-on-failure
```

For Python, run these commands in a virtual environment with a C++20 compiler:

```sh
python -m pip install .
python -m unittest discover -s tests
```

Example with an OpenRoadCode camera frame:

```python
from avforge import CameraFrame, LatestFrame

pending = LatestFrame()
source = camera.read()
replaced = pending.submit(CameraFrame(source.image, source.timestamp_s, source.sequence))
frame = pending.take()  # None when empty
```

Python input must be a contiguous H × W × 3 uint8 NumPy array in BGR order.
Construction takes one snapshot. Keep the input stable until construction
returns. Each image property access then shares the native pixels through
a read-only NumPy view. Use frame.image.copy() for drawing overlays.

Submit replaces any pending frame in arrival order. Take removes it without
waiting for a new frame. Use one slot per independent consumer that tolerates
dropped frames. Recording requires a separate buffering policy.
OpenRoadCode still uses its existing drivers and inference pipeline.

## Linux camera capture

Link avforge_v4l2 and include <avforge/camera.hpp> for C++. The Camera
interface exposes open, is_open, read and close. Linux builds require
linux/videodev2.h. The Python wheel includes the backend on Linux.

```python
from avforge import V4L2Camera

for device in V4L2Camera.devices():
    print(device.path, device.name, device.formats)

camera = V4L2Camera("/dev/video0", width=640, height=480, fps=30)
camera.open()
try:
    print(camera.width, camera.height, camera.fps)
    for control in camera.controls():
        print(control.id, control.name, control.minimum, control.maximum)
    frame = camera.read()
finally:
    camera.close()
print(frame.sequence, frame.timestamp_s, frame.image.shape)
```

Discovery lists accessible single-plane streaming capture devices and all
driver FourCCs. Capture currently supports BGR3 and YUYV only. YUYV conversion
assumes limited-range BT.601. MJPEG-only devices require a decoder.
The driver can adjust the requested dimensions and integer rate. Omit fps
to keep the driver default. A reported rate of zero means unknown.

Use get_control(id) and set_control(id, value) for integer, boolean and
menu controls. Menu values are driver indices. Drivers may reject inactive,
read-only or unavailable settings.

Each read waits up to two seconds for readiness and copies or converts
mapped rows into a frame-owned BGR array before returning the buffer.
Sequence numbers count successful reads from zero per open. Timestamps
use monotonic seconds at dequeue. Calls on a camera are serialized, so
close waits for an in-flight read. Blocking operations release the Python GIL.

The Linux CTest simulates driver requests over a mapped temporary file.
For a physical smoke test run the example with an accessible camera, verify
the negotiated mode and colors, and repeat after closing the device.
