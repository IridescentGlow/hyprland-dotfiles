// Black hole. Light rays are bent step by step through its gravity; the ones
// that get away land on the real picture behind the card. The disc pulses with
// the bass. args: 1
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 v) {
    vec2 i = floor(v), f = fract(v); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + 1.0), f.x), f.y);
}
float box(vec2 q, vec2 b, float r) { q = abs(q) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
vec4 draw(vec2 p, vec2 size) {
    float mask = clamp(-box(p - size * 0.5, size * 0.5 - 1.0, 21.0), 0.0, 1.0);
    vec2  s = (p - vec2(size.x * 0.5, 99.0)) / 14.2;         // in units of the horizon's radius
    float ro_ = 0.20; s = vec2(s.x * cos(ro_) - s.y * sin(ro_), s.x * sin(ro_) + s.y * cos(ro_));
    float bass = 0.0; for (int i = 0; i < min(barCount, 5); i++) bass += bars[i] / 5.0;
    const float D = 26.0, EL = 0.155;
    vec3  f = vec3(0.0, -sin(EL), -cos(EL)), rt = vec3(1, 0, 0), up = cross(rt, f);
    vec3  pos = -f * D, dir = normalize(f * D + rt * s.x - up * s.y), d0 = dir;
    pos += dir * (D - 11.0);
    vec3  h = cross(pos, dir); float h2 = dot(h, h);
    vec3  glow = vec3(0.0); float trans = 1.0; bool fell = false; int hits = 0;
    for (int i = 0; i < 90; i++) {
        float r2 = dot(pos, pos), r = sqrt(r2);
        if (r < 1.0) { fell = true; break; }
        if (r > 11.5 && dot(pos, dir) > 0.0) break;
        float dt = clamp(0.13 * r, 0.05, 0.75);
        dir += -1.5 * h2 * pos / (r2 * r2 * r) * dt;
        vec3 nx = pos + dir * dt;
        if (pos.y * nx.y < 0.0) {                            // through the disc's plane
            vec3  c = mix(pos, nx, pos.y / (pos.y - nx.y));
            float q = length(c.xz);
            if (q > 2.3 && q < 8.2 && ++hits < 3) {
                float a = atan(c.z, c.x), w = 2.6 / pow(q, 1.5);
                float turn = a + time * w * 1.6;
                float n = noise(vec2(q * 4.2, 3.0 * cos(turn) + 11.0)) * 0.5 + noise(vec2(q * 9.0 + 5.0, 5.0 * sin(turn + q * 0.5) + 23.0)) * 0.5;
                float I = smoothstep(2.3, 2.9, q) * smoothstep(8.2, 3.6, q) * (0.35 + 1.15 * n);
                float beam = pow(1.0 + 0.62 * c.x / q / sqrt(max(q - 1.0, 1.0)), 3.2);   // brighter coming towards us
                vec3  col = mix(vec3(1.0, 0.34, 0.09), vec3(1.0, 0.90, 0.74), clamp(1.25 * beam * smoothstep(7.0, 2.4, q), 0.0, 1.0));
                glow += trans * col * I * beam * (1.35 + 1.6 * bass);
                trans *= 1.0 - clamp(I * 0.85, 0.0, 0.9);
            }
        }
        pos = nx;
    }
    // where the light came from, on the picture behind
    vec3  o = vec3(0.0);
    float R = length(s);
    if (!fell) {
        vec3 d = normalize(dir);
        vec2 off = vec2(d.x - d0.x, d.y - d0.y) * 105.0;
        off = vec2(off.x * cos(ro_) - off.y * sin(ro_), off.x * sin(ro_) + off.y * cos(ro_)) * vec2(1.0, -1.0);
        vec2 q = p + off * smoothstep(13.0, 8.0, R * 1.35 - 1.0);
        q = abs(q); q = size - abs(size - mod(q, 2.0 * size));   // mirrored at the card's edge
        o = behind(clamp(q, vec2(1.5), size - 1.5)) * (d.z < 0.2 ? 1.0 : 0.6);
        o *= mix(0.72, 1.0, smoothstep(2.6, 7.5, R));
    }
    // the photon ring: light that has circled the hole
    glow += trans * vec3(1.0, 0.80, 0.55) * exp(-pow((R - 2.68) * 9.0, 2.0)) * 0.55;
    o = o * trans + (1.0 - exp(-glow * 1.15));
    return vec4(min(o, 1.0), 1.0) * mask;
}
