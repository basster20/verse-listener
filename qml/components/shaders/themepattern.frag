#version 440
// Colour-theme art: a five-stop gradient with a procedural pattern over it.
//
// Used by ThemeArt.qml for the theme cards in Settings -> Appearance (fill = 1:
// gradient plus pattern, rounded corners) and for the faint texture behind the
// navigation bar (fill = 0: pattern marks only, tinted by the gradient, fading
// out towards the bottom edge).
//
// Every mark is a signed distance in item pixels, antialiased over one device
// pixel with fwidth(), so the pattern stays crisp at any display scale.
// Pattern density follows the gradient position, so each texture thins out
// towards one end of its gradient.
//
// Rebuild the .qsb after editing:  python scripts/build_shaders.py

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;

layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    vec4 stop0;
    vec4 stop1;
    vec4 stop2;
    vec4 stop3;
    vec4 stop4;
    vec2 itemSize;     // item size in pixels
    float cellSize;    // pattern cell, pitch or spacing in pixels
    float kind;        // pattern id, see ThemeArt.qml
    float strength;    // mark contrast (fill) or mark opacity (marks only)
    float angle;       // gradient direction in radians; 0 runs left to right
    float fill;        // 1: paint the gradient; 0: pattern marks only
    float radius;      // corner radius in pixels
    float fadeStart;   // fraction of the height where a fade to clear begins
    vec2 canvasSize;   // window size in pixels (window-space mode)
    float windowSpace; // 1: pattern in window coordinates, unbroken across items
    float yUp;         // 1 when the framebuffer origin is bottom-left (OpenGL)
};

// Size of the surface the gradient spans: the item, or the whole window.
vec2 area;
// Noise octaves; faint backdrop marks need only two.
int octaves;

const float TAU = 6.2831853;

float luma(vec3 c) { return dot(c, vec3(0.2126, 0.7152, 0.0722)); }

vec3 ramp(float t) {
    t = clamp(t, 0.0, 1.0) * 4.0;
    if (t < 1.0) return mix(stop0.rgb, stop1.rgb, t);
    if (t < 2.0) return mix(stop1.rgb, stop2.rgb, t - 1.0);
    if (t < 3.0) return mix(stop2.rgb, stop3.rgb, t - 2.0);
    return mix(stop3.rgb, stop4.rgb, t - 3.0);
}

// Position along the gradient for a point in pixels (0 at the first stop).
float gradientAt(vec2 p) {
    vec2 dir = vec2(cos(angle), sin(angle));
    float reach = abs(area.x * dir.x) + abs(area.y * dir.y);
    return clamp(dot(p - area * 0.5, dir) / max(reach, 1.0) + 0.5, 0.0, 1.0);
}

float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

float valueNoise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash12(i), hash12(i + vec2(1.0, 0.0)), u.x),
               mix(hash12(i + vec2(0.0, 1.0)), hash12(i + vec2(1.0, 1.0)), u.x), u.y);
}

float fbm(vec2 p) {
    float sum = 0.0;
    float amp = 0.5;
    for (int i = 0; i < 4; ++i) {
        if (i >= octaves)
            break;
        sum += amp * valueNoise(p);
        p = p * 2.03 + vec2(17.1, 9.4);
        amp *= 0.5;
    }
    return sum;
}

float segment(vec2 p, vec2 a, vec2 b) {
    vec2 pa = p - a;
    vec2 ba = b - a;
    float h = clamp(dot(pa, ba) / dot(ba, ba), 0.0, 1.0);
    return length(pa - ba * h);
}

// Equilateral triangle, apex up in y-down item coordinates.
float triangle(vec2 p, float r) {
    const float k = 1.7320508;
    p.y = -p.y;
    p.x = abs(p.x) - r;
    p.y = p.y + r / k;
    if (p.x + k * p.y > 0.0)
        p = vec2(p.x - k * p.y, -k * p.x - p.y) / 2.0;
    p.x -= clamp(p.x, -2.0 * r, 0.0);
    return -length(p) * sign(p.y);
}

float roundedBox(vec2 p, vec2 half_, float r) {
    vec2 q = abs(p) - half_ + r;
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
}

// Coverage of a shape whose signed distance is d pixels; aa is one device pixel.
float cover(float d, float aa) { return clamp(0.5 - d / aa, 0.0, 1.0); }

