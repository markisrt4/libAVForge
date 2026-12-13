#include <avforge/camera.hpp>
#include <algorithm>
#include <chrono>
#include <cstring>
#include <filesystem>
#include <system_error>
#include <fcntl.h>
#include <linux/videodev2.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

namespace avforge {
namespace {
[[noreturn]] void fail(const char* operation) {
    throw std::system_error(errno, std::generic_category(), operation);
}

bool attempt(int fd, unsigned long op, void* arg) {
    int result;
    do { result = ioctl(fd, op, arg); } while (result < 0 && errno == EINTR);
    return result >= 0;
}

void check(int fd, unsigned long op, void* arg, const char* label) {
    if (!attempt(fd, op, arg)) fail(label);
}

constexpr auto capture = V4L2_BUF_TYPE_VIDEO_CAPTURE;

struct Handle {
    int fd;
    explicit Handle(const std::string& path)
        : fd(::open(path.c_str(), O_RDWR | O_NONBLOCK | O_CLOEXEC)) {
        if (fd < 0) fail(path.c_str());
    }
    Handle(const Handle&) = delete;
    ~Handle() { ::close(fd); }

    std::string identify() const {
        v4l2_capability info{};
        check(fd, VIDIOC_QUERYCAP, &info, "query camera");
        auto caps = (info.capabilities & V4L2_CAP_DEVICE_CAPS)
            ? info.device_caps : info.capabilities;
        if (!(caps & V4L2_CAP_VIDEO_CAPTURE) || !(caps & V4L2_CAP_STREAMING))
            return {};
        return reinterpret_cast<char*>(info.card);
    }
};

v4l2_buffer buffer(unsigned index = 0) {
    v4l2_buffer b{};
    b.type = capture;
    b.memory = V4L2_MEMORY_MMAP;
    b.index = index;
    return b;
}

// Limited-range BT.601 YUYV, two pixels per chroma pair.
void convert(const unsigned char* src, unsigned char* dst, unsigned width) {
    for (unsigned x = 0; x < width; x += 2, src += 4) {
        int u = src[1] - 128, v = src[3] - 128;
        for (int i : {0, 2}) {
            int y = 298 * (src[i] - 16) + 128;
            *dst++ = std::clamp((y + 516*u) >> 8, 0, 255);
            *dst++ = std::clamp((y - 100*u - 208*v) >> 8, 0, 255);
            *dst++ = std::clamp((y + 409*v) >> 8, 0, 255);
        }
    }
}
} // namespace

struct V4L2Camera::Session : Handle {
    using Handle::Handle;
    struct Mapping { void* data; size_t size; };
    std::vector<Mapping> maps;
    v4l2_pix_format fmt{};
    double rate = 0;
    uint64_t sequence = 0;
    bool streaming = false;

    ~Session() {
        auto type = capture;
        if (streaming) attempt(fd, VIDIOC_STREAMOFF, &type);
        for (auto m : maps) munmap(m.data, m.size);
    }

    void start(CameraMode request) {
        if (identify().empty()) throw std::runtime_error("Requires streaming video capture");
        v4l2_format format{};
        format.type = capture;
        for (auto code : {V4L2_PIX_FMT_BGR24, V4L2_PIX_FMT_YUYV}) {
            format.fmt.pix = {};
            format.fmt.pix.width = request.width;
            format.fmt.pix.height = request.height;
            format.fmt.pix.pixelformat = code;
            if (!attempt(fd, VIDIOC_S_FMT, &format)) {
                if (errno == EINVAL) continue;
                fail("set capture format");
            }
            fmt = format.fmt.pix;
            if (fmt.pixelformat == V4L2_PIX_FMT_BGR24 ||
                fmt.pixelformat == V4L2_PIX_FMT_YUYV) break;
        }
        bool yuyv = fmt.pixelformat == V4L2_PIX_FMT_YUYV;
        if ((!yuyv && fmt.pixelformat != V4L2_PIX_FMT_BGR24) ||
            !fmt.width || !fmt.height || (yuyv && fmt.width % 2) ||
            fmt.bytesperline < uint64_t(fmt.width) * (yuyv ? 2 : 3) ||
            uint64_t(fmt.bytesperline) * fmt.height > fmt.sizeimage ||
            uint64_t(fmt.width) * fmt.height > SIZE_MAX / 3)
            throw std::runtime_error("Expected valid BGR24 or YUYV capture layout");

        v4l2_streamparm params{};
        params.type = capture;
        auto& interval = params.parm.capture.timeperframe;
        if (request.fps) {
            interval = {1, request.fps};
            check(fd, VIDIOC_S_PARM, &params, "set frame rate");
        } else if (!attempt(fd, VIDIOC_G_PARM, &params)) {
            interval = {};
        }
        if (interval.numerator) rate = double(interval.denominator) / interval.numerator;

        v4l2_requestbuffers req{};
        req.type = capture;
        req.memory = V4L2_MEMORY_MMAP;
        req.count = 4;
        check(fd, VIDIOC_REQBUFS, &req, "request buffers");
        if (!req.count) throw std::runtime_error("No capture buffers");
        maps.reserve(req.count);
        for (unsigned i = 0; i < req.count; ++i) {
            auto b = buffer(i);
            check(fd, VIDIOC_QUERYBUF, &b, "query buffer");
            void* data = mmap(nullptr, b.length, PROT_READ | PROT_WRITE, MAP_SHARED,
                              fd, b.m.offset);
            if (data == MAP_FAILED) fail("map buffer");
            maps.push_back({data, b.length});
            check(fd, VIDIOC_QBUF, &b, "queue buffer");
        }
        auto type = capture;
        check(fd, VIDIOC_STREAMON, &type, "start capture");
        streaming = true;
    }

