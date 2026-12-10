# Initial release roadmap

1. Verify Forge CI registration and complete hosted CMake, CTest, Ruff, mypy,
   Doxygen, package build and camera-independent Python integration validation.
2. Qualify the real device matrix, timestamp behavior, disconnection,
   controls and container round trips on Renegade and desktop Linux.
3. Confirm the project license and inspect the dependency build configuration for
   any artifacts selected for redistribution before tagging 0.1.0.
4. Add audio acquisition through ALSA and PipeWire and validate a common
   synchronization timeline.
5. Add codec adapters with tested allocation and drain contracts. Candidate
   targets include Rockchip MPP/VPU, V4L2 stateless decoding, VideoCore,
   libcamera, VA-API, Quick Sync, FFmpeg software codecs and Android media
   APIs. Add explicit DMA-BUF ownership only alongside a validated consumer.
6. Prototype transport backends for RTSP, RTP, SRT and WebRTC using the media
   sink contract. Establish bounded backpressure and clock conversion before
   exposing a transport implementation.