// ASCII ramp " .:-=+*#%@": signed distance to glyph g centred at q (pixels),
// in a cell w wide and h tall, stroke th.
float glyph(int g, vec2 q, float w, float h, float th) {
    float x = w * 0.30;
    float y = h * 0.30;
    float half_ = th * 0.5;
    if (g <= 0) return 1e3;
    if (g == 1) return length(q - vec2(0.0, y * 0.8)) - th * 0.85;
    if (g == 2) return min(length(q - vec2(0.0, -y * 0.35)), length(q - vec2(0.0, y * 0.8))) - th * 0.85;
    if (g == 3) return segment(q, vec2(-x, 0.0), vec2(x, 0.0)) - half_;
    if (g == 4) return min(segment(q, vec2(-x, -y * 0.38), vec2(x, -y * 0.38)),
                           segment(q, vec2(-x, y * 0.38), vec2(x, y * 0.38))) - half_;
    if (g == 5) return min(segment(q, vec2(-x, 0.0), vec2(x, 0.0)),
                           segment(q, vec2(0.0, -x), vec2(0.0, x))) - half_;
    if (g == 6) {
        vec2 a = vec2(0.866, 0.5) * x;
        return min(segment(q, vec2(0.0, -x), vec2(0.0, x)),
                   min(segment(q, -a, a), segment(q, vec2(-a.x, a.y), vec2(a.x, -a.y)))) - half_;
    }
    if (g == 7) {
        float s = x * 0.5;
        float lean = x * 0.18;
        return min(min(segment(q, vec2(-s + lean, -y), vec2(-s - lean, y)),
                       segment(q, vec2(s + lean, -y), vec2(s - lean, y))),
                   min(segment(q, vec2(-x, -y * 0.36), vec2(x, -y * 0.36)),
                       segment(q, vec2(-x, y * 0.36), vec2(x, y * 0.36)))) - half_;
    }
    if (g == 8) {
        float r = x * 0.34;
        return min(min(abs(length(q - vec2(-x * 0.55, -y * 0.62)) - r),
                       abs(length(q - vec2(x * 0.55, y * 0.62)) - r)),
                   segment(q, vec2(x, -y), vec2(-x, y))) - half_;
    }
    float r = min(x, y) * 1.05;
    return min(abs(length(q) - r), abs(length(q - vec2(r * 0.12, 0.0)) - r * 0.42)) - half_;
}

