// Warp drive console. args: warp speed, battery 0..1, cpu 0..1, memory 0..1, network 0..1
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float box(vec2 q, vec2 b, float r) { q = abs(q) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
void put(inout vec4 o, vec3 c, float a) { o = vec4(c * a, a) + o * (1.0 - a); }
float bar(vec2 p, vec2 a, vec2 b, float r) { return clamp(0.5 - box(p - (a + b) * 0.5, (b - a) * 0.5, r), 0.0, 1.0); }
vec4 draw(vec2 p, vec2 size) {
    vec4 o = vec4(0.0);
    const vec3 AM = vec3(1.0, 0.62, 0.22), LI = vec3(0.74, 0.62, 1.0), RO = vec3(0.93, 0.44, 0.44), BL = vec3(0.48, 0.70, 1.0);
    // the viewer: stars streaming at warp
    vec2  a = vec2(74.0, 44.0), b = vec2(286.0, 150.0);
    float view = bar(p, a, b, 9.0);
    if (view > 0.0) {
        vec3  s = vec3(0.0); vec2 v = (p - vec2(186.0, 95.0)) / 60.0; float r = length(v) + 1e-3, an = atan(v.y, v.x) / 6.2831853 + 0.5;
        for (int l = 0; l < 4; l++) {
            float N = 38.0 + 26.0 * float(l), id = floor(an * N), h = hash(vec2(id, float(l)));
            float z = fract(phase * (0.10 + 0.13 * h) + h * 13.0);             // 0 far, 1 past us
            float head = 0.05 + 2.4 * z * z, tail = head * (1.0 - 0.10 - 0.16 * min(args[0], 3.0));
            float w = abs(fract(an * N) - 0.5) / N * 6.2831853 * r * 60.0;
            vec3  tint = mix(vec3(0.65, 0.82, 1.0), vec3(1.0, 0.86, 0.72), hash(vec2(id, 9.0)));
            s += tint * step(0.35, h) * exp(-w * w * (2.2 - z)) * smoothstep(tail, head, r) * step(r, head) * (0.25 + z) * 1.5;
        }
        s += BL * exp(-r * 5.0) * 0.35;
        // chart overlay
        float ring = 0.0; for (int i = 1; i < 4; i++) ring += clamp(1.0 - abs(length(v * 60.0 * vec2(1.0, 1.75)) - 26.0 * float(i)), 0.0, 1.0);
        s += AM * ring * 0.20;
        vec2 t = vec2(38.0 * cos(time * 0.13), 17.0 * sin(time * 0.17)), q = abs(p - vec2(186.0, 95.0) - t);
        float e = max(q.x, q.y); s += AM * clamp(1.2 - abs(e - 8.0), 0.0, 1.0) * step(4.0, min(q.x, q.y));
        s += AM * clamp(1.0 - q.y, 0.0, 1.0) * step(11.0, q.x) * 0.16 + AM * clamp(1.0 - q.x, 0.0, 1.0) * step(11.0, q.y) * 0.16;
        put(o, vec3(0.01, 0.015, 0.04), 0.55 * view);
        o.rgb += min(s, 1.0) * view; o.a = max(o.a, max(s.r, max(s.g, s.b)) * view * 0.8);
    }
    // the frame: a rail with an elbow, blocks blinking now and then
    float rail = bar(p, vec2(14.0, 36.0), vec2(120.0, 158.0), 20.0), cut = bar(p, vec2(66.0, 41.0), vec2(200.0, 200.0), 13.0);
    float elbow = rail * (1.0 - cut) * step(p.x, 119.0);
    float gap = 1.0; const float Y[4] = float[4](62.0, 84.0, 106.0, 134.0);
    int blk = 0; for (int i = 0; i < 4; i++) { if (p.x < 66.0) gap *= clamp(abs(p.y - Y[i]) - 1.0, 0.0, 1.0); if (p.y > Y[i]) blk = i + 1; }
    vec3 bc = p.x > 66.0 || blk == 0 ? AM : blk == 1 ? LI : blk == 2 ? RO : blk == 3 ? BL : AM;
    float blink = 0.82 + 0.18 * step(0.5, hash(vec2(float(blk), floor(time * 0.7))));
    put(o, bc * blink, elbow * gap * 0.92);
    for (int i = 0; i < 5; i++) {
        float x0 = 123.0 + float(i) * 33.0; vec3 k = i == 1 ? LI : i == 3 ? RO : AM;
        put(o, k, bar(p, vec2(x0, 36.0), vec2(x0 + (i == 4 ? 31.0 : 30.0), 39.5), i == 4 ? 1.7 : 0.0) * 0.9);
    }
    // four systems along the bottom of the viewer
    for (int i = 0; i < 4; i++) {
        float x0 = 82.0 + float(i) * 50.5, lv = args[1 + i]; vec3 k = i == 0 ? AM : i == 1 ? RO : i == 2 ? LI : BL;
        float n = floor((p.x - x0) / 4.4);
        if (n >= 0.0 && n < 10.0) put(o, k, bar(p, vec2(x0 + n * 4.4, 138.0), vec2(x0 + n * 4.4 + 3.0, 144.0), 0.6) * ((n + 0.5) / 10.0 < lv ? 0.95 : 0.20));
    }
    return clamp(o, 0.0, 1.0);
}
