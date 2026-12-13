#include "avforge/capture.h"

#include <errno.h>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define AVF_MAX_BUFFERS 32

/** One driver-owned buffer mapped into the process. */
struct mapping {
    void *address; /**< Start of the mapped region. */
    size_t length; /**< Length of the mapped region in bytes. */
};

/** Private state behind a Linux V4L2 capture handle. */
struct avf_session {
    int fd;                                   /**< Open device file descriptor. */
    unsigned count;                           /**< Number of active mappings. */
    int streaming;                            /**< Nonzero after streaming starts successfully. */
    struct mapping mappings[AVF_MAX_BUFFERS]; /**< Buffers indexed by their V4L2 slot. */
};

static int call(int fd, unsigned long operation, void *argument)
{
    int result;
    do {
        result = ioctl(fd, operation, argument);
    } while (result < 0 && errno == EINTR);
    return result < 0 ? errno : 0;
}

/* The caller validates both extents and supplies non-overlapping storage. */
static void copy_bytes(unsigned char *restrict target, const unsigned char *restrict source,
                       size_t length)
{
    for (size_t index = 0; index < length; ++index)
        target[index] = source[index];
}

static void copy_name(char target[32], const void *source)
{
    copy_bytes((unsigned char *)target, source, 31);
    target[31] = 0;
}

int avf_open(const char *path, int writable, avf_session **output)
{
    *output = NULL;
    avf_session *session = calloc(1, sizeof(*session));
    if (!session)
        return ENOMEM;
    session->fd = open(path, (writable ? O_RDWR : O_RDONLY) | O_NONBLOCK | O_CLOEXEC);
    if (session->fd < 0) {
        int error = errno;
        free(session);
        return error;
    }
    *output = session;
    return 0;
}

static void stop(avf_session *session)
{
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (session->streaming)
        call(session->fd, VIDIOC_STREAMOFF, &type);
    for (unsigned index = 0; index < session->count; ++index)
        munmap(session->mappings[index].address, session->mappings[index].length);
    session->streaming = 0;
    session->count = 0;
}

void avf_close(avf_session *session)
{
    if (!session)
        return;
    stop(session);
    close(session->fd);
    free(session);
}

static unsigned format_classes(int fd, enum v4l2_buf_type type)
{
    unsigned classes = 0;
    struct v4l2_fmtdesc format = {.type = type};
    int error;
    for (; !(error = call(fd, VIDIOC_ENUM_FMT, &format)); ++format.index)
        classes |= (format.flags & V4L2_FMT_FLAG_COMPRESSED) ? 2 : 1;
    return error == EINVAL ? classes : 0;
}

static int query(int fd, avf_device *device)
{
    struct v4l2_capability caps = {0};
    int error = call(fd, VIDIOC_QUERYCAP, &caps);
    if (error)
        return error;
    device->flags = caps.capabilities & V4L2_CAP_DEVICE_CAPS ? caps.device_caps : caps.capabilities;
    device->codec_kind = 0;
    if (device->flags & (V4L2_CAP_VIDEO_M2M | V4L2_CAP_VIDEO_M2M_MPLANE)) {
        int multi = device->flags & V4L2_CAP_VIDEO_M2M_MPLANE;
        unsigned output = format_classes(fd, multi ? V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE
                                                   : V4L2_BUF_TYPE_VIDEO_OUTPUT);
        unsigned capture = format_classes(fd, multi ? V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE
                                                    : V4L2_BUF_TYPE_VIDEO_CAPTURE);
        if (output == 2 && capture == 1)
            device->codec_kind = 1;
        if (output == 1 && capture == 2)
            device->codec_kind = 2;
    }
    copy_name(device->name, caps.card);
    copy_name(device->bus, caps.bus_info);
    return 0;
}

int avf_probe(const char *path, avf_device *device)
{
    avf_session *session;
    int error = avf_open(path, 0, &session);
    if (error)
        return error;
    error = query(session->fd, device);
    avf_close(session);
    return error;
}

int avf_format(avf_session *session, uint32_t index, uint32_t *format)
{
    struct v4l2_fmtdesc desc = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .index = index};
    int error = call(session->fd, VIDIOC_ENUM_FMT, &desc);
    if (!error)
        *format = desc.pixelformat;
    return error;
}

int avf_size(avf_session *session, uint32_t format, uint32_t index, avf_range *range)
{
    struct v4l2_frmsizeenum size = {.index = index, .pixel_format = format};
    int error = call(session->fd, VIDIOC_ENUM_FRAMESIZES, &size);
    if (error)
        return error;
    *range = (avf_range){.type = size.type};
    if (size.type == V4L2_FRMSIZE_TYPE_DISCRETE) {
        range->min_width = range->max_width = size.discrete.width;
        range->min_height = range->max_height = size.discrete.height;
    } else {
        range->min_width = size.stepwise.min_width;
        range->max_width = size.stepwise.max_width;
        range->step_width = size.stepwise.step_width;
        range->min_height = size.stepwise.min_height;
        range->max_height = size.stepwise.max_height;
        range->step_height = size.stepwise.step_height;
    }
    return 0;
}

