// Data core: the last 64 days on GitHub as a 4x4x4 block of cubes, newest on
// top. Symmetrical chaos: on an uneven beat, layers wrench round like a puzzle
// cube, always in mirrored pairs, and now and then a shock throws the cubes
// out, each one exactly opposite its counterpart, before it all locks again. args: 1, 11 packs of six
// base-5 levels (0..4). Colours: the wallpaper's main hues.
int level(int i) { int v = int(args[1 + i / 6] + 0.5); for (int k = 0; k < i % 6; k++) v /= 5; return v % 5; }
float h1(float x) { return fract(sin(x * 91.345 + 4.1) * 47453.5453); }
float snap(float x) {   // 0 to 1, hard, with a little overshoot
    x = clamp(x, 0.0, 1.0) - 1.0;
    return 1.0 + x * x * (2.9 * x + 1.9);
}
vec3 turn(vec3 v, int axis, float c, float s) {
    return axis == 0 ? vec3(v.x, v.y * c - v.z * s, v.y * s + v.z * c)
         : axis == 1 ? vec3(v.x * c + v.z * s, v.y, v.z * c - v.x * s) : vec3(v.x * c - v.y * s, v.x * s + v.y * c, v.z);
}
vec4 draw(vec2 p, vec2 size) {
    vec2  s = (p - vec2(size.x * 0.5, 97.0)) / 70.0;
    float cam = time * 0.30, el = 0.52 + 0.10 * sin(time * 0.21);
    vec3  f = -vec3(cos(cam) * cos(el), sin(el), sin(cam) * cos(el)), rt = normalize(cross(f, vec3(0, 1, 0))), up = cross(rt, f);
    vec3  ro = -f * 9.0, rd = normalize(f * 3.7 + rt * s.x - up * s.y);
    vec3  c0 = mix(color.rgb, vec3(0.6), 0.35), c1 = color.rgb, c2 = color2.rgb, o = vec3(0.0);
    float bt = time * 0.46 + 0.36 * sin(time * 1.07) + 0.10 * sin(time * 2.9), beat = floor(bt), x = fract(bt);   // rushes and drags, never backwards
    int   axis = int(h1(beat) * 3.0), kind = int(h1(beat + 40.0) * 4.0);
    float dir = h1(beat + 80.0) < 0.5 ? -1.0 : 1.0, on = step(1.0, beat);
    // a quarter turn, a held breath, then back again or right on round
    float a1 = snap(x / 0.26), a2 = snap((x - 0.52) / 0.30);
    float ang = on * dir * 1.5707963 * (h1(beat + 120.0) < 0.6 ? a1 * (1.0 - a2) : a1 + 3.0 * a2);
    vec4  part = kind == 0 ? vec4(1, 0, 0, -1) : kind == 1 ? vec4(0, 1, -1, 0) : kind == 2 ? vec4(1, -1, 1, -1) : vec4(1, 0.5, -0.5, -1) * (h1(beat + 120.0) < 0.6 ? 1.0 : 0.0) + (h1(beat + 120.0) < 0.6 ? vec4(0) : vec4(1, 0, 0, -1));
    float shock = on * step(0.55, h1(beat + 160.0)) * smoothstep(0.0, 0.05, x) * exp(-x * 5.5);
    float open = clamp(on * 0.55 * smoothstep(0.0, 0.16, x) * smoothstep(1.0, 0.72, x) + shock * 0.5, 0.0, 1.0), in_ = 1.0 - pow(1.0 - clamp(time / 1.6, 0.0, 1.0), 3.0);
    float shade = 0.0;
    float tb = dot(-ro, rd); vec3 cl = ro + rd * tb;
    shade = 0.34 * smoothstep(2.3, 0.6, length(cl));
    o += c1 * 0.10 * exp(-dot(cl, cl) * 0.6) * (1.0 + open);
    vec3 LO[4], LD[4];                            // the ray, as each layer sees it
    for (int k = 0; k < 4; k++) {
        float an = -ang * part[k], cs = cos(an), sn = sin(an);
        LO[k] = turn(ro, axis, cs, sn); LD[k] = turn(rd, axis, cs, sn);
    }
    if (dot(cl, cl) < 9.0)
        for (int i = 0; i < 64; i++) {
            ivec3 g = ivec3(i % 4, i / 16, (i / 4) % 4);
            int   lv = level(i);
            float h = fract(sin(float(i) * 78.233) * 43758.5453);
            vec3  c = (vec3(g) - 1.5) * mix(0.56, 0.80 + 0.12 * h, open) * mix(3.0, 1.0, in_);
            // thrown out by the shock: cube 63 - i goes the other way
            float pr = float(min(i, 63 - i)), sg = i < 32 ? 1.0 : -1.0;
            c += shock * sg * (vec3(h1(pr + beat), h1(pr + beat + 17.0), h1(pr + beat + 31.0)) - 0.5) * 1.15;
            int  ly = axis == 0 ? g.x : axis == 1 ? g.y : g.z;
            vec3 ro = LO[ly], rd = LD[ly];
            float w = (lv == 0 ? 0.14 : 0.24) * (1.0 + 0.12 * shock * sin(pr * 2.4 + time * 21.0));
            vec3  t0 = (c - w - ro) / rd, t1 = (c + w - ro) / rd, a = min(t0, t1), z = max(t0, t1);
            float tn = max(a.x, max(a.y, a.z)), tf = min(z.x, min(z.y, z.z));
            if (tn > tf) continue;
            vec3  q = abs(ro + rd * tn - c); float lo = min(q.x, min(q.y, q.z)), hi = max(q.x, max(q.y, q.z)), mid = q.x + q.y + q.z - lo - hi;
            float e = smoothstep(0.034, 0.012, w - mid), v = float(lv) / 4.0;
            vec3  col = lv == 0 ? c0 : mix(c1, c2, v);
            if (part[ly] != 0.0 && lv > 0) col = mix(col, vec3(1.0), 0.30 * on * exp(-x * 7.0));   // the moving layers flash
            float top = ro.y + rd.y * tn - c.y > w - 0.004 ? 1.35 : a.x > a.z ? 1.0 : 0.72;
            float depth = clamp(1.0 - (tn - 7.4) * 0.22, 0.35, 1.0);
            float pulse = lv == 0 ? 1.0 : 0.85 + 0.25 * sin(time * 2.2 + h * 20.0);
            o += col * depth * (e * (lv == 0 ? 0.26 : 0.95) + (lv == 0 ? 0.015 : (0.20 + 0.60 * v) * top * pulse));
        }
    // reading beam
    vec2 b = vec2(length(cl.xz), cl.y); float y = mod(time * 0.7, 3.6) - 1.8;
    o += c1 * exp(-pow((cl.y - y) * 26.0, 2.0)) * smoothstep(1.75, 1.1, b.x) * 0.45;
    o = 1.0 - exp(-o * 1.5);
    float m = max(o.r, max(o.g, o.b));
    return vec4(o, clamp(max(m * 0.8, shade), 0.0, 1.0));
}
