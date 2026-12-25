// Tonight's Moon at its real phase, and today's path of the sun.
// args: 0 elongation from the sun (rad, 0 new, pi full), 1 time of day when
// locked, 2 sunrise, 3 sunset (fractions of a day), 4 -1 south of the equator.
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 v) {
    vec2 i = floor(v), f = fract(v); f = f * f * (3.0 - 2.0 * f);
    return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}
float fbm(vec2 v) { float s = 0.0, a = 0.5; for (int i = 0; i < 5; i++) { s += a * noise(v); v = v * 2.1 + 3.7; a *= 0.5; } return s; }
void over(inout vec4 dst, vec3 c, float a) { dst = vec4(c * a, a) + dst * (1.0 - a); }

// the real seas: longitude, latitude, radius (degrees), depth
const vec4 SEAS[13] = vec4[13](
    vec4(-16, 33, 18, .9), vec4(18, 28, 11, 1.), vec4(31, 8, 13, 1.), vec4(59, 17, 8, 1.), vec4(51, -8, 11, .85),
    vec4(35, -15, 6, .9), vec4(-17, -21, 12, .7), vec4(-39, -24, 7, .95), vec4(-57, 18, 19, .85), vec4(-45, -2, 13, .7),
    vec4(-23, -10, 9, .6), vec4(4, 13, 6, .6), vec4(-5, 56, 9, .45));
const vec4 RAYS[4] = vec4[4](vec4(-11, -43, 2.6, 1.), vec4(-20, 10, 2.4, .6), vec4(-38, 8, 1.7, .5), vec4(-47, 24, 1.4, .8));

vec3 dir(vec2 ll) { ll = radians(ll); return vec3(sin(ll.x) * cos(ll.y), sin(ll.y), cos(ll.x) * cos(ll.y)); }

float surface(vec3 n) {
    float rough = fbm(n.xy * 5.0 + 2.0), sea = 0.0;
    for (int i = 0; i < 13; i++) {
        float d = degrees(acos(clamp(dot(n, dir(SEAS[i].xy)), -1.0, 1.0)));
        sea = max(sea, SEAS[i].w * smoothstep(SEAS[i].z * 1.45, SEAS[i].z * 0.45, d + (rough - 0.5) * 12.0));
    }
    float b = mix(0.84, 0.46, sea) * (0.84 + 0.32 * fbm(n.xy * 17.0));
    for (int i = 0; i < 4; i++) {
        vec3  c = dir(RAYS[i].xy);
        float d = degrees(acos(clamp(dot(n, c), -1.0, 1.0)));
        vec2  t = n.xy - c.xy;
        float r = pow(0.5 + 0.5 * sin(atan(t.y, t.x) * 11.0 + float(i)), 3.0);
        b += RAYS[i].w * (0.22 * smoothstep(RAYS[i].z * 1.6, 0.0, d) + 0.16 * r * exp(-d / 13.0));
    }
    return b;
}

float height(float f, float rise, float set) {     // of the sun, 1 at noon, 0 at the horizon
    float noon = (rise + set) * 0.5, base = cos(3.14159265 * (set - rise));
    float h = (cos(6.2831853 * (f - noon)) - base) / (1.0 - base);
    return h > 0.0 ? h : h * 0.18;
}

vec4 draw(vec2 p, vec2 size) {
    vec4  o = vec4(0.0);
    const float RAD = 45.0;
    vec2  v = (p - vec2(size.x - 72.0, 90.0)) * vec2(1.0, -1.0);
    float d = length(v), e = args[0], litPart = 0.5 - 0.5 * cos(e);

    o += vec4(0.80, 0.88, 1.0, 0.6) * (0.10 + 0.24 * litPart) * exp(-max(d - RAD, 0.0) / 11.0) * step(RAD - 1.0, d);
    if (d < RAD + 1.0) {
        vec2  s = v / RAD;
        vec3  n = vec3(s, sqrt(max(1.0 - dot(s, s), 0.0)));
        vec3  sun = vec3(sin(e), 0.0, -cos(e));    // waxing: lit from the right
        float hemi = args[4] < 0.0 ? -1.0 : 1.0;   // upside down in the south
        n.xy *= hemi;
        float day = smoothstep(-0.05, 0.22, dot(n, sun));
        vec3  c = vec3(1.0, 0.975, 0.93) * surface(n) * (day + 0.045) + vec3(0.02, 0.03, 0.05);
        over(o, c, clamp(RAD - d + 0.5, 0.0, 1.0));
    }

    // the day: horizon, the sun's path (solid so far, faint ahead), the sun
    float x0 = 18.0, w = size.x - 36.0, horizon = 163.0, amp = 19.0;
    float f = (p.x - x0) / w, now = fract(args[1] + time / 86400.0);
    if (f >= 0.0 && f <= 1.0) {
        float h  = height(f, args[2], args[3]);
        float dh = (height(f + 0.004, args[2], args[3]) - h) / 0.004 * amp / w;
        float l  = clamp(1.3 - abs(p.y - (horizon - h * amp)) / sqrt(1.0 + dh * dh), 0.0, 1.0);
        over(o, h > 0.0 ? vec3(1.0, 0.80, 0.45) : color.rgb, l * (f < now ? 0.9 : 0.30));
        over(o, color.rgb, 0.22 * clamp(1.0 - abs(p.y - horizon), 0.0, 1.0));
        if (h > 0.0 && f < now && p.y < horizon && p.y > horizon - h * amp)
            over(o, vec3(1.0, 0.72, 0.35), 0.16 * (horizon - p.y) / amp);
    }
    float hn = height(now, args[2], args[3]);
    float ds = length(p - vec2(x0 + now * w, horizon - hn * amp));
    vec3  sc = hn > 0.0 ? vec3(1.0, 0.84, 0.50) : vec3(0.62, 0.68, 0.85);
    float gl = (hn > 0.0 ? 0.6 : 0.25) * exp(-ds / (6.0 + sin(time * 1.3)));
    o.rgb += sc * gl; o.a = max(o.a, gl * 0.6);
    over(o, mix(sc, vec3(1.0), 0.45), clamp(4.5 - ds, 0.0, 1.0));
    return clamp(o, 0.0, 1.0);
}
