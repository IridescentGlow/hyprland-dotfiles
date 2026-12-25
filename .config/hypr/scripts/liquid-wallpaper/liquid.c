// Liquid wallpaper: draws the wallpaper's layers through a small fluid
// simulation that the pointer stirs (the effect on alche.studio). Used by
// ../wallpaper-parallax.py inside a GtkGLArea; every call needs its GL context
// current. Build with build.sh.
#include <epoxy/gl.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct {
    GLuint vao, vbo, advect, divergence, jacobi, project, picture;
    GLuint vel[2], prs[2], div, fbo[5]; // fbo: vel0 vel1 prs0 prs1 div
    int    w, h, v, p, still;           // v, p: which of the pair is current
} Liquid;

static const char* VERT = "#version 300 es\nin vec2 pos; out vec2 uv;\nvoid main() { uv = pos * 0.5 + 0.5; gl_Position = vec4(pos, 0.0, 1.0); }";
#define HEAD "#version 300 es\nprecision highp float; precision highp sampler2D;\nin vec2 uv; out vec4 o;\n"

// Velocities are in screen heights per second, y up.
static const char* ADVECT = HEAD
    "uniform sampler2D vel; uniform float dt, aspect, decay, radius, grip; uniform vec2 a, b, push;\n"
    "void main() {\n"
    "    vec2 v = texture(vel, uv - texture(vel, uv).xy * vec2(1.0 / aspect, 1.0) * dt * 0.35).xy * decay;\n"
    "    vec2 k = vec2(aspect, 1.0), p = (uv - a) * k, s = (b - a) * k;\n"
    "    float d = length(p - s * clamp(dot(p, s) / max(dot(s, s), 1e-9), 0.0, 1.0));\n" // the stroke, not just its end
    "    v = mix(v, push, grip * exp(-d * d / (radius * radius)));\n"
    "    vec2 e = smoothstep(vec2(0.0), vec2(0.02), min(uv, 1.0 - uv));\n"               // the screen's edge holds still
    "    o = vec4(v * e.x * e.y, 0.0, 1.0);\n"
    "}";
static const char* DIVERGENCE = HEAD
    "uniform sampler2D vel; uniform vec2 px;\n"
    "void main() { o = vec4(0.5 * (texture(vel, uv + vec2(px.x, 0)).x - texture(vel, uv - vec2(px.x, 0)).x\n"
    "                            + texture(vel, uv + vec2(0, px.y)).y - texture(vel, uv - vec2(0, px.y)).y), 0, 0, 1); }";
static const char* JACOBI = HEAD
    "uniform sampler2D prs, div; uniform vec2 px;\n"
    "void main() { o = vec4(0.25 * (texture(prs, uv + vec2(px.x, 0)).x + texture(prs, uv - vec2(px.x, 0)).x\n"
    "                             + texture(prs, uv + vec2(0, px.y)).x + texture(prs, uv - vec2(0, px.y)).x - texture(div, uv).x), 0, 0, 1); }";
static const char* PROJECT = HEAD
    "uniform sampler2D vel, prs; uniform vec2 px;\n"
    "void main() { o = vec4(texture(vel, uv).xy - 0.5 * vec2(texture(prs, uv + vec2(px.x, 0)).x - texture(prs, uv - vec2(px.x, 0)).x,\n"
    "                                                         texture(prs, uv + vec2(0, px.y)).x - texture(prs, uv - vec2(0, px.y)).x), 0, 1); }";
// rect: the layer on the screen, px, y down. The picture is shifted along the flow.
static const char* PICTURE = HEAD
    "uniform sampler2D tex, chroma, vel; uniform vec2 size; uniform vec4 rect; uniform float gain, limit; uniform int kind;\n"
    "void main() {\n"
    "    vec2 p = vec2(uv.x, 1.0 - uv.y) * size;\n"
    "    vec2 d = texture(vel, uv).xy * vec2(1.0, -1.0) * size.y * gain;\n"
    "    d /= 1.0 + length(d) / max(limit, 0.001);\n"
    "    vec2 t = clamp((p - d - rect.xy) / rect.zw, 0.0, 1.0);\n"
    "    if (kind == 1) {\n" // NV12, BT.709 limited range
    "        float y = (texture(tex, t).r - 16.0 / 255.0) * 255.0 / 219.0;\n"
    "        vec2  c = (texture(chroma, t).rg - 128.0 / 255.0) * 255.0 / 224.0;\n"
    "        o = vec4(clamp(vec3(y + 1.5748 * c.y, y - 0.1873 * c.x - 0.4681 * c.y, y + 1.8556 * c.x), 0.0, 1.0), 1.0);\n"
    "    } else if (kind == 2) o = vec4(texture(tex, t).bgr, 1.0);\n" // BGRX
    "    else o = texture(tex, t);\n"
    "}";

