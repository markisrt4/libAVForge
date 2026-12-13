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
Camera drivers and inference still run in OpenRoadCode.
