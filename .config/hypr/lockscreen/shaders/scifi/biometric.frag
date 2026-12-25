// Biometric lock: an iris under a scanner. Typing tightens it; checking spins
// it up; wrong = red, open = green. args: 1, forced state (previews), forced typing
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 v, float wrap) {
    vec2 i = floor(v), f = fract(v); f = f * f * (3.0 - 2.0 * f);
    float x0 = mod(i.x, wrap), x1 = mod(i.x + 1.0, wrap);
    return mix(mix(hash(vec2(x0, i.y)), hash(vec2(x1, i.y)), f.x), mix(hash(vec2(x0, i.y + 1.0)), hash(vec2(x1, i.y + 1.0)), f.x), f.y);
}
float ring(float r, float R, float w) { return clamp(w * 0.5 + 0.5 - abs(r - R), 0.0, 1.0); }
float seg(float a, float n, float fill) { float f = abs(fract(a / 6.2831853 * n) - 0.5); return smoothstep(fill * 0.5 + 0.02, fill * 0.5 - 0.02, f); }
// alien writing round a ring
float glyphs(float r, float a, float R, float n, float h) {
    float u = fract(a / 6.2831853) * n, id = floor(u), x = (fract(u) - 0.18) / 0.64, y = (r - R) / h + 0.5;
    if (x < 0.0 || x > 1.0 || y < 0.0 || y > 1.0) return 0.0;
    vec2 g = floor(vec2(x * 3.0, y * 4.0));
    float roll = floor(time * 1.6 + hash(vec2(id, R)) * 9.0);
    return step(0.46, hash(vec2(id * 3.1 + g.x, g.y * 7.7 + roll + R)));
}
vec4 draw(vec2 p, vec2 size) {
    vec2  v = p - vec2(size.x * 0.5, 96.0);
    float r = length(v), a = atan(v.y, v.x);
    int   st = args[1] > 0.5 ? int(args[1] + 0.5) : auth;
    float k = clamp(max(typed, args[2]) / 10.0, 0.0, 1.0), since = args[1] > 0.5 ? 0.3 : authTime;
    vec3  base = mix(vec3(0.20, 0.86, 1.0), color.rgb, 0.15);
    vec3  c = st == 2 ? vec3(1.0, 0.20, 0.22) : st == 3 ? vec3(0.28, 1.0, 0.55) : st == 1 ? vec3(1.0, 0.78, 0.30) : base;
    float spin = time * (st == 1 ? 3.0 : 0.4) + k * 2.6, flash = st >= 2 ? exp(-since * 2.2) : 0.0;
    vec3  o = vec3(0.0); float shade = 0.46 * smoothstep(74.0, 52.0, r);

    // iris
    float pupil = mix(15.0, 7.5, k) + 0.8 * sin(time * 1.7), R = 38.0;
    float u = clamp((r - pupil) / (R - pupil), 0.0, 1.0), fa = a / 6.2831853 + 0.5;
    float fib = noise(vec2(fa * 90.0, u * 3.0 + 1.0), 90.0) * 0.6 + noise(vec2(fa * 190.0, u * 7.0), 190.0) * 0.4;
    float cry = noise(vec2(fa * 26.0, u * 4.0 + 9.0), 26.0);
    float iris = step(pupil, r) * clamp(R - r, 0.0, 1.0);
    vec3  ic = mix(mix(c, vec3(1.0), 0.45), c * 0.55, smoothstep(0.0, 0.9, u));
    o += iris * ic * (0.18 + 1.05 * pow(fib, 1.7) + 0.35 * smoothstep(0.55, 0.8, cry)) * (0.5 + 0.8 * exp(-pow((u - 0.22) * 4.0, 2.0)));
    o += c * ring(r, pupil, 1.4) * 0.95 + c * ring(r, R + 1.0, 1.2) * 0.9;
    float dark = clamp(pupil - r, 0.0, 1.0);
    shade = max(shade, dark * 0.92);
    o += vec3(1.0) * exp(-dot(v - vec2(-5.5, -6.5), v - vec2(-5.5, -6.5)) / 5.0) * 0.85;

    // scanner rings and writing
    o += c * ring(r, 44.0, 1.0) * seg(a + spin, 5.0, 0.80) * 0.75;
    o += c * glyphs(r, a - spin * 0.35, 51.0, 44.0, 7.0) * 0.72;
    o += c * ring(r, 57.5, 1.0) * 0.45;
    o += c * ring(r, 62.0, 3.6) * seg(a - spin * 0.8, 3.0, 0.24 + 0.70 * k) * 0.95;
    o += c * ring(r, 68.5, 2.0) * seg(a + 0.03, 72.0, 0.30) * 0.45;
    // jaws closing in with every key
    float jaw = mix(108.0, 78.0, k);
    vec2  j = vec2(abs(v.x), abs(v.y));
    o += c * clamp(1.6 - abs(j.x - jaw), 0.0, 1.0) * step(j.y, 30.0) * 0.95;
    o += c * clamp(1.6 - abs(j.y - 30.0), 0.0, 1.0) * step(jaw - 9.0, j.x) * step(j.x, jaw) * 0.95;
    o += c * clamp(1.0 - j.y, 0.0, 1.0) * step(74.0, j.x) * step(j.x, jaw - 2.0) * 0.55;
    // the scan line
    float y = sin(time * (st == 1 ? 4.0 : 1.25)) * 40.0, dy = v.y - y;
    o += mix(c, vec3(1.0), 0.4) * exp(-dy * dy * 0.5) * smoothstep(58.0, 30.0, abs(v.x)) * 0.75;
    o += c * exp(-abs(dy) * 0.13) * step(0.0, dy * -cos(time * 1.25)) * clamp(R - r, 0.0, 1.0) * 0.30;
    o += c * flash * smoothstep(90.0, 0.0, r) * 0.8;
    float m = max(o.r, max(o.g, o.b));
    return vec4(min(o, 1.0), clamp(max(m * 0.8, shade), 0.0, 1.0));
}
