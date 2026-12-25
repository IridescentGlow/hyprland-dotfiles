// The solar system right now, seen from a slowly circling camera.
// args[0..7]: heliocentric longitudes (rad), Mercury..Neptune, from lockdata.py.
// When the screen locks, about two years run by and come to rest on today.
// Orbit sizes are squeezed to fit; the directions are real.
const float TILT = 0.40;
const float R[8] = float[8](21.0, 31.0, 42.0, 53.0, 76.0, 95.0, 112.0, 128.0);
const float S[8] = float[8](1.7, 2.4, 2.6, 2.1, 4.6, 3.8, 3.0, 3.0);
const float DAYS[8] = float[8](88.0, 224.7, 365.3, 687.0, 4332.6, 10759.0, 30689.0, 60182.0);
const vec3  C[8] = vec3[8](vec3(.74,.70,.66), vec3(.98,.86,.62), vec3(.42,.72,1.), vec3(.97,.48,.30),
                           vec3(.93,.76,.58), vec3(.96,.86,.62), vec3(.62,.92,.94), vec3(.38,.54,1.));
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }

void over(inout vec4 dst, vec3 c, float a) { dst = vec4(c * a, a) + dst * (1.0 - a); }
void glow(inout vec4 dst, vec3 c, float a) { dst.rgb += c * a; dst.a = max(dst.a, a * 0.6); }

vec4 draw(vec2 p, vec2 size) {
    vec4  o   = vec4(0.0);
    vec2  c   = vec2(size.x * 0.5, 98.0);
    vec2  v   = vec2(p.x - c.x, c.y - p.y);        // y up
    float cam = time * 0.035;
    float days = -720.0 * pow(1.0 - clamp(time / 7.0, 0.0, 1.0), 3.0);

    // a few stars
    vec2  cell = floor(p / 13.0);
    float h    = hash(cell);
    if (h > 0.86 && p.y > 40.0 && p.y < size.y - 26.0 && p.x > 13.0 && p.x < size.x - 13.0) {
        vec2 s = (cell + 0.2 + 0.6 * vec2(hash(cell + 7.0), hash(cell + 3.0))) * 13.0;
        glow(o, vec3(0.9, 0.95, 1.0), exp(-dot(p - s, p - s) * 1.6) * (0.35 + 0.3 * sin(time * (0.6 + h) + h * 90.0)));
    }

    vec2  f    = vec2(v.x, v.y / TILT);            // the plane of the orbits
    float dist = length(f), ang = atan(f.y, f.x);
    float px   = length(vec2(f.x, f.y / TILT)) / max(dist, 1.0);   // plane units per screen px
    float nearSide = 0.5 - 0.5 * sin(ang);

    // asteroid belt, between Mars and Jupiter
    float ca = (ang - cam - time * 0.012) * 34.0, cr = dist / 2.6;
    vec2  bc = floor(vec2(ca, cr));
    if (dist > 60.0 && dist < 68.5 && hash(bc) > 0.58)
        glow(o, vec3(0.85, 0.8, 0.72), 0.32 * hash(bc + 5.0) * smoothstep(0.5, 0.1, length(fract(vec2(ca, cr)) - 0.5)) * (0.5 + nearSide * 0.5));

    for (int i = 0; i < 8; i++) {                  // orbits, with the path just travelled lit
        float line  = clamp(1.0 - abs(dist - R[i]) / px, 0.0, 1.0);
        float a     = args[i] + 6.2831853 * days / DAYS[i] + cam;
        float back  = mod(a - ang, 6.2831853);
        float trail = exp(-back * 1.5);
        o.rgb += mix(color.rgb, C[i], trail) * line * (0.13 + 0.10 * nearSide + 0.65 * trail);
        o.a    = max(o.a, line * (0.13 + 0.10 * nearSide + 0.65 * trail));
    }

    float d2 = length(v);                          // the sun
    float sunA = clamp(6.5 - d2, 0.0, 1.0);

    for (int pass = 0; pass < 2; pass++) {         // far planets, sun, near planets
        for (int i = 0; i < 8; i++) {
            float a = args[i] + 6.2831853 * days / DAYS[i] + cam;
            bool  far = sin(a) > 0.0;
            if (far != (pass == 0)) continue;
            float s = S[i] * (1.0 - 0.18 * sin(a));
            vec2  q = v - vec2(cos(a), sin(a) * TILT) * R[i];
            float d = length(q);
            glow(o, C[i], 0.38 * exp(-max(d - s, 0.0) / (s * 0.75)));
            // lit from the sun's side
            vec2  toSun = -normalize(vec2(cos(a), sin(a) * TILT));
            float lit   = 0.55 + 0.6 * clamp(dot(q / s, toSun) * 0.7 + 0.35, 0.0, 1.0);
            over(o, C[i] * lit, clamp(s - d + 0.5, 0.0, 1.0));
            if (i == 5) {                          // Saturn's ring
                float rd = length(vec2(q.x * 0.94 + q.y * 0.34, (q.y * 0.94 - q.x * 0.34) * 2.9));
                bool  front = q.y - q.x * 0.36 < 0.0;
                if (front || d > s) over(o, vec3(0.95, 0.88, 0.70), 0.85 * clamp(1.1 - abs(rd - s * 1.95) / 1.0, 0.0, 1.0));
            }
            if (i == 2) {                          // ours: a slow ping, and the Moon
                float ping = fract(time / 3.5);
                over(o, C[2], 0.75 * (1.0 - ping) * clamp(1.0 - abs(d - 3.0 - ping * 11.0), 0.0, 1.0));
                float m = time * 0.9;
                over(o, vec3(0.92), clamp(1.5 - length(q - vec2(cos(m), sin(m) * 0.5) * 6.5), 0.0, 1.0));
            }
        }
        if (pass == 0) {
            float ray = 0.85 + 0.15 * sin(atan(v.y, v.x) * 9.0 + time * 0.7) * sin(atan(v.y, v.x) * 5.0 - time * 0.5);
            glow(o, vec3(1.0, 0.62, 0.22), 0.85 * exp(-max(d2 - 5.0, 0.0) / (6.0 * ray)));
            over(o, mix(vec3(1.0, 0.98, 0.86), vec3(1.0, 0.76, 0.32), smoothstep(1.0, 6.5, d2)), sunA);
        }
    }
    return clamp(o, 0.0, 1.0);
}
