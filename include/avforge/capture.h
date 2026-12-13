#ifndef AVFORGE_CAPTURE_H
#define AVFORGE_CAPTURE_H

#include <stddef.h>
#include <stdint.h>

/** @file
 * Single-planar Linux V4L2 capture. All functions return zero on success or
 * positive errno. Enumeration ends with EINVAL. Handles are single-threaded.
 */
#ifdef __cplusplus
extern "C" {
#endif

/** Opaque handle for a V4L2 device session. */
typedef struct avf_session avf_session;

/** Effective capabilities and identity of a queried node. */
typedef struct {
    uint32_t flags;      /**< Effective V4L2 device capabilities. */
    char name[32];       /**< Null-terminated kernel card name. */
    char bus[32];        /**< Null-terminated kernel bus identifier. */
    uint32_t codec_kind; /**< 1 decoder, 2 encoder, 0 indeterminate. */
} avf_device;

/** Requested or negotiated video mode. */
typedef struct {
    uint32_t pixel_format;         /**< Little-endian V4L2 FOURCC. */
    uint32_t width;                /**< Frame width in pixels. */
    uint32_t height;               /**< Frame height in pixels. */
    uint32_t stride;               /**< Bytes per row as reported by the driver. */
    uint32_t interval_numerator;   /**< Numerator of the frame interval in seconds. */
    uint32_t interval_denominator; /**< Denominator of the frame interval in seconds. */
    uint32_t buffers;              /**< Number of MMAP buffers. */
    uint32_t capacity;             /**< Largest MMAP buffer size in bytes. */
} avf_mode;

/** A discrete entry or range returned by dimension or timing enumeration. */
typedef struct {
    uint32_t type;        /**< V4L2 discrete, continuous or stepwise enumeration type. */
    uint32_t min_width;   /**< Minimum width in pixels. */
    uint32_t max_width;   /**< Maximum width in pixels. */
    uint32_t step_width;  /**< Width step in pixels. */
    uint32_t min_height;  /**< Minimum height in pixels. */
    uint32_t max_height;  /**< Maximum height in pixels. */
    uint32_t step_height; /**< Height step in pixels. */
    uint32_t min_num;     /**< Numerator of the minimum frame interval in seconds. */
    uint32_t min_den;     /**< Denominator of the minimum frame interval in seconds. */
    uint32_t max_num;     /**< Numerator of the maximum frame interval in seconds. */
    uint32_t max_den;     /**< Denominator of the maximum frame interval in seconds. */
    uint32_t step_num;    /**< Numerator of the frame interval step in seconds. */
    uint32_t step_den;    /**< Denominator of the frame interval step in seconds. */
} avf_range;

/** Driver-reported camera control. */
typedef struct {
    uint32_t id;           /**< V4L2 control identifier. */
    uint32_t type;         /**< V4L2 control type. */
    uint32_t flags;        /**< V4L2 control flags. */
    int64_t minimum;       /**< Minimum supported scalar value. */
    int64_t maximum;       /**< Maximum supported scalar value. */
    int64_t default_value; /**< Driver default value. */
    uint64_t step;         /**< Scalar increment in control-specific units. */
    char name[32];         /**< Null-terminated control name. */
} avf_control;

/** Capture metadata for a copied frame or compressed packet. */
typedef struct {
    size_t size;          /**< Bytes copied into caller-owned storage. */
    int64_t timestamp_ns; /**< Original kernel timestamp converted to nanoseconds. */
    uint32_t sequence;    /**< Original V4L2 frame sequence number. */
    uint32_t flags;       /**< Original V4L2 buffer flags. */
} avf_frame;

/** Query device identity and node capabilities.
 * @param path Device node path.
 * @param device Output descriptor.
 * @return Zero or positive errno.
 */
int avf_probe(const char *path, avf_device *device);

/** Open a discovery or configuration handle.
 * @param path Device node path.
 * @param writable Nonzero for control writes and capture.
 * @param session Output handle, set to NULL on error.
 * @return Zero or positive errno.
 */
int avf_open(const char *path, int writable, avf_session **session);

/** Release streaming, mappings and device descriptor.
 * @param session Live handle or NULL.
 */
void avf_close(avf_session *session);

/** Enumerate capture formats.
 * @param session Live device handle.
 * @param index Driver enumeration index.
 * @param format Output FOURCC.
 * @return Zero or positive errno.
 */
int avf_format(avf_session *session, uint32_t index, uint32_t *format);

/** Enumerate supported dimensions for a FOURCC.
 * @param session Live device handle.
 * @param format Driver-reported FOURCC.
 * @param index Driver enumeration index.
 * @param range Output frame dimension range.
 * @return Zero or positive errno.
 */
int avf_size(avf_session *session, uint32_t format, uint32_t index, avf_range *range);

/** Enumerate frame periods for exact dimensions.
 * @param session Live device handle.
 * @param mode FOURCC and exact dimensions to query.
 * @param index Driver enumeration index.
 * @param range Output frame period range.
 * @return Zero or positive errno.
 */
int avf_interval(avf_session *session, const avf_mode *mode, uint32_t index, avf_range *range);

/** Enumerate extended control descriptors.
 * @param session Live device handle.
 * @param previous Previous control ID, or zero when starting.
 * @param control Output descriptor.
 * @return Zero or positive errno.
 */
int avf_next_control(avf_session *session, uint32_t previous, avf_control *control);

/** Set and read back a scalar control. The driver may clamp the result.
 * @param session Writable device handle.
 * @param id Driver control ID.
 * @param value Requested control value.
 * @param actual Output for the value read back from the driver.
 * @return Zero or positive errno.
 */
int avf_set_control(avf_session *session, uint32_t id, int64_t value, int64_t *actual);

/** Negotiate a mode, verify the format and start MMAP streaming.
 * @param session Writable device handle.
 * @param requested Validated format, dimensions, period and MMAP count.
 * @param actual Driver-verified output mode.
 * @return Zero or positive errno.
 */
int avf_start(avf_session *session, const avf_mode *requested, avf_mode *actual);

/** Poll, dequeue, copy and requeue a frame.
 * @param session Streaming device handle.
 * @param timeout_ms Nonnegative poll timeout in milliseconds.
 * @param data Writable caller-owned buffer.
 * @param capacity Size of @p data in bytes.
 * @param frame Output metadata for the copied buffer.
 * @return Zero or positive errno.
 */
int avf_read(avf_session *session, int timeout_ms, void *data, size_t capacity, avf_frame *frame);

#ifdef __cplusplus
}
#endif
#endif