static GLuint program(const char* frag) {
    const char* src[2]  = {VERT, frag};
    GLenum      type[2] = {GL_VERTEX_SHADER, GL_FRAGMENT_SHADER};
    GLuint      prog    = glCreateProgram();
    char        log[1024];
    GLint       ok;
    for (int i = 0; i < 2; i++) {
        GLuint s = glCreateShader(type[i]);
        glShaderSource(s, 1, &src[i], NULL);
        glCompileShader(s);
        glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
        if (!ok) {
            glGetShaderInfoLog(s, sizeof log, NULL, log);
            fprintf(stderr, "[liquid] shader: %s\n", log);
        }
        glAttachShader(prog, s);
        glDeleteShader(s);
    }
    glBindAttribLocation(prog, 0, "pos");
    glLinkProgram(prog);
    glGetProgramiv(prog, GL_LINK_STATUS, &ok);
    if (!ok) {
        glDeleteProgram(prog);
        return 0;
    }
    return prog;
}

static GLint U(GLuint prog, const char* name) { return glGetUniformLocation(prog, name); }

static void bind(int unit, GLuint tex) {
    glActiveTexture(GL_TEXTURE0 + unit);
    glBindTexture(GL_TEXTURE_2D, tex);
}

static void params(GLenum min, GLenum mag) {
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, min);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, mag);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
}

static void quad(Liquid* l) {
    glBindVertexArray(l->vao);
    glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
    glBindVertexArray(0);
}

void liquid_free(Liquid* l) {
    if (!l)
        return;
    GLuint progs[] = {l->advect, l->divergence, l->jacobi, l->project, l->picture};
    for (int i = 0; i < 5; i++)
        if (progs[i])
            glDeleteProgram(progs[i]);
    glDeleteTextures(2, l->vel);
    glDeleteTextures(2, l->prs);
    glDeleteTextures(1, &l->div);
    glDeleteFramebuffers(5, l->fbo);
    glDeleteBuffers(1, &l->vbo);
    glDeleteVertexArrays(1, &l->vao);
    free(l);
}

// Forget all motion.
void liquid_clear(Liquid* l) {
    GLint old;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &old);
    glClearColor(0, 0, 0, 0);
    for (int i = 0; i < 5; i++) {
        glBindFramebuffer(GL_FRAMEBUFFER, l->fbo[i]);
        glClear(GL_COLOR_BUFFER_BIT);
    }
    glBindFramebuffer(GL_FRAMEBUFFER, old);
    l->still = 1;
}

// aspect = width / height of the screen. NULL if this GPU can't do it.
Liquid* liquid_new(float aspect) {
    Liquid* l = calloc(1, sizeof *l);
    GLint   old;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &old);
    l->h          = 144;
    l->w          = (int)lroundf(144 * aspect);
    l->advect     = program(ADVECT);
    l->divergence = program(DIVERGENCE);
    l->jacobi     = program(JACOBI);
    l->project    = program(PROJECT);
    l->picture    = program(PICTURE);
    const float quadv[] = {-1, -1, 1, -1, -1, 1, 1, 1};
    glGenVertexArrays(1, &l->vao);
    glBindVertexArray(l->vao);
    glGenBuffers(1, &l->vbo);
    glBindBuffer(GL_ARRAY_BUFFER, l->vbo);
    glBufferData(GL_ARRAY_BUFFER, sizeof quadv, quadv, GL_STATIC_DRAW);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, NULL);
    glBindVertexArray(0);
    glGenTextures(2, l->vel);
    glGenTextures(2, l->prs);
    glGenTextures(1, &l->div);
    glGenFramebuffers(5, l->fbo);
    GLuint tex[5] = {l->vel[0], l->vel[1], l->prs[0], l->prs[1], l->div};
    int    ok     = l->advect && l->divergence && l->jacobi && l->project && l->picture;
    for (int i = 0; i < 5; i++) {
        bind(0, tex[i]);
        glTexStorage2D(GL_TEXTURE_2D, 1, i < 2 ? GL_RG16F : GL_R16F, l->w, l->h);
        params(GL_LINEAR, GL_LINEAR);
        glBindFramebuffer(GL_FRAMEBUFFER, l->fbo[i]);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex[i], 0);
        ok = ok && glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE;
    }
    glBindFramebuffer(GL_FRAMEBUFFER, old);
    if (!ok) {
        fprintf(stderr, "[liquid] this GL context can't run the simulation\n");
        liquid_free(l);
        return NULL;
    }
    liquid_clear(l);
    return l;
}

static void pass(Liquid* l, GLuint prog, int target, GLuint t0, const char* n0, GLuint t1, const char* n1) {
    glBindFramebuffer(GL_FRAMEBUFFER, l->fbo[target]);
    glUseProgram(prog);
    glUniform2f(U(prog, "px"), 1.f / l->w, 1.f / l->h);
    bind(0, t0);
    glUniform1i(U(prog, n0), 0);
    if (n1) {
        bind(1, t1);
        glUniform1i(U(prog, n1), 1);
    }
    quad(l);
}

