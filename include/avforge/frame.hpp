#pragma once
#include <cmath>
#include <cstdint>
#include <limits>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <utility>
#include <vector>

namespace avforge {
struct CameraFrame {
    const std::size_t width, height;
    const double timestamp_s;
    const std::uint64_t sequence;
    const std::vector<std::uint8_t> bgr;

    CameraFrame(std::size_t w, std::size_t h, double timestamp,
                std::uint64_t seq, std::vector<std::uint8_t> pixels)
        : width(w), height(h), timestamp_s(timestamp), sequence(seq),
          bgr(std::move(pixels)) {
        if (!w || !h || w > std::numeric_limits<std::size_t>::max() / 3 / h ||
            bgr.size() != w * h * 3 || !std::isfinite(timestamp))
            throw std::invalid_argument("Expected packed BGR8 pixels and a finite timestamp");
    }
};

class LatestFrame {
    using Frame = std::shared_ptr<CameraFrame>;
    std::mutex mutex_;
    Frame pending_;

public:
    // Returns true if an unconsumed frame was replaced.
    bool submit(Frame frame) {
        if (!frame) throw std::invalid_argument("Missing frame");
        std::lock_guard lock(mutex_);
        pending_.swap(frame);
        return bool(frame);
    }

    Frame take() {
        std::lock_guard lock(mutex_);
        return std::exchange(pending_, nullptr);
    }
};
} // namespace avforge
