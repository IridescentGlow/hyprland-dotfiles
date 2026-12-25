// Reactor core. args: spin, cpu 0..1, heat 0..1 (45..95 C), memory 0..1
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 v) {
    vec2 i = floor(v), f = fract(v); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + 1.0), f.x), f.y);
}
float fbm(vec2 v) { float s = 0.0, a = 0.5; for (int i = 0; i < 4; i++) { s += a * noise(v); v = v * 2.03 + 7.1; a *= 0.5; } return s; }
float ring(float r, float R, float w) { return clamp(w * 0.5 + 0.5 - abs(r - R), 0.0, 1.0); }
// n segments round the circle, `fill` of each lit
float seg(float a, float n, float fill) { float f = abs(fract(a / 6.2831853 * n) - 0.5); return smoothstep(fill * 0.5 + 0.02, fill * 0.5 - 0.02, f); }

vec4 draw(vec2 p, vec2 size) {
    vec2  v = (p - vec2(size.x * 0.5, 98.0)) * 1.07;
    float r = length(v), a = atan(v.y, v.x), cpu = args[1], heat = args[2];
    vec3  cold = vec3(0.16, 0.58, 1.0), hot = vec3(1.0, 0.45, 0.14);
    vec3  c = mix(cold, mix(vec3(0.75, 0.9, 1.0), hot, smoothstep(0.45, 0.9, heat)), smoothstep(0.15, 0.6, heat));
    vec3  o = vec3(0.0);
    float shade = 0.42 * smoothstep(74.0, 40.0, r);

    // plasma torus, dragged round by the field
    float sw   = a + phase * 0.9 + 9.0 / (r * 0.12 + 1.0);
    vec2  q    = vec2(cos(sw), sin(sw)) * (1.7 + r * 0.045);
    float n    = fbm(q * 2.1 + vec2(0.0, phase * 0.5)) + 0.5 * fbm(q * 5.0 - phase * 0.35);
    float body = exp(-pow((r - 30.0 - 5.0 * (n - 0.7)) / (7.0 + 5.0 * cpu), 2.0));
    float fil  = pow(1.0 - abs(2.0 * fract(n * 2.3 + phase * 0.1) - 1.0), 7.0);
    o += c * body * (0.45 + 0.75 * n) + mix(c, vec3(1.0), 0.65) * body * fil * (0.7 + cpu);
    // core
    float beat = 1.0 + 0.07 * sin(phase * 3.0);
    o += mix(c, vec3(1.0), 0.8) * exp(-pow(r / (7.5 * beat + 5.0 * cpu), 2.0)) * 1.25;
    o += c * exp(-r / (13.0 + 10.0 * cpu)) * 0.65;
    // arcs jumping from the core to the wall
    for (int i = 0; i < 3; i++) {
        float t = floor(time * (2.5 + float(i)) + float(i) * 3.7), k = hash(vec2(t, float(i)));
        float at = k * 6.2831853 + (noise(vec2(r * 0.16, t * 3.1 + time * 5.0)) - 0.5) * 0.9;
        float d = abs(sin(a - at)) * r;
        if (cos(a - at) > 0.0 && k < 0.45 + 0.55 * cpu) o += mix(c, vec3(1.0), 0.6) * exp(-d * 1.1) * smoothstep(8.0, 14.0, r) * smoothstep(47.0, 41.0, r) * 0.9;
    }
    // containment: two counter-turning rings, coils, the load gauge
    vec3 line = mix(c, color.rgb, 0.45);
    o += line * ring(r, 47.0, 1.0) * 0.75;
    o += line * ring(r, 51.5, 4.0) * seg(a + phase * 0.35, 12.0, 0.62) * 0.50;
    o += line * ring(r, 57.0, 1.2) * seg(a - phase * 0.22, 3.0, 0.72) * 0.95;
    float coil = seg(a + 0.13, 24.0, 0.32);
    o += line * ring(r, 20.0, 1.0) * 0.35 * coil;
    float g  = mod(a + 1.5707963, 6.2831853) / 6.2831853;
    float tk = seg(a, 60.0, 0.45) * ring(r, 65.0, 5.0);
    o += mix(line * 0.28, mix(c, vec3(1.0), 0.35) * 1.15, step(g, cpu)) * tk;
    // side readouts: brackets and memory ladder
    vec2 s = vec2(abs(v.x), v.y);
    float br = clamp(1.0 - abs(s.x - 84.0), 0.0, 1.0) * step(abs(s.y), 34.0) + clamp(1.0 - abs(abs(s.y) - 34.0), 0.0, 1.0) * step(abs(s.x - 81.0), 3.0);
    o += line * br * 0.6;
    float row = floor((34.0 - v.y) / 5.0), ry = fract((34.0 - v.y) / 5.0);
    if (s.x > 92.0 && s.x < 108.0 && row >= 0.0 && row < 13.6) {
        float lv = v.x < 0.0 ? args[3] : cpu;
        o += (row / 13.0 <= lv ? mix(c, vec3(1.0), 0.25) * 0.85 : line * 0.16) * smoothstep(0.62, 0.5, ry);
    }
    float m = max(o.r, max(o.g, o.b));
    return vec4(min(o, 1.0), clamp(max(m * 0.75, shade), 0.0, 1.0));
}
