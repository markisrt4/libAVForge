#include <avforge/camera.hpp>
#include <cstring>
#include <linux/videodev2.h>
#include <unistd.h>

namespace {
bool yuyv = false, damaged = false, reject_start = true;
int queued = 0, stopped = 0, brightness = 10;

void require(bool ok) {
    if (!ok) throw std::runtime_error("Unexpected camera behavior");
}

template<class F> void expect_error(F action) {
    try { action(); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("Expected camera failure");
}
}

// Only the driver requests are simulated. open, mmap, poll and close use a real file.
extern "C" int __wrap_ioctl(int, unsigned long op, void* arg) {
    switch (op) {
    case VIDIOC_QUERYCAP: {
        auto& caps = *static_cast<v4l2_capability*>(arg);
        caps.capabilities = V4L2_CAP_VIDEO_CAPTURE | V4L2_CAP_STREAMING;
        caps.card[0] = 'T';
        return 0;
    }
    case VIDIOC_S_FMT: {
        auto& pix = static_cast<v4l2_format*>(arg)->fmt.pix;
        if (yuyv && pix.pixelformat != V4L2_PIX_FMT_YUYV) break;
        pix.width = pix.height = 2;
        pix.bytesperline = 8;
        pix.sizeimage = 16;
        return 0;
    }
    case VIDIOC_S_PARM: {
        auto& t = static_cast<v4l2_streamparm*>(arg)->parm.capture.timeperframe;
        require(t.numerator == 1 && t.denominator == 30);
        t.denominator = 25;
        return 0;
    }
    case VIDIOC_REQBUFS:
        static_cast<v4l2_requestbuffers*>(arg)->count = 1;
        return 0;
    case VIDIOC_QUERYBUF:
        static_cast<v4l2_buffer*>(arg)->length = 16;
        return 0;
    case VIDIOC_QBUF: ++queued; return 0;
    case VIDIOC_DQBUF:
        static_cast<v4l2_buffer*>(arg)->bytesused = damaged ? 3 : 16;
        return 0;
    case VIDIOC_STREAMON:
        if (reject_start) break;
        return 0;
    case VIDIOC_STREAMOFF: ++stopped; return 0;
    case VIDIOC_QUERYCTRL: {
        auto& q = *static_cast<v4l2_queryctrl*>(arg);
        if (q.id != V4L2_CTRL_FLAG_NEXT_CTRL) break;
        q.id = V4L2_CID_BRIGHTNESS;
        q.type = V4L2_CTRL_TYPE_INTEGER;
        std::memcpy(q.name, "Brightness", 11);
        q.maximum = 255;
        return 0;
    }
    case VIDIOC_S_CTRL:
        brightness = static_cast<v4l2_control*>(arg)->value;
        return 0;
    case VIDIOC_G_CTRL:
        static_cast<v4l2_control*>(arg)->value = brightness;
        return 0;
    }
    errno = EINVAL;
    return -1;
}

int main() {
    char path[] = "/tmp/avforge-XXXXXX";
    int fd = mkstemp(path);
    require(fd >= 0);
    const unsigned char data[16] = {16,128,235,128,5,6,0,0,7,8,9,10,11,12};
    require(write(fd, data, sizeof data) == sizeof data);
    avforge::V4L2Camera cam(path, {640,480,30});
    expect_error([&] { cam.open(); });
    require(!cam.is_open());
    reject_start = false;
    cam.open();
    cam.open();
    require(cam.width() == 2 && cam.height() == 2 && cam.fps() == 25);
    auto controls = cam.controls();
    require(controls.size() == 1 && controls[0].name == "Brightness");
    cam.set_control(controls[0].id, 20);
    require(cam.get_control(controls[0].id) == 20);
    auto first = cam.read();
    require(first->sequence == 0 && first->bgr[6] == 7);
    damaged = true;
    int before = queued;
    expect_error([&] { cam.read(); });
    require(queued == before + 1);
    damaged = false;
    require(cam.read()->sequence == 1);
    cam.close();
    yuyv = true;
    cam.open();
    unlink(path);
    auto converted = cam.read();
    require(converted->sequence == 0 && converted->bgr[0] == 0 &&
            converted->bgr[3] == 255);
    cam.close();
    require(stopped == 2);
    require(pwrite(fd, "x", 1, 0) == 1);
    close(fd);
    require(first->bgr[0] == 16);
}
