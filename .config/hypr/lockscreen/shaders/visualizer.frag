// Now playing: rounded bars with real (sub-pixel) heights, brighter at the top.
vec4 draw(vec2 p, vec2 size) {
    float n     = float(max(barCount, 1));
    float pitch = (size.x + 5.0) / n;              // 5 px gaps
    float w     = pitch - 5.0;
    int   i     = int(clamp(floor(p.x / pitch), 0.0, n - 1.0));
    float level = clamp(bars[i], 0.0, 1.0);
    float h     = 3.0 + level * (size.y - 3.0);
    vec2  half_ = vec2(w, h) * 0.5;
    vec2  c     = vec2(float(i) * pitch + half_.x, size.y - half_.y);
    float r     = min(min(half_.x, half_.y), 2.5);
    vec2  q     = abs(p - c) - half_ + r;
    float d     = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;
    float a     = clamp(0.5 - d, 0.0, 1.0);
    float up    = (size.y - p.y) / size.y;
    a *= mix(0.35, mix(0.70, 1.0, up), smoothstep(0.0, 0.06, level));
    return vec4(color.rgb, 1.0) * a * color.a;
}
