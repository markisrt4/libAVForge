#pragma once

#include <algorithm>
#include <array>
#include <span>
#include <vector>

namespace avforge {
using Box = std::array<double, 4>;  // x1, y1, x2, y2

// Match labels by maximum positive intersection over union. Keep the first tie.
inline std::vector<int> match_boxes(std::span<const Box> tracks,
                                    std::span<const Box> detections) {
    std::vector<int> result(tracks.size(), -1);
    for (std::size_t i = 0; i < tracks.size(); ++i) {
        const auto [x1, y1, x2, y2] = tracks[i];
        const double area = (x2 - x1) * (y2 - y1);
        double best = 0;
        for (std::size_t j = 0; j < detections.size(); ++j) {
            const auto [a, b, c, d] = detections[j];
            double w = std::min(x2, c) - std::max(x1, a);
            double h = std::min(y2, d) - std::max(y1, b);
            if (w <= 0 || h <= 0) continue;
            double overlap = w * h;
            double score = overlap / (area + (c - a) * (d - b) - overlap);
            if (score > best) {
                best = score;
                result[i] = static_cast<int>(j);
            }
        }
    }
    return result;
}
} // namespace avforge
