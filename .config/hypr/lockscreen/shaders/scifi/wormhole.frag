// Wormhole. args: speed, load 0..1 (download, log scale)
float hash(vec2 v) { return fract(sin(dot(v, vec2(127.1, 311.7))) * 43758.5453); }
float noise(vec2 v, float wrap) {   // periodic in x
    vec2 i = floor(v), f = fract(v); f = f * f * (3.0 - 2.0 * f);
    float x0 = mod(i.x, wrap), x1 = mod(i.x + 1.0, wrap);
    return mix(mix(hash(vec2(x0, i.y)), hash(vec2(x1, i.y)), f.x), mix(hash(vec2(x0, i.y + 1.0)), hash(vec2(x1, i.y + 1.0)), f.x), f.y);
}
float box(vec2 q, vec2 b, float r) { q = abs(q) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
vec4 draw(vec2 p, vec2 size) {
    float mask = clamp(-box(p - size * 0.5, size * 0.5 - 1.5, 20.0), 0.0, 1.0);
    vec2  c = size * vec2(0.5, 0.5) + vec2(sin(time * 0.31) * 16.0, cos(time * 0.43) * 7.0);
    vec2  v = (p - c) / 95.0;
    float r = length(v) + 1e-4, z = 0.42 / r;                       // depth down the tunnel
    vec2  bend = vec2(sin(z * 0.35 + time * 0.4), cos(z * 0.29 - time * 0.33)) * 0.10 * min(z, 3.0) * r;
    v += bend; r = length(v) + 1e-4; z = 0.42 / r;
    float a = atan(v.y, v.x) / 6.2831853 + 0.5, tw = a + z * 0.045 + phase * 0.012;
    float load = args[1], fog = exp(-z * 0.16), near = smoothstep(0.02, 0.35, r);

    float n1 = noise(vec2(tw * 14.0, z * 1.3 + phase * 0.9), 14.0);
    float n2 = noise(vec2(tw * 34.0, z * 2.6 + phase * 1.7), 34.0);
    float n3 = noise(vec2(tw * 80.0, z * 0.9 + phase * 2.2), 80.0);
    float neb = n1 * 0.55 + n2 * 0.3 + n3 * 0.15;
    vec3  deep = vec3(0.10, 0.16, 0.62), mid = vec3(0.20, 0.62, 1.0), edge = vec3(0.86, 0.36, 1.0);
    vec3  o = mix(deep, mid, smoothstep(0.32, 0.72, neb)) * smoothstep(0.34, 0.95, neb) * 1.05;
    o += edge * pow(n3, 6.0) * 1.7;
    // ribs of light rushing past
    float rib = fract(z * 0.75 + phase * 0.55);
    o += mid * (exp(-rib * 11.0) + exp(-(1.0 - rib) * 30.0)) * 0.5 * (0.5 + n1);
    o *= fog * near * 1.25;
    // stars stretched by speed
    for (int l = 0; l < 3; l++) {
        float N = 46.0 + 34.0 * float(l), id = floor(a * N), h = hash(vec2(id, float(l)));
        float s = fract(z * (0.10 + 0.05 * h) + phase * (0.20 + 0.25 * h) + h * 7.0);
        float len = 0.05 + 0.26 * load + 0.05 * args[0] * 0.3;
        float w = abs(fract(a * N) - 0.5) / N * 6.2831853 * r * 95.0;
        o += vec3(0.82, 0.92, 1.0) * step(0.42, h) * exp(-w * w * 1.7) * smoothstep(len, 0.0, s) * near * smoothstep(0.05, 0.6, r) * 1.2;
    }
    // the far mouth
    o += vec3(0.80, 0.93, 1.0) * exp(-r * r * 130.0) * 1.3 + mid * exp(-r * 8.5) * 0.95;
    // darker where the text sits
    float text = max(smoothstep(46.0, 18.0, p.y), smoothstep(size.y - 48.0, size.y - 22.0, p.y));
    o *= 1.0 - 0.80 * text;
    o = 1.0 - exp(-o * 1.2);
    float m = max(o.r, max(o.g, o.b));
    float al = clamp(0.42 + 0.22 * text + m * 0.75, 0.0, 1.0) * mask;
    return vec4(o * mask, al);
}
