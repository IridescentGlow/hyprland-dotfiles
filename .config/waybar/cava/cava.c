// Waybar module: an audio visualiser with smooth, rounded bars, matching the
// lock screen's. Waybar's text modules can only show 8 block heights; this one
// reads cava's raw 16 bit frames and draws them, 60 a second.
//
// Build: cava/build.sh. Options in config.jsonc ("cffi/cava"): bars,
// bar_width, gap, height (px), framerate. The colour is `color` of #cava-bars
// in style.css. Takes no space while nothing plays.
#include "waybar_cffi_module.h"
#include <errno.h>
#include <fcntl.h>
#include <glib-unix.h>
#include <math.h>
#include <signal.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>

const size_t wbcffi_version = 1;

#define MAX_BARS 64
#define HIDE_AFTER 1.5 // seconds of silence

typedef struct {
    int        bars, width, gap, height, fps;
    GtkWidget *root, *area;
    GPid       pid;
    int        fd;
    guint      watch;
    uint8_t    buf[MAX_BARS * 2];
    size_t     got;
    uint16_t   level[MAX_BARS];
    gint64     heard; // last frame with sound, monotonic µs
} Cava;

static void round_rect(cairo_t *cr, double x, double y, double w, double h, double r) {
    r = fmin(r, fmin(w, h) / 2);
    cairo_new_sub_path(cr);
    cairo_arc(cr, x + w - r, y + r, r, -G_PI_2, 0);
    cairo_arc(cr, x + w - r, y + h - r, r, 0, G_PI_2);
    cairo_arc(cr, x + r, y + h - r, r, G_PI_2, G_PI);
    cairo_arc(cr, x + r, y + r, r, G_PI, 3 * G_PI_2);
    cairo_close_path(cr);
}

static gboolean on_draw(GtkWidget *w, cairo_t *cr, gpointer data) {
    Cava            *c   = data;
    GtkStyleContext *ctx = gtk_widget_get_style_context(w);
    GdkRGBA          col;
    gtk_style_context_get_color(ctx, gtk_style_context_get_state(ctx), &col);
    const double H = c->height, top = (gtk_widget_get_allocated_height(w) - H) / 2;

    // brighter towards the top, like the lock screen's
    cairo_pattern_t *g = cairo_pattern_create_linear(0, top, 0, top + H);
    cairo_pattern_add_color_stop_rgba(g, 0, col.red, col.green, col.blue, col.alpha);
    cairo_pattern_add_color_stop_rgba(g, 1, col.red, col.green, col.blue, col.alpha * 0.65);
    cairo_set_source(cr, g);
    cairo_pattern_destroy(g);
    for (int i = 0; i < c->bars; i++) {
        const double h = c->width + c->level[i] / 65535.0 * (H - c->width); // silent = a dot
        round_rect(cr, i * (c->width + c->gap), top + H - h, c->width, h, c->width / 2.0);
    }
    cairo_fill(cr);
    return FALSE;
}

static void show(Cava *c, gboolean on) {
    if (gtk_widget_get_visible(c->area) == on)
        return;
    gtk_widget_set_visible(c->area, on);
    gtk_widget_set_visible(c->root, on);
}

static void frame(Cava *c) {
    uint16_t now[MAX_BARS];
    memcpy(now, c->buf, c->bars * 2);
    gboolean sound = FALSE;
    for (int i = 0; i < c->bars; i++)
        sound |= now[i] > 0;
    if (sound)
        c->heard = g_get_monotonic_time();
    show(c, c->heard && g_get_monotonic_time() - c->heard < HIDE_AFTER * G_USEC_PER_SEC);
    if (memcmp(now, c->level, c->bars * 2) == 0)
        return; // silence costs nothing
    memcpy(c->level, now, c->bars * 2);
    gtk_widget_queue_draw(c->area);
}

