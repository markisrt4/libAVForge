/* Exercise the Linux capture state machine against a deterministic ioctl simulator. */
#include "avforge/capture.h"

#include <errno.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <stdarg.h>
#include <stdio.h>
#include <sys/mman.h>

static unsigned char buffers[2][16];
static unsigned queued, mapped, unmapped, stopped, requested_release;
static int fail_streamon;

static int reject(int error)
{
    errno = error;
    return -1;
}

int __wrap_ioctl(int fd, unsigned long command, ...)
{
    (void)fd;
    va_list arguments;
    va_start(arguments, command);
    void *data = va_arg(arguments, void *);
    va_end(arguments);

    switch (command) {
    case VIDIOC_QUERYCAP: {
        struct v4l2_capability *capability = data;
        capability->capabilities = V4L2_CAP_DEVICE_CAPS;
        capability->device_caps = V4L2_CAP_VIDEO_CAPTURE | V4L2_CAP_STREAMING;
        return 0;
    }
    case VIDIOC_S_FMT:
        return 0;
    case VIDIOC_G_FMT: {
        struct v4l2_format *format = data;
        format->fmt.pix.width = 320;
        format->fmt.pix.height = 240;
        return 0;
    }
    case VIDIOC_G_PARM: {
        struct v4l2_streamparm *parameters = data;
        parameters->parm.capture.capability = V4L2_CAP_TIMEPERFRAME;
        parameters->parm.capture.timeperframe = (struct v4l2_fract){1, 15};
        return 0;
    }
    case VIDIOC_S_PARM:
        return 0;
    case VIDIOC_REQBUFS: {
        struct v4l2_requestbuffers *request = data;
        if (request->count == 0)
            ++requested_release;
        else
            request->count = 2;
        return 0;
    }
    case VIDIOC_QUERYBUF: {
        struct v4l2_buffer *buffer = data;
        buffer->length = sizeof(buffers[0]);
        buffer->m.offset = buffer->index * sizeof(buffers[0]);
        return 0;
    }
    case VIDIOC_QBUF:
        ++queued;
        return 0;
    case VIDIOC_STREAMON:
        return fail_streamon ? reject(EIO) : 0;
    case VIDIOC_STREAMOFF:
        ++stopped;
        return 0;
    case VIDIOC_DQBUF: {
        struct v4l2_buffer *buffer = data;
        buffer->index = 0;
        buffer->bytesused = 8;
        buffer->timestamp.tv_sec = 4;
        buffer->timestamp.tv_usec = 5;
        buffer->sequence = 6;
        buffer->flags = V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC;
        return 0;
    }
    default:
        return reject(ENOTTY);
    }
}

void *__wrap_mmap(void *address, size_t length, int protection, int flags, int fd, off_t offset)
{
    (void)address;
    (void)protection;
    (void)flags;
    (void)fd;
    if (length != sizeof(buffers[0]) || (offset != 0 && offset != (off_t)sizeof(buffers[0]))) {
        errno = EINVAL;
        return MAP_FAILED;
    }
    ++mapped;
    return buffers[(size_t)offset / sizeof(buffers[0])];
}

int __wrap_munmap(void *address, size_t length)
{
    if (length != sizeof(buffers[0]) || (address != buffers[0] && address != buffers[1]))
        return reject(EINVAL);
    ++unmapped;
    return 0;
}

int __wrap_poll(struct pollfd *descriptor, nfds_t count, int timeout)
{
    if (count != 1)
        return reject(EINVAL);
    if (!timeout)
        return 0;
    descriptor->revents = POLLIN;
    return 1;
}

/* Fortified glibc builds can route poll through the checked entry point. */
int __wrap___poll_chk(struct pollfd *descriptor, nfds_t count, int timeout, size_t bytes)
{
    if (count > bytes / sizeof(*descriptor))
        return reject(EINVAL);
    return __wrap_poll(descriptor, count, timeout);
}

#define STRINGIFY_VALUE(value) #value
#define STRINGIFY(value) STRINGIFY_VALUE(value)

#define CHECK(expression)                                                                          \
    do {                                                                                           \
        if (!(expression)) {                                                                       \
            fputs(__FILE__ ":" STRINGIFY(__LINE__) ": " #expression " failed\n", stderr);          \
            goto fail;                                                                             \
        }                                                                                          \
    } while (0)

int main(void)
{
    avf_session *session = NULL;
    avf_mode requested = {
        .pixel_format = V4L2_PIX_FMT_MJPEG,
        .width = 640,
        .height = 480,
        .interval_numerator = 1,
        .interval_denominator = 30,
        .buffers = 4,
    };
    avf_mode actual = {0};
    avf_frame frame = {0};
    unsigned char payload[16] = {0};
    for (size_t index = 0; index < sizeof(buffers[0]); ++index)
        buffers[0][index] = 0xa5;

    CHECK(avf_open("/dev/null", 1, &session) == 0);
    CHECK(avf_start(session, &requested, &actual) == 0);
    CHECK(actual.width == 320 && actual.height == 240 && actual.interval_denominator == 15);
    CHECK(actual.buffers == 2 && mapped == 2 && queued == 2);
    CHECK(avf_read(session, 0, payload, sizeof(payload), &frame) == ETIMEDOUT);
    CHECK(avf_read(session, 1, payload, 1, &frame) == EMSGSIZE && queued == 3);
    CHECK(avf_read(session, 1, payload, sizeof(payload), &frame) == 0 && queued == 4);
    CHECK(frame.size == 8 && frame.sequence == 6 && frame.timestamp_ns == INT64_C(4000005000));
    CHECK(frame.flags == V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC && payload[0] == 0xa5);
    buffers[0][0] = 0;
    CHECK(payload[0] == 0xa5);
    avf_close(session);
    session = NULL;
    CHECK(stopped == 1 && unmapped == 2);

    CHECK(avf_open("/dev/null", 1, &session) == 0);
    fail_streamon = 1;
    CHECK(avf_start(session, &requested, &actual) == EIO);
    CHECK(unmapped == 4 && requested_release == 1);
    avf_close(session);
    return 0;

fail:
    avf_close(session);
    return 1;
}