void main() {
    vec2 local = qt_TexCoord0 * itemSize;
    // One device pixel, in item pixels.
    float aa = max(fwidth(local.x), 1e-3);
    vec2 p = local;
    area = itemSize;
    if (windowSpace > 0.5) {
        // Window coordinates (device pixels scaled to item pixels), so the
        // pattern and its gradient run on unbroken from one panel to the next.
        p = gl_FragCoord.xy * aa;
        if (yUp > 0.5)
            p.y = canvasSize.y - p.y;
        area = canvasSize;
    }
    octaves = fill > 0.5 ? 4 : 2;
    float s = max(cellSize, 2.0);
    float t = gradientAt(p);
    int k = int(kind + 0.5);

    float coverage = 0.0;
    float band = -1.0;
    // Gradient position that picks light or dark ink. Cell patterns use the
    // cell centre, so the switch falls between marks instead of through one.
    float tInk = t;

    if (k == 1) {                                   // ascii (Snow Country)
        vec2 cell = vec2(s * 0.66, s);
        vec2 centre = (floor(p / cell) + 0.5) * cell;
        float v = gradientAt(centre);
        tInk = v;
        int g = int(floor(clamp(v, 0.0, 0.999) * 10.0));
        coverage = cover(glyph(g, p - centre, cell.x, cell.y, max(s * 0.085, 0.9)), aa);
    } else if (k == 2) {                            // diamonds (Autumn Ridge)
        vec2 centre = (floor(p / s) + 0.5) * s;
        tInk = gradientAt(centre);
        float v = mix(0.12, 0.92, tInk);
        vec2 q = abs(p - centre);
        coverage = cover((q.x + q.y - v * s * 0.5) * 0.7071, aa);
    } else if (k == 3) {                            // waves (Low Tide)
        float wavelength = s * 4.4;
        float f = p.y + s * 0.30 * sin(p.x * TAU / wavelength)
                      + s * 0.10 * sin(p.x * TAU / (wavelength * 0.43) + p.y * 0.05);
        float slope = s * 0.30 * TAU / wavelength;
        float d = abs(fract(f / s + 0.5) - 0.5) * s / sqrt(1.0 + slope * slope * 0.5);
        coverage = cover(d - mix(0.45, 1.6, t), aa);
    } else if (k == 4) {                            // contours (Fuji Morning)
        float field = t + (fbm(p / (s * 7.0)) - 0.5) * 0.42;
        float step_ = 0.055;
        vec2 grad = vec2(dFdx(field), dFdy(field)) / aa;
        float d = abs(fract(field / step_ + 0.5) - 0.5) * step_ / max(length(grad), 1e-4);
        coverage = cover(d - 0.5, aa);
        band = clamp((floor(field / step_) + 0.5) * step_, 0.0, 1.0);
    } else if (k == 5) {                            // triangles (Yuzu Grove)
        vec2 centre = (floor(p / s) + 0.5) * s;
        tInk = gradientAt(centre);
        float v = mix(0.12, 0.95, tInk);
        coverage = cover(triangle(p - centre - vec2(0.0, s * 0.06), v * s * 0.36), aa);
    } else if (k == 6) {                            // hatch (Indigo Hour)
        float u = (p.x + p.y) * 0.7071;
        float d = abs(fract(u / s + 0.5) - 0.5) * s;
        coverage = cover(d - mix(0.35, s * 0.24, t), aa);
    } else if (k == 7) {                            // flow (Cedar Smoke)
        float f = p.y + (fbm(p / (s * 10.0)) - 0.5) * s * 7.0;
        vec2 grad = vec2(dFdx(f), dFdy(f)) / aa;
        float d = abs(fract(f / s + 0.5) - 0.5) * s / max(length(grad), 1e-4);
        coverage = cover(d - mix(0.4, 1.3, t), aa);
    } else if (k == 8) {                            // dots (VSL Original)
        vec2 centre = (floor(p / s) + 0.5) * s;
        float v = gradientAt(centre);
        tInk = v;
        coverage = cover(length(p - centre) - mix(0.55, s * 0.26, v), aa);
    } else if (k == 9) {                            // grid (Modern Slate)
        vec2 m = abs(fract(p / s + 0.5) - 0.5) * s;
        vec2 major = abs(fract(p / (s * 4.0) + 0.5) - 0.5) * s * 4.0;
        float minor = cover(min(m.x, m.y) - 0.35, aa) * mix(0.35, 0.8, t);
        float strong = cover(min(major.x, major.y) - 0.6, aa);
        coverage = max(minor, strong);
    } else if (k == 10) {                           // crosses (Neutral Zinc)
        vec2 centre = (floor(p / s) + 0.5) * s;
        tInk = gradientAt(centre);
        float arm = s * mix(0.12, 0.26, tInk);
        vec2 q = p - centre;
        coverage = cover(min(segment(q, vec2(-arm, 0.0), vec2(arm, 0.0)),
                             segment(q, vec2(0.0, -arm), vec2(0.0, arm))) - 0.55, aa);
    } else if (k == 11) {                           // ripples (Deep Ocean)
        vec2 origin = vec2(area.x * 0.88, area.y * 1.4);
        float r = length(p - origin) + (fbm(p / (s * 8.0)) - 0.5) * s * 1.6;
        float d = abs(fract(r / s + 0.5) - 0.5) * s;
        coverage = cover(d - mix(0.4, 1.1, t), aa);
    } else if (k == 12) {                           // grain (Warm Sand)
        vec2 cellIndex = floor(p / s);
        float h1 = hash12(cellIndex);
        float h2 = hash12(cellIndex + 31.7);
        vec2 centre = (cellIndex + 0.2 + 0.6 * vec2(h1, h2)) * s;
        tInk = gradientAt(centre);
        float present = step(h2, mix(0.25, 0.85, tInk));
        coverage = present * cover(length(p - centre) - mix(0.45, 1.05, h1), aa);
    }

    float alpha;
    vec3 colour;
    if (fill > 0.5) {
        vec3 base = ramp(t);
        if (band >= 0.0)
            base = mix(base, ramp(band), 0.55);
        // Marks are ink on light ground and light on dark ground, taken from
        // the gradient's own lightest and darkest stops.
        float l0 = luma(stop0.rgb);
        float l4 = luma(stop4.rgb);
        vec3 lightest = l0 > l4 ? stop0.rgb : stop4.rgb;
        vec3 darkest = l0 > l4 ? stop4.rgb : stop0.rgb;
        // A narrow smooth switch: no hard seam where the ground crosses mid-grey.
        float darkInk = smoothstep(0.34, 0.50, luma(ramp(tInk)));
        vec3 ink = mix(mix(lightest, vec3(1.0), 0.15), darkest * 0.82, darkInk);
        colour = mix(base, mix(base, ink, strength), coverage);
        alpha = 1.0;
    } else {
        colour = ramp(t);
        alpha = coverage * strength;
    }

    // Rounded corners in item coordinates, in both modes.
    vec2 half_ = itemSize * 0.5;
    alpha *= cover(roundedBox(local - half_, half_, min(radius, min(half_.x, half_.y))), aa);

    if (fadeStart < 1.0)
        alpha *= 1.0 - smoothstep(fadeStart, 1.0, qt_TexCoord0.y);

    fragColor = vec4(colour * alpha, alpha) * qt_Opacity;
}
