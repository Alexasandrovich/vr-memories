// Depth-ordered compositing in the original SHARP camera. Keep the median
// visible surface and integrate the next separated surface behind it.
#include <algorithm>
#include <cmath>

struct Splat {
    float x, y, z, xx, xy, yy, opacity, red, green, blue;
};

struct Pixel {
    float depth, opacity, behind, red, green, blue;
};

extern "C" void raster(int width, int height, int count, const Splat *splats,
                       const int *order, Pixel *image) {
    for (int i = 0; i < count; ++i) {
        const Splat &s = splats[order[i]];
        if (s.opacity < 1.f / 255 || s.z <= .001f) continue;
        const float xx = s.xx + .3f, yy = s.yy + .3f;
        const float det = xx * yy - s.xy * s.xy;
        if (!(det > 0) || !std::isfinite(det)) continue;
        const float rx = 3 * std::sqrt(xx), ry = 3 * std::sqrt(yy);
        int right = int(std::min(float(width - 1), std::floor(s.x + rx)));
        int bottom = int(std::min(float(height - 1), std::floor(s.y + ry)));
        int left = int(std::max(0.f, std::ceil(s.x - rx)));
        int top = int(std::max(0.f, std::ceil(s.y - ry)));
        for (int y = top; y <= bottom; ++y) {
            for (int x = left; x <= right; ++x) {
                Pixel &p = image[y * width + x];
                if (p.opacity >= .5f && s.z < p.depth * 1.08f) continue;
                float dx = x - s.x, dy = y - s.y;
                float d = (yy * dx * dx - 2 * s.xy * dx * dy + xx * dy * dy) / det;
                if (d > 9) continue;
                float alpha = std::min(.999f, s.opacity * std::exp(-.5f * d));
                if (alpha < 1.f / 255) continue;
                if (p.opacity < .5f) {
                    p.opacity += (1 - p.opacity) * alpha;
                    p.depth = s.z;
                } else {
                    p.behind += alpha;
                    p.red += alpha * s.red;
                    p.green += alpha * s.green;
                    p.blue += alpha * s.blue;
                }
            }
        }
    }
}
