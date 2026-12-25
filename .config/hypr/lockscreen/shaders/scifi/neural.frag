// Neural net. args: 1, 15 core loads 0..1; busy cores fire more pulses
const int N = 26;
float h1(float x) { return fract(sin(x * 127.1 + 3.7) * 43758.5453); }
vec4 draw(vec2 p, vec2 size) {
    vec2  s = p - vec2(size.x * 0.5, 95.0);
    vec3  c1 = mix(vec3(0.22, 0.72, 1.0), color.rgb, 0.2), c2 = vec3(1.0, 0.42, 0.80), hot = vec3(1.0, 0.86, 0.62), o = vec3(0.0);
    vec3  P[N];                                   // xy on screen, z = depth scale
    float ca = cos(time * 0.17), sa = sin(time * 0.17), ct = cos(0.32), st = sin(0.32);
    for (int i = 0; i < N; i++) {                 // spread over an ellipsoid, drifting
        float f = float(i) + 0.5, y = 1.0 - 2.0 * f / float(N), a = f * 2.39996, q = sqrt(1.0 - y * y), k = 0.55 + 0.45 * h1(f);
        vec3  w = vec3(cos(a) * q, y, sin(a) * q) * k;
        w += 0.06 * vec3(sin(time * 0.7 + f), cos(time * 0.6 + f * 2.0), sin(time * 0.5 + f * 3.0));
        w = vec3(w.x * ca - w.z * sa, w.y, w.x * sa + w.z * ca);
        w = vec3(w.x, w.y * ct - w.z * st, w.y * st + w.z * ct);
        float z = 1.0 / (1.0 - w.z * 0.32);
        P[i] = vec3(w.x * 122.0 * z, w.y * 66.0 * z, z);
    }
    for (int i = 0; i < N; i++) {
        float load = args[1 + (i % 15)], near = smoothstep(0.75, 1.4, P[i].z);
        for (int k = 0; k < 3; k++) {
            int   j = (i + (k == 0 ? 3 : k == 1 ? 5 : 8)) % N;
            vec2  a = P[i].xy, b = P[j].xy, ab = b - a, ap = s - a;
            float L = length(ab), u = clamp(dot(ap, ab) / (L * L), 0.0, 1.0);
            // axons sag a little
            vec2  nrm = vec2(-ab.y, ab.x) / L;
            float d = abs(dot(ap, nrm) - sin(u * 3.14159) * L * 0.08 * (h1(float(i * 3 + k)) - 0.5) * 2.0);
            if (u <= 0.0 || u >= 1.0) d = min(length(ap), length(s - b));
            if (d > 9.0) continue;
            o += c1 * (0.10 + 0.26 * near) * exp(-d * d * 1.3) * smoothstep(135.0, 60.0, L);
            float seed = h1(float(i * 7 + k)), ph = time * (0.22 + 0.5 * load) + seed * 9.0, t = fract(ph);
            if (h1(floor(ph) + seed * 31.0) < 0.22 + 0.75 * load) {  // a pulse, with a tail
                float back = (t - u) * L;
                float g = back > 0.0 ? exp(-back * 0.10) : exp(back * 0.9);
                o += mix(c2, hot, exp(-abs(back) * 0.3)) * g * exp(-d * d * 0.55) * 1.15 * (0.4 + near);
            }
        }
    }
    for (int i = 0; i < N; i++) {
        float load = args[1 + (i % 15)], z = P[i].z, d = length(s - P[i].xy), R = 1.5 * z * z * (1.0 + 0.8 * load);
        float fire = 0.45 + 0.55 * pow(0.5 + 0.5 * sin(time * (1.5 + 5.0 * load) + float(i) * 2.1), 3.0);
        vec3  c = mix(c1, c2, smoothstep(0.15, 0.8, load));
        o += mix(c, vec3(1.0), 0.75) * clamp(R - d + 0.6, 0.0, 1.0) * (0.35 + 0.5 * z);
        o += c * exp(-max(d - R, 0.0) * 0.30) * fire * (0.25 + 0.5 * load + 0.22 * z);
    }
    o = 1.0 - exp(-o * 1.25);
    float m = max(o.r, max(o.g, o.b)), shade = 0.30 * smoothstep(1.15, 0.45, length(s / vec2(140.0, 80.0)));
    return vec4(o, clamp(max(m * 0.7, shade), 0.0, 1.0));
}
