// Holographic city: one tower per process. args: 1, 15 heights 0..1 (memory). Low towers
// take the wallpaper's main hue, tall ones its second, traffic its third.
const int N = 15;
vec2 slot(int i) {   // a spiral of blocks, biggest in the middle
    const vec2 S[15] = vec2[15](vec2(0,0), vec2(1,0), vec2(-1,0), vec2(0,1), vec2(0,-1), vec2(1,1), vec2(-1,-1), vec2(-1,1), vec2(1,-1),
                                vec2(2,0), vec2(-2,0), vec2(2,1), vec2(-2,-1), vec2(-2,1), vec2(2,-1));
    return S[i];
}
float edge(float d, float px) { return clamp(1.2 - d / px, 0.0, 1.0); }
vec4 draw(vec2 p, vec2 size) {
    vec2  s = (p - vec2(size.x * 0.5, 94.0)) / 92.0;
    float cam = time * 0.16, el = 0.50;
    vec3  f = -vec3(cos(cam) * cos(el), sin(el), sin(cam) * cos(el));
    vec3  ro = -f * 8.6 + vec3(0.0, 0.62, 0.0), rt = normalize(cross(f, vec3(0, 1, 0))), up = cross(rt, f);
    vec3  rd = normalize(f * 2.55 + rt * s.x - up * s.y);
    vec3  c1 = color.rgb, c2 = color2.rgb, c3 = color3.rgb, o = vec3(0.0);
    float shade = 0.0;

    // ground: grid, and traffic down the streets
    float t = -ro.y / rd.y;
    if (t > 0.0) {
        vec3  g = ro + rd * t; vec2 q = g.xz;
        float fade = smoothstep(3.2, 1.5, length(q * vec2(0.92, 1.25))), px = t * 0.0052;
        vec2  cell = abs(fract(q * 2.0 + 0.5) - 0.5) * 0.5;
        o += c1 * fade * 0.18 * max(edge(cell.x, px), edge(cell.y, px * 1.8));
        vec2  st = abs(fract(q) - 0.5);                              // streets run between the blocks
        vec2  id = floor(q);
        float d1 = fract(q.x * 0.22 + time * (mod(id.y, 2.0) < 1.0 ? 0.20 : -0.16) + id.y * 0.37);
        float d2 = fract(q.y * 0.22 + time * (mod(id.x, 2.0) < 1.0 ? 0.17 : -0.21) + id.x * 0.61);
        o += fade * mix(c3, vec3(1.0), pow(d1, 12.0)) * pow(d1, 7.0) * edge(st.y, px * 2.0) * 1.2;
        o += fade * mix(c1, vec3(1.0), pow(d2, 12.0)) * pow(d2, 7.0) * edge(st.x, px * 1.3) * 1.2;
        shade = 0.42 * fade;
    }
    // towers, see-through: near and far faces both drawn
    float grow = 1.0 - pow(1.0 - clamp(time / 2.2, 0.0, 1.0), 3.0);
    for (int i = 0; i < N; i++) {
        float lv = args[1 + i]; if (lv <= 0.0) continue;
        float h = (0.12 + 2.35 * lv) * grow, w = 0.30;
        vec2  b = slot(i);
        vec3  lo = vec3(b.x - w, 0.0, b.y - w), hi = vec3(b.x + w, h, b.y + w);
        vec3  t0 = (lo - ro) / rd, t1 = (hi - ro) / rd, a = min(t0, t1), z = max(t0, t1);
        float tn = max(a.x, max(a.y, a.z)), tf = min(z.x, min(z.y, z.z));
        if (tn > tf) continue;
        vec3  base = mix(c1, c2, smoothstep(0.15, 0.85, lv));
        for (int k = 0; k < 2; k++) {
            float tt = k == 0 ? tn : tf;
            vec3  q = ro + rd * tt, m = min(q - lo, hi - q);
            float px = tt * 0.0056;
            // two of the three distances are inside the face; the edge is the nearer
            float lo1 = min(m.x, min(m.y, m.z)), hi1 = max(m.x, max(m.y, m.z)), mid = m.x + m.y + m.z - lo1 - hi1;
            float up_ = q.y / max(h, 0.01), front = k == 0 ? 1.0 : 0.32;
            o += base * edge(mid, px) * (0.55 + 0.6 * up_) * front;
            if (k == 0) {
                bool  roof = h - q.y < 0.004;
                float wx = fract((q.x + q.z) * 9.0), wy = fract(q.y * 11.0);
                float win = fract(sin(dot(floor(vec2((q.x + q.z) * 9.0, q.y * 11.0)), vec2(12.9, 78.2)) + float(i)) * 43758.5);
                o += base * (roof ? 0.34 : 0.06 + 0.12 * up_);
                if (!roof) o += mix(base, vec3(1.0), 0.45) * step(0.62, win) * step(0.25, wx) * step(wx, 0.75) * step(0.3, wy) * step(wy, 0.7) * 0.55;
                shade = max(shade, 0.50);
            }
        }
    }
    // hologram scan
    o *= 0.93 + 0.07 * sin(p.y * 2.1 - time * 5.0);
    float mx = max(o.r, max(o.g, o.b));
    return vec4(min(o, 1.0), clamp(max(mx * 0.75, shade), 0.0, 1.0));
}
