#include <avforge/frame.hpp>
#include <thread>

int main() {
    using namespace avforge;
    try {
        CameraFrame invalid(2, 1, 0, 1, {1, 2, 3});
        return 1;
    } catch (const std::invalid_argument&) {}

    LatestFrame slot;
    std::thread producer([&] {
        for (int i = 1; i <= 1000; ++i)
            slot.submit(std::make_shared<CameraFrame>(1, 1, 0, i,
                std::vector<std::uint8_t>{1, 2, 3}));
    });
    std::uint64_t last = 0;
    bool ordered = true;
    for (int i = 0; i < 1000; ++i) {
        if (auto frame = slot.take()) {
            ordered &= frame->sequence > last;
            last = frame->sequence;
        }
    }
    producer.join();
    if (auto frame = slot.take()) last = frame->sequence;
    return !ordered || last != 1000 || slot.take() != nullptr;
}