int avf_interval(avf_session *session, const avf_mode *mode, uint32_t index, avf_range *range)
{
    struct v4l2_frmivalenum interval = {.index = index,
                                        .pixel_format = mode->pixel_format,
                                        .width = mode->width,
                                        .height = mode->height};
    int error = call(session->fd, VIDIOC_ENUM_FRAMEINTERVALS, &interval);
    if (error)
        return error;
    *range = (avf_range){.type = interval.type};
    if (interval.type == V4L2_FRMIVAL_TYPE_DISCRETE) {
        range->min_num = range->max_num = interval.discrete.numerator;
        range->min_den = range->max_den = interval.discrete.denominator;
    } else {
        range->min_num = interval.stepwise.min.numerator;
        range->min_den = interval.stepwise.min.denominator;
        range->max_num = interval.stepwise.max.numerator;
        range->max_den = interval.stepwise.max.denominator;
        range->step_num = interval.stepwise.step.numerator;
        range->step_den = interval.stepwise.step.denominator;
    }
    return 0;
}

int avf_next_control(avf_session *session, uint32_t previous, avf_control *control)
{
    struct v4l2_query_ext_ctrl info = {.id = previous | V4L2_CTRL_FLAG_NEXT_CTRL};
    int error = call(session->fd, VIDIOC_QUERY_EXT_CTRL, &info);
    if (error)
        return error;
    *control = (avf_control){.id = info.id,
                             .type = info.type,
                             .flags = info.flags,
                             .minimum = info.minimum,
                             .maximum = info.maximum,
                             .default_value = info.default_value,
                             .step = info.step};
    copy_name(control->name, info.name);
    return 0;
}

int avf_set_control(avf_session *session, uint32_t id, int64_t value, int64_t *actual)
{
    struct v4l2_query_ext_ctrl info = {.id = id};
    int error = call(session->fd, VIDIOC_QUERY_EXT_CTRL, &info);
    if (error)
        return error;
    switch (info.type) {
    case V4L2_CTRL_TYPE_INTEGER:
    case V4L2_CTRL_TYPE_BOOLEAN:
    case V4L2_CTRL_TYPE_MENU:
    case V4L2_CTRL_TYPE_INTEGER_MENU:
    case V4L2_CTRL_TYPE_INTEGER64:
        break;
    default:
        return ENOTSUP;
    }
    if (info.flags & (V4L2_CTRL_FLAG_HAS_PAYLOAD | V4L2_CTRL_FLAG_WRITE_ONLY))
        return ENOTSUP;
    if (value < info.minimum || value > info.maximum)
        return ERANGE;
    struct v4l2_ext_control control = {.id = id};
    if (info.type == V4L2_CTRL_TYPE_INTEGER64)
        control.value64 = value;
    else
        control.value = (int32_t)value;
    struct v4l2_ext_controls controls = {.count = 1, .controls = &control};
    error = call(session->fd, VIDIOC_S_EXT_CTRLS, &controls);
    if (!error)
        error = call(session->fd, VIDIOC_G_EXT_CTRLS, &controls);
    if (!error)
        *actual = info.type == V4L2_CTRL_TYPE_INTEGER64 ? control.value64 : control.value;
    return error;
}

static int configure(avf_session *session, const avf_mode *request, avf_mode *actual)
{
    avf_device device;
    int error = query(session->fd, &device);
    if (error)
        return error;
    if (!(device.flags & V4L2_CAP_VIDEO_CAPTURE) || !(device.flags & V4L2_CAP_STREAMING) ||
        device.flags & (V4L2_CAP_VIDEO_M2M | V4L2_CAP_VIDEO_M2M_MPLANE))
        return ENOTSUP;
    struct v4l2_format format = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE,
                                 .fmt.pix = {.width = request->width,
                                             .height = request->height,
                                             .pixelformat = request->pixel_format,
                                             .field = V4L2_FIELD_ANY}};
    error = call(session->fd, VIDIOC_S_FMT, &format);
    if (!error)
        error = call(session->fd, VIDIOC_G_FMT, &format);
    if (error)
        return error;
    if (format.fmt.pix.pixelformat != request->pixel_format)
        return ENOTSUP;
    *actual = (avf_mode){.pixel_format = format.fmt.pix.pixelformat,
                         .width = format.fmt.pix.width,
                         .height = format.fmt.pix.height,
                         .stride = format.fmt.pix.bytesperline};

    struct v4l2_streamparm params = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE};
    error = call(session->fd, VIDIOC_G_PARM, &params);
    if (error == EINVAL || error == ENOTTY)
        return 0;
    if (error)
        return error;
    if (params.parm.capture.capability & V4L2_CAP_TIMEPERFRAME) {
        params.parm.capture.timeperframe =
            (struct v4l2_fract){request->interval_numerator, request->interval_denominator};
        error = call(session->fd, VIDIOC_S_PARM, &params);
        if (!error)
            error = call(session->fd, VIDIOC_G_PARM, &params);
        if (error)
            return error;
    }
    actual->interval_numerator = params.parm.capture.timeperframe.numerator;
    actual->interval_denominator = params.parm.capture.timeperframe.denominator;
    return 0;
}

