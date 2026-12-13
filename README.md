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

## Shared video and perception

The wheel includes a typed Python package, `avforge_vision`. Its camera contract
accepts existing BGR arrays. The native `avforge.CameraFrame` owns its storage.
`NativeCamera` exposes that storage through a read-only NumPy view without an
additional pixel copy. The OpenCV V4L2 adapter supports MJPEG, automatic USB
selection and named controls. `open_stream` opens a bounded FFmpeg decoder
for a caller-provided stream URL. The application owns transport status and
authentication.

```python
from avforge_vision.camera_frame_processor import CameraFrameProcessor
from avforge_vision.pipeline import VideoPipeline
from avforge_vision.v4l2_camera import V4L2Camera

pipeline = VideoPipeline(CameraFrameProcessor())
preview = pipeline.subscribe(fps=15)
recording = pipeline.subscribe(capacity=8, overflow="newest")
try:
    with V4L2Camera(None) as camera:
        for _ in range(30):
            pipeline.publish(camera.read())
            # In production, drain each channel on its own consumer thread.
            frame = preview.take()
            if frame is not None:
                print(frame.sequence)
finally:
    pipeline.close()
print(recording.dropped)
```

Use one capture producer. Each subscriber shares the same processed frame.
Treat pixels as immutable and copy before drawing. The default capacity of one
keeps the latest frame. Overflow specifies which frame to discard. A slow
recording consumer can lose frames, so check dropped and skipped counts.
No encoder is started by subscribing. Pass timeout=None to take for a blocking
read. Close wakes readers and permits draining queued frames.

OpenCV is needed for MJPEG, stream decoding and automatic/low-light processing.
Use a system OpenCV build or install opencv-python. Install the optional
`ai` extra for Ultralytics and Supervision. Supply trusted local weights
to YoloModelReadiness. The library does not ship model weights.

```python
from avforge_vision.pipeline import VideoPipeline
from avforge_vision.v4l2_camera import V4L2Camera
from avforge_vision.byte_track_object_tracker import ByteTrackObjectTracker
from avforge_vision.model_readiness import YoloModelReadiness
from avforge_vision.perception_worker import PerceptionWorker
from avforge_vision.yolo_object_detector import LazyYoloObjectDetector

detector = LazyYoloObjectDetector(YoloModelReadiness("/models/yolo11n.pt"))
detector.prepare()
worker = PerceptionWorker(detector, ByteTrackObjectTracker())
worker.start()
try:
    with V4L2Camera(None) as camera:
        pipeline = VideoPipeline()
        for _ in range(100):
            preview_frame = pipeline.publish(camera.read(), inference=worker)
            tracks = worker.latest_tracks
finally:
    worker.stop()
```

The worker replaces stale pending input, resets tracking at start and discards
in-flight results on stop. Compare track sequence and timestamp with the
preview to assess lag. C++ match_boxes assigns labels by maximum IoU with
the GIL released. The portable build uses Python for this association.

On hosts without a compiler, use
`python -m pip install -Cwheel.cmake=false -Cwheel.platlib=false .`
for the portable package. It omits native camera capture and the extension.
The native wheel test suite also exercises real inference when
`AVFORGE_TEST_WEIGHTS` points to trusted YOLO11n weights and the AI extra
is installed. Camera and perception sources were adapted from the MIT-licensed
OpenRoadCode project. See LICENSE for the original notice.
