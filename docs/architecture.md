# Architecture and interface contracts

```mermaid
flowchart LR
    A["V4L2 driver and MMAP buffers"] --> B["Native poll, dequeue, copy and requeue"]
    B --> C["Typed Python capture session"]
    C --> D["Owned YUYV frame or encoded packet"]
    D --> E["Caller or media sink"]
    D --> F["PyAV compressed muxer"]
    F --> G["Timed recording"]
    C --> H["Telemetry"]
```

<div class="forge-diagram-legend">
Legend. Boxes show components or data values. Arrows show data flow. The
recording path accepts compressed packets. Telemetry observes the session.
</div>

```mermaid
sequenceDiagram
    participant Caller
    participant Capture
    participant V4L2
    Caller->>Capture: Open with requested mode and buffer count
    Capture->>V4L2: Verify mode, map, queue, stream on
    Caller->>Capture: Read with bounded poll timeout
    V4L2-->>Capture: Dequeued buffer and metadata
    Capture->>Capture: Copy payload to caller storage
    Capture->>V4L2: Requeue kernel buffer
    Capture-->>Caller: Immutable frame or packet
    Caller->>Capture: Close
    Capture->>V4L2: Stream off, unmap and close
```

<div class="forge-diagram-legend">
Legend. Participants own their resources. Solid arrows indicate actions.
Dashed arrows return data. Read repeats until the caller stops the session.
</div>

The C ABI uses positive errno return values and caller-owned structs and
storage. Pass valid pointers and ensure one thread owns each handle. Python
opens and closes capture and recording sessions through context managers or
explicit `close()`. Close is idempotent in Python. Native handles become
invalid once closed. Python copies to immutable `bytes` before returning, so
an outstanding frame remains valid after subsequent reads and device close.
No background thread or application queue is allocated. A slow sink applies
backpressure to capture and can cause driver sequence gaps.

Kernel timestamps retain their values, clock domain and timestamp-source flags. Each sample also carries the host
monotonic read-completion time in nanoseconds.
Monotonic timestamps can be compared with the host monotonic clock on the same
system. For unknown or copied timestamps there is no latency estimate.
Synchronization backends can implement `ClockMapper` to translate clock
domains into a common timeline. The source timestamp remains available for
diagnostics and recording. Audio formats and samples describe future backends.

Decoder and encoder interfaces submit immutable input and explicitly drain
delayed output. Recording and transport sinks are synchronous. Future
DMA-BUF support needs a separate explicit lifetime contract for exported
descriptors, fences, and downstream completion before requeue.

## Telemetry units and interpretation

| Field | Unit or interpretation |
| --- | --- |
| Width, height, stride | Pixels, pixels, bytes per row |
| Requested and negotiated FPS | Rational Hz, nullable for unreported timing |
| Enumerated frame periods | Rational seconds per frame |
| Measured FPS | Valid frames per second across the first-to-last dequeue completion interval |
| Bytes, RSS, recording reserve | Bytes, with current process RSS read from Linux procfs |
| Bitrate | Captured payload bits per second averaged from session start |
| Kernel timestamp | Integer nanoseconds in the original clock domain |
| Timeout, duration, latency | Seconds. Latency spans kernel timestamp to completed native read |
| CPU utilization | Process CPU seconds divided by elapsed seconds. 1.0 represents one core |
| Buffer utilization | Peak payload bytes divided by maximum mapped buffer capacity. Mapped count reports live allocations |
| Frames, packets, dropped, discontinuities, errors, corrupt frames | Counts. Frames include compressed captures, packets count compressed captures only |
| Connection | True while open, false after explicit disconnect, null after a normal close or a failure of undetermined cause |

The sequence counter uses unsigned 32-bit wraparound. Forward gaps below half
the sequence space contribute an estimated loss count. Duplicates and
backward jumps contribute a discontinuity with unknown loss. Corrupt and empty
buffers count as acquisition errors separately. Driver sequence numbers can
miss losses upstream of the kernel. The peak buffer payload fraction measures
memory utilization. V4L2 queue occupancy is unavailable through this API.

The timed CLI treats an expired poll bounded by the run deadline as normal
completion. Full capture poll timeouts still count as acquisition errors.