    std::shared_ptr<CameraFrame> next() {
        std::vector<uint8_t> pixels(size_t(fmt.width) * fmt.height * 3);
        pollfd event{fd, POLLIN, 0};
        int ready = poll(&event, 1, 2000);
        if (ready < 0) fail("poll camera");
        if (!ready) throw std::runtime_error("Camera timed out");
        auto b = buffer();
        check(fd, VIDIOC_DQBUF, &b, "dequeue buffer");
        double time = std::chrono::duration<double>(
            std::chrono::steady_clock::now().time_since_epoch()).count();
        auto m = maps.at(b.index);
        bool valid = !(b.flags & V4L2_BUF_FLAG_ERROR) && b.bytesused <= m.size &&
                     b.bytesused >= size_t(fmt.bytesperline) * fmt.height;
        if (valid) {
            for (size_t y = 0; y < fmt.height; ++y) {
                auto src = static_cast<const uint8_t*>(m.data) + y * fmt.bytesperline;
                auto dst = pixels.data() + y * fmt.width * 3;
                if (fmt.pixelformat == V4L2_PIX_FMT_BGR24)
                    std::memcpy(dst, src, size_t(fmt.width) * 3);
                else convert(src, dst, fmt.width);
            }
        }
        check(fd, VIDIOC_QBUF, &b, "return buffer");
        if (!valid) throw std::runtime_error("Invalid camera frame");
        return std::make_shared<CameraFrame>(fmt.width, fmt.height, time, sequence++,
                                             std::move(pixels));
    }
};

V4L2Camera::V4L2Camera(std::string path, CameraMode request)
    : path_(std::move(path)), request_(request) {
    if (!request.width || !request.height) throw std::invalid_argument("Empty camera mode");
}
V4L2Camera::~V4L2Camera() = default;

V4L2Camera::Session& V4L2Camera::active() const {
    if (!session_) throw std::runtime_error("Camera is closed");
    return *session_;
}

void V4L2Camera::open() {
    std::lock_guard lock(mutex_);
    if (session_) return;
    auto session = std::make_unique<Session>(path_);
    session->start(request_);
    session_ = std::move(session);
}

void V4L2Camera::close() {
    std::lock_guard lock(mutex_);
    session_.reset();
}

bool V4L2Camera::is_open() const {
    std::lock_guard lock(mutex_);
    return bool(session_);
}

std::shared_ptr<CameraFrame> V4L2Camera::read() {
    std::lock_guard lock(mutex_);
    return active().next();
}

unsigned V4L2Camera::width() const {
    std::lock_guard lock(mutex_);
    return active().fmt.width;
}
unsigned V4L2Camera::height() const {
    std::lock_guard lock(mutex_);
    return active().fmt.height;
}
double V4L2Camera::fps() const {
    std::lock_guard lock(mutex_);
    return active().rate;
}

std::vector<Device> V4L2Camera::devices() {
    std::vector<Device> result;
    for (const auto& entry : std::filesystem::directory_iterator("/dev")) {
        auto name = entry.path().filename().string();
        if (!name.starts_with("video") || name.size() == 5 ||
            name.find_first_not_of("0123456789", 5) != std::string::npos) continue;
        try {
            Handle handle(entry.path());
            Device device{entry.path(), handle.identify(), {}};
            if (device.name.empty()) continue;
            v4l2_fmtdesc format{};
            format.type = capture;
            for (; attempt(handle.fd, VIDIOC_ENUM_FMT, &format); ++format.index) {
                std::string code;
                for (int shift = 0; shift < 32; shift += 8)
                    code += char((format.pixelformat >> shift) & 127);
                device.formats.push_back(code);
            }
            result.push_back(std::move(device));
        } catch (const std::system_error&) {
            // Inaccessible or disconnected during discovery.
        }
    }
    std::sort(result.begin(), result.end(), [](const auto& a, const auto& b) {
        return a.path < b.path;
    });
    return result;
}

std::vector<Control> V4L2Camera::controls() const {
    std::lock_guard lock(mutex_);
    int fd = active().fd;
    std::vector<Control> result;
    v4l2_queryctrl q{};
    q.id = V4L2_CTRL_FLAG_NEXT_CTRL;
    while (attempt(fd, VIDIOC_QUERYCTRL, &q)) {
        if (!(q.flags & V4L2_CTRL_FLAG_DISABLED) &&
            (q.type == V4L2_CTRL_TYPE_INTEGER || q.type == V4L2_CTRL_TYPE_BOOLEAN ||
             q.type == V4L2_CTRL_TYPE_MENU || q.type == V4L2_CTRL_TYPE_INTEGER_MENU))
            result.push_back({q.id, reinterpret_cast<char*>(q.name), q.minimum,
                              q.maximum, q.step, q.default_value});
        q.id |= V4L2_CTRL_FLAG_NEXT_CTRL;
    }
    if (errno != EINVAL && errno != ENOTTY) fail("enumerate controls");
    return result;
}

int V4L2Camera::get_control(unsigned id) const {
    std::lock_guard lock(mutex_);
    v4l2_control ctrl{id, 0};
    check(active().fd, VIDIOC_G_CTRL, &ctrl, "get camera control");
    return ctrl.value;
}

void V4L2Camera::set_control(unsigned id, int value) {
    std::lock_guard lock(mutex_);
    v4l2_control ctrl{id, value};
    check(active().fd, VIDIOC_S_CTRL, &ctrl, "set camera control");
}
} // namespace avforge