// One step of dt seconds; the pointer went from a to b (0..1, y up) at
// (vx, vy) heights per second. grip 0 = just let it flow.
void liquid_step(Liquid* l, float dt, float ax, float ay, float bx, float by, float vx, float vy, float grip, float radius, float relax) {
    GLint old, view[4];
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &old);
    glGetIntegerv(GL_VIEWPORT, view);
    glViewport(0, 0, l->w, l->h);
    glDisable(GL_BLEND);
    glDisable(GL_SCISSOR_TEST);
    l->still = 0;

    glUseProgram(l->advect);
    glUniform1f(U(l->advect, "dt"), dt);
    glUniform1f(U(l->advect, "aspect"), (float)l->w / l->h);
    glUniform1f(U(l->advect, "decay"), expf(-relax * dt));
    glUniform1f(U(l->advect, "radius"), radius);
    glUniform1f(U(l->advect, "grip"), grip);
    glUniform2f(U(l->advect, "a"), ax, ay);
    glUniform2f(U(l->advect, "b"), bx, by);
    glUniform2f(U(l->advect, "push"), vx, vy);
    pass(l, l->advect, !l->v, l->vel[l->v], "vel", 0, NULL);
    l->v = !l->v;
    pass(l, l->divergence, 4, l->vel[l->v], "vel", 0, NULL);
    for (int i = 0; i < 14; i++) { // starts from the last step's answer
        pass(l, l->jacobi, 2 + !l->p, l->prs[l->p], "prs", l->div, "div");
        l->p = !l->p;
    }
    pass(l, l->project, !l->v, l->vel[l->v], "vel", l->prs[l->p], "prs");
    l->v = !l->v;

    glBindFramebuffer(GL_FRAMEBUFFER, old);
    glViewport(view[0], view[1], view[2], view[3]);
}

// (Re)fills a texture: kind 0 RGBA premultiplied (mipmapped), 1 NV12, 2 BGRX
// shown pixel by pixel. ids[2] start as 0. stride in bytes.
void liquid_upload(GLuint* ids, int kind, int w, int h, int stride, const unsigned char* data) {
    const int fresh = !ids[0];
    if (fresh)
        glGenTextures(kind == 1 ? 2 : 1, ids);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    bind(0, ids[0]);
    if (fresh) {
        glTexStorage2D(GL_TEXTURE_2D, kind == 0 ? 1 + (int)floor(log2(w > h ? w : h)) : 1, kind == 1 ? GL_R8 : GL_RGBA8, w, h);
        params(kind == 0 ? GL_LINEAR_MIPMAP_LINEAR : kind == 1 ? GL_LINEAR : GL_NEAREST, kind == 2 ? GL_NEAREST : GL_LINEAR);
    }
    glPixelStorei(GL_UNPACK_ROW_LENGTH, kind == 1 ? stride : stride / 4);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, kind == 1 ? GL_RED : GL_RGBA, GL_UNSIGNED_BYTE, data);
    if (kind == 0)
        glGenerateMipmap(GL_TEXTURE_2D);
    if (kind == 1) {
        bind(0, ids[1]);
        if (fresh) {
            glTexStorage2D(GL_TEXTURE_2D, 1, GL_RG8, w / 2, h / 2);
            params(GL_LINEAR, GL_LINEAR);
        }
        glPixelStorei(GL_UNPACK_ROW_LENGTH, stride / 2);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w / 2, h / 2, GL_RG, GL_UNSIGNED_BYTE, data + (size_t)stride * h);
    }
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 4);
}

void liquid_delete(GLuint* ids) {
    glDeleteTextures(2, ids);
    ids[0] = ids[1] = 0;
}

void liquid_begin(void) {
    glDisable(GL_SCISSOR_TEST);
    glClearColor(0, 0, 0, 0);
    glClear(GL_COLOR_BUFFER_BIT);
}

// A layer over the screen (width x height px) at rect, drawn between the
// columns x0 and x1. scale = device px per px.
void liquid_draw(Liquid* l, const GLuint* ids, int kind, float width, float height, float scale, float rx, float ry, float rw, float rh, float x0, float x1, float gain,
                 float limit) {
    const GLuint P = l->picture;
    const int    a = (int)lroundf(x0 * scale), b = (int)lroundf(x1 * scale);
    if (b <= a)
        return;
    glEnable(GL_SCISSOR_TEST);
    glScissor(a, 0, b - a, (int)ceilf(height * scale));
    glEnable(GL_BLEND);
    glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
    glUseProgram(P);
    bind(2, l->vel[l->v]);
    bind(1, kind == 1 ? ids[1] : 0);
    bind(0, ids[0]);
    glUniform1i(U(P, "tex"), 0);
    glUniform1i(U(P, "chroma"), 1);
    glUniform1i(U(P, "vel"), 2);
    glUniform1i(U(P, "kind"), kind);
    glUniform2f(U(P, "size"), width, height);
    glUniform4f(U(P, "rect"), rx, ry, rw, rh);
    glUniform1f(U(P, "gain"), l->still ? 0.f : gain);
    glUniform1f(U(P, "limit"), limit);
    quad(l);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_BLEND);
}
