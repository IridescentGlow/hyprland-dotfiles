// Slim level bars, one per row. args: row count, then each level 0..1.
float box(vec2 q, vec2 b, float r) { q = abs(q) - b + r; return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r; }
vec4 draw(vec2 p, vec2 size) {
    float n = max(floor(args[0] + 0.5), 1.0), pitch = size.y / n, i = clamp(floor(p.y / pitch), 0.0, n - 1.0);
    float lv = clamp(args[1 + int(i)], 0.0, 1.0), y = p.y - (i + 0.5) * pitch, w = max(size.x * lv, 4.0);
    float track = clamp(0.5 - box(vec2(p.x - size.x * 0.5, y), vec2(size.x * 0.5, 2.0), 2.0), 0.0, 1.0);
    float fill  = clamp(0.5 - box(vec2(p.x - w * 0.5, y), vec2(w * 0.5, 2.0), 2.0), 0.0, 1.0);
    return vec4(color.rgb, 1.0) * max(track * 0.22, fill * 0.95) * color.a;
}
