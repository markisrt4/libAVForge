#pragma once
#include <avforge/frame.hpp>
#include <string>

namespace avforge {
struct CameraMode {
    unsigned width = 640, height = 480, fps = 0;
};

class Camera {
public:
    virtual ~Camera() = default;
    virtual void open() = 0;
    virtual bool is_open() const = 0;
    virtual std::shared_ptr<CameraFrame> read() = 0;
    virtual void close() = 0;
};

struct Device {
    std::string path, name;
    std::vector<std::string> formats;
};

struct Control {
    unsigned id;
    std::string name;
    int minimum, maximum, step, default_value;
};

class V4L2Camera final : public Camera {
    struct Session;
    std::string path_;
    CameraMode request_;
    mutable std::mutex mutex_;
    std::unique_ptr<Session> session_;
    Session& active() const;

public:
    explicit V4L2Camera(std::string path = "/dev/video0", CameraMode request = {});
    ~V4L2Camera() override;
    static std::vector<Device> devices();
    void open() override;
    bool is_open() const override;
    std::shared_ptr<CameraFrame> read() override;
    void close() override;
    unsigned width() const;
    unsigned height() const;
    double fps() const;
    std::vector<Control> controls() const;
    int get_control(unsigned id) const;
    void set_control(unsigned id, int value);
};
} // namespace avforge
