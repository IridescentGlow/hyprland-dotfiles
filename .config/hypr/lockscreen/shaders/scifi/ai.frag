// Ship's AI: an orb that breathes, and talks along with the music. args: 1, cpu
// Colours: the wallpaper's three main hues (color, color2, color3).
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
vec4 draw(vec2 p, vec2 size) {
    vec2  v = p - vec2(size.x * 0.5, 94.0);
    float r = length(v), a = atan(v.y, v.x), R = 47.0 + 1.6 * sin(time * 1.1);
    float bass = 0.0, all = 0.0;
    for (int i = 0; i < barCount; i++) { all += bars[i]; if (i < 5) bass += bars[i] / 5.0; }
    all /= float(max(barCount, 1));
    float talk = 0.62 + 0.16 * sin(time * 1.1) + all * 1.0;
    vec3  c1 = color.rgb, c2 = color2.rgb, c3 = color3.rgb, wh = mix(c1, vec3(1.0), 0.82);
    vec3  o = vec3(0.0);
    float in_ = clamp(R - r, 0.0, 1.0);
    // glass ball: dark heart, bright limb
    float z = sqrt(max(0.0, 1.0 - r * r / (R * R)));
    float shade = 0.55 * in_;
    o += in_ * mix(c2, c1, 0.5 + 0.5 * v.y / R) * pow(1.0 - z, 2.6) * 1.0;
    o += c1 * exp(-abs(r - R) * 0.9) * 0.65 + c1 * exp(-max(r - R, 0.0) * (0.13 - 0.05 * bass)) * (1.0 - in_) * (0.22 + 0.5 * bass);
    // ribbons of voice through the middle
    for (int i = 0; i < 7; i++) {
        float f = float(i), x = v.x / R, env = pow(max(0.0, 1.0 - x * x), 1.6);
        float idx = clamp(abs(x) * float(max(barCount - 1, 1)), 0.0, float(max(barCount - 1, 0)));
        float b = barCount > 0 ? mix(bars[int(idx)], bars[min(int(idx) + 1, barCount - 1)], fract(idx)) : 0.0;
        float y = env * R * (talk * 0.55 + b * 0.5) * sin(x * (3.0 + f * 0.55) + time * (1.3 + 0.23 * f) + f * 0.9) * (1.0 - f * 0.09);
        float d = abs(v.y - y);
        vec3  c = mix(mix(c3, c1, f / 3.0), c2, smoothstep(2.0, 6.0, f));
        o += in_ * c * (0.62 * exp(-d * d * 0.55) + 0.17 * exp(-d * 0.16)) * (0.35 + 0.65 * env);
    }
    o += in_ * wh * exp(-r * r / (60.0 + 260.0 * bass)) * (0.35 + bass);
    o += in_ * vec3(1.0) * exp(-dot(v - vec2(-17.0, -24.0), v - vec2(-17.0, -24.0)) / 60.0) * 0.35;  // highlight
    // halo: the spectrum, mirrored round the orb
    float t = abs(atan(v.x, -v.y)) / 3.14159265;
    float n = 60.0, id = floor((a / 6.2831853 + 0.5) * n * 2.0), ha = abs(fract((a / 6.2831853 + 0.5) * n * 2.0) - 0.5) * r * 6.2831853 / (n * 2.0);
    float lv = barCount > 0 ? bars[int(clamp(t * float(barCount), 0.0, float(barCount - 1)))] : 0.0;
    float len = 2.0 + 17.0 * lv + 1.5 * sin(time * 2.0 + id * 0.7);
    o += mix(c1, c2, t) * clamp(1.0 - (ha - 0.7), 0.0, 1.0) * smoothstep(0.0, 1.0, r - R - 5.0) * smoothstep(1.0, 0.0, r - R - 5.0 - len) * 0.9;
    float m = max(o.r, max(o.g, o.b));
    return vec4(min(o, 1.0), clamp(max(m * 0.75, shade), 0.0, 1.0));
}