static gboolean on_data(gint fd, GIOCondition cond, gpointer data) {
    Cava        *c    = data;
    const size_t size = c->bars * 2;
    while (TRUE) {
        const ssize_t n = read(fd, c->buf + c->got, size - c->got);
        if (n < 0 && errno == EINTR)
            continue;
        if (n < 0 && errno == EAGAIN)
            return G_SOURCE_CONTINUE;
        if (n <= 0) { // cava ended
            c->watch = 0;
            show(c, FALSE);
            return G_SOURCE_REMOVE;
        }
        c->got += n;
        if (c->got == size) {
            c->got = 0;
            frame(c);
        }
    }
}

static void child_setup(gpointer unused) { prctl(PR_SET_PDEATHSIG, SIGTERM); } // never outlive waybar

static void reap(GPid pid, gint status, gpointer data) { g_spawn_close_pid(pid); }

static void start(Cava *c) {
    char *conf = g_build_filename(g_get_user_runtime_dir(), "waybar-cava.conf", NULL);
    char *text = g_strdup_printf("[general]\nbars = %d\nframerate = %d\n[input]\nmethod = pipewire\nsource = auto\n"
                                 "[output]\nmethod = raw\nraw_target = /dev/stdout\ndata_format = binary\nbit_format = 16bit\n",
                                 c->bars, c->fps);
    g_file_set_contents(conf, text, -1, NULL);
    char   *argv[] = {"cava", "-p", conf, NULL};
    GError *err    = NULL;
    if (g_spawn_async_with_pipes(NULL, argv, NULL, G_SPAWN_SEARCH_PATH | G_SPAWN_DO_NOT_REAP_CHILD | G_SPAWN_STDERR_TO_DEV_NULL,
                                 child_setup, NULL, &c->pid, NULL, &c->fd, NULL, &err)) {
        g_child_watch_add(c->pid, reap, NULL);
        g_unix_set_fd_nonblocking(c->fd, TRUE, NULL);
        c->watch = g_unix_fd_add(c->fd, G_IO_IN | G_IO_HUP | G_IO_ERR, on_data, c);
    } else {
        g_warning("cava module: %s", err->message);
        g_error_free(err);
    }
    g_free(text);
    g_free(conf);
}

void *wbcffi_init(const wbcffi_init_info *info, const wbcffi_config_entry *entries, size_t n) {
    Cava *c = g_new0(Cava, 1);
    c->bars = 14, c->width = 4, c->gap = 3, c->height = 16, c->fps = 60, c->fd = -1;
    for (size_t i = 0; i < n; i++) {
        const int v = atoi(entries[i].value);
        if (v <= 0)
            continue;
        if (!strcmp(entries[i].key, "bars"))
            c->bars = CLAMP(v, 2, MAX_BARS) & ~1; // cava's stereo needs an even number
        else if (!strcmp(entries[i].key, "bar_width"))
            c->width = v;
        else if (!strcmp(entries[i].key, "gap"))
            c->gap = v;
        else if (!strcmp(entries[i].key, "height"))
            c->height = v;
        else if (!strcmp(entries[i].key, "framerate"))
            c->fps = v;
    }
    c->root = GTK_WIDGET(info->get_root_widget(info->obj));
    c->area = gtk_drawing_area_new();
    gtk_widget_set_name(c->area, "cava-bars");
    gtk_widget_set_size_request(c->area, c->bars * (c->width + c->gap) - c->gap, c->height);
    gtk_widget_set_margin_start(c->area, 8);
    gtk_widget_set_margin_end(c->area, 6);
    gtk_widget_set_no_show_all(c->area, TRUE); // waybar shows everything at start
    g_signal_connect(c->area, "draw", G_CALLBACK(on_draw), c);
    gtk_container_add(GTK_CONTAINER(c->root), c->area);
    start(c);
    return c;
}

void wbcffi_deinit(void *instance) {
    Cava *c = instance;
    if (c->watch)
        g_source_remove(c->watch);
    if (c->pid > 0)
        kill(c->pid, SIGTERM);
    if (c->fd >= 0)
        close(c->fd);
    g_signal_handlers_disconnect_by_data(c->area, c);
    g_free(c);
}

void wbcffi_update(void *instance) {}
void wbcffi_refresh(void *instance, int signal) {}
void wbcffi_doaction(void *instance, const char *name) {}
