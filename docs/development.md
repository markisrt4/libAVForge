# Development and CI

Use the approved branch and keep a clean primary checkout. Inspect merge
status before switching. Obtain authorization for publication separately from
local branch work. The central Forge CI agent policy requires trusted
repository opt-in for agent dispatch. A feature push alone does not authorize
dispatch. Release publication and merge require maintainer action.

`forge-ci.toml` uses the centralized mixed C and Python library profile.
Maintainers register the consumer and validate an exact revision on
GitHub-hosted Ubuntu. Use the approved Forge CI distribution and configure the
central access and status reporting outside this repository. The Python
quality environment must install the `dev` extra. Optional FFmpeg-enabled
integration tests require the Ubuntu `ffmpeg` executable in addition to PyAV.
The core acquisition tests run with no camera attached.

On the hosted runner or in a maintainer-approved development environment:

```sh
python -m pip install '.[dev]'
ruff check .
ruff format --check .
python -m mypy
python -m pytest
python -m build
cmake -S . -B build/native -DBUILD_TESTING=ON
cmake --build build/native
ctest --test-dir build/native --output-on-failure
doxygen Doxyfile
```

To build the native library without tests use `-DBUILD_TESTING=OFF`. To
disable the V4L2 target use `-DAVFORGE_V4L2=OFF`. The Python bindings load
the packaged shared object or an ABI-compatible library selected with
`AVFORGE_NATIVE_LIBRARY`. Linux wheels contain the native backend. Other
platforms can install the typed Python interfaces independently. Build
native source and Python wheels on representative architectures before
distributing binaries. Hardware testing runs on physical systems.

[Forge CI consumer documentation](https://github.com/markisrt4/ForgeMetalWare)
