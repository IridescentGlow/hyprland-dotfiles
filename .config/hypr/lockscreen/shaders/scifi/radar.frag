// Tactical radar. args: 1, contact count, then up to 7 contacts (angle rad, distance 0..1)
float ring(float r, float R, float w) { return clamp(w * 0.5 + 0.5 - abs(r - R), 0.0, 1.0); }
vec4 draw(vec2 p, vec2 size) {
    vec2  v = p - vec2(212.0, 96.0);
    float R = 66.0, r = length(v), a = atan(v.y, v.x);
    vec3  c = mix(vec3(0.25, 1.0, 0.72), color.rgb, 0.25), o = vec3(0.0);
    float in_ = clamp(R - r, 0.0, 1.0), shade = 0.38 * smoothstep(R + 8.0, R - 6.0, r);
    float sweep = mod(phase * 1.45, 6.2831853);
    float behind_ = mod(sweep - a, 6.2831853);

    for (int i = 1; i <= 4; i++) o += c * ring(r, R * float(i) / 4.0, 1.0) * (i == 4 ? 0.8 : 0.22);
    o += c * in_ * 0.2 * (clamp(1.0 - abs(v.x), 0.0, 1.0) + clamp(1.0 - abs(v.y), 0.0, 1.0));
    o += c * in_ * 0.07 * (step(0.93, fract(v.x / 11.0)) + step(0.93, fract(v.y / 11.0)));
    // the beam: hard front, long phosphor tail
    o += c * in_ * (0.50 * exp(-behind_ * 2.1) + 0.9 * exp(-behind_ * r * 1.1));
    // bezel ticks
    float tick = abs(fract(a / 6.2831853 * 72.0) - 0.5) * r * 6.2831853 / 72.0;
    float big  = step(abs(fract(a / 6.2831853 * 12.0 + 0.5) - 0.5), 0.09);
    o += c * clamp(1.2 - (r * 0.0436 - tick), 0.0, 1.0) * step(R + 3.0, r) * step(r, R + 5.0 + 3.0 * big) * (0.35 + 0.5 * big);

    int n = int(args[1] + 0.5);
    for (int i = 0; i < 7; i++) {
        if (i >= n) break;
        float ca = args[2 + i * 2], cr = args[3 + i * 2] * (R - 10.0);
        vec2  q = v - vec2(cos(ca), sin(ca)) * cr;
        float age = mod(sweep - ca, 6.2831853) / 6.2831853;   // since the beam crossed it
        float lit = exp(-age * 2.6), d = length(q);
        vec3  w = mix(c, vec3(1.0), 0.6 * lit);
        o += w * (clamp(2.6 - d, 0.0, 1.0) + 0.7 * exp(-d * 0.34)) * (0.22 + 0.95 * lit);
        o += c * ring(d, 3.0 + age * 42.0, 1.0) * max(0.0, 1.0 - age * 3.2) * 0.85 * in_;
        if (i == 0) {                                          // the newest is boxed
            vec2 b = abs(q);
            float e = max(b.x, b.y), k = 7.0 + 1.5 * sin(time * 5.0);
            o += vec3(1.0, 0.62, 0.28) * clamp(1.0 - abs(e - k), 0.0, 1.0) * step(k * 0.45, min(b.x, b.y));
        }
    }
    float m = max(o.r, max(o.g, o.b));
    return vec4(min(o, 1.0), clamp(max(m * 0.8, shade), 0.0, 1.0));
}