static int queue_buffers(avf_session *session, unsigned count, avf_mode *actual)
{
    for (unsigned index = 0; index < count; ++index) {
        struct v4l2_buffer buffer = {
            .type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory = V4L2_MEMORY_MMAP, .index = index};
        int error = call(session->fd, VIDIOC_QUERYBUF, &buffer);
        if (error)
            return error;
        void *address = mmap(NULL, buffer.length, PROT_READ | PROT_WRITE, MAP_SHARED, session->fd,
                             buffer.m.offset);
        if (address == MAP_FAILED)
            return errno;
        session->mappings[index] = (struct mapping){address, buffer.length};
        ++session->count;
        if (buffer.length > actual->capacity)
            actual->capacity = buffer.length;
        error = call(session->fd, VIDIOC_QBUF, &buffer);
        if (error)
            return error;
    }
    return 0;
}

int avf_start(avf_session *session, const avf_mode *requested, avf_mode *actual)
{
    if (session->streaming)
        return EBUSY;
    if (requested->pixel_format != V4L2_PIX_FMT_H264 &&
        requested->pixel_format != V4L2_PIX_FMT_MJPEG &&
        requested->pixel_format != V4L2_PIX_FMT_YUYV)
        return ENOTSUP;
    if (requested->buffers < 2 || requested->buffers > AVF_MAX_BUFFERS || !requested->width ||
        !requested->height || !requested->interval_numerator || !requested->interval_denominator)
        return EINVAL;
    int error = configure(session, requested, actual);
    if (error)
        return error;
    struct v4l2_requestbuffers buffers = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE,
                                          .memory = V4L2_MEMORY_MMAP,
                                          .count = requested->buffers};
    error = call(session->fd, VIDIOC_REQBUFS, &buffers);
    if (error)
        return error;
    if (buffers.count < 2 || buffers.count > AVF_MAX_BUFFERS)
        error = ENOBUFS;
    else
        error = queue_buffers(session, buffers.count, actual);
    enum v4l2_buf_type type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    if (!error)
        error = call(session->fd, VIDIOC_STREAMON, &type);
    if (error) {
        stop(session);
        buffers.count = 0;
        call(session->fd, VIDIOC_REQBUFS, &buffers);
        return error;
    }
    session->streaming = 1;
    actual->buffers = session->count;
    return 0;
}

int avf_read(avf_session *session, int timeout_ms, void *data, size_t capacity, avf_frame *frame)
{
    if (!session->streaming || timeout_ms < 0)
        return EINVAL;
    struct pollfd descriptor = {.fd = session->fd, .events = POLLIN};
    int result = poll(&descriptor, 1, timeout_ms);
    if (result < 0)
        return errno;
    if (!result)
        return ETIMEDOUT;
    if (descriptor.revents & (POLLHUP | POLLNVAL))
        return ENODEV;
    if (!(descriptor.revents & POLLIN))
        return EIO;
    struct v4l2_buffer buffer = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory = V4L2_MEMORY_MMAP};
    int error = call(session->fd, VIDIOC_DQBUF, &buffer);
    if (error)
        return error;
    if (buffer.index >= session->count)
        return EPROTO;
    const struct mapping *mapping = &session->mappings[buffer.index];
    if (buffer.bytesused > mapping->length || buffer.bytesused > capacity)
        error = EMSGSIZE;
    else {
        copy_bytes(data, mapping->address, buffer.bytesused);
        *frame = (avf_frame){.size = buffer.bytesused,
                             .sequence = buffer.sequence,
                             .flags = buffer.flags,
                             .timestamp_ns = (int64_t)buffer.timestamp.tv_sec * 1000000000 +
                                             (int64_t)buffer.timestamp.tv_usec * 1000};
    }
    int queue_error = call(session->fd, VIDIOC_QBUF, &buffer);
    return queue_error ? queue_error : error;
}
