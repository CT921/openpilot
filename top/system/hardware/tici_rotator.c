// TOP: the comma three (tici) display's rotator, with the CPU to fall back on.
//
// raylib's COMMA backend draws the UI on the CPU into a landscape target and has the display's rotator
// (sde_rotator, a v4l2 mem2mem device) turn it into one of two portrait panel buffers to flip to.
// On some comma three boots (the AGNOS 12.8 boot image of agnos_tici.json, on earlier AGNOS 20 releases)
// every rotator job failed ("COMMA: Failed to rotate the frame: Input/output error") and nothing reached the
// screen. On 20.8 the same comma three's rotator works, and spares the UI's core ~12 ms a frame.
//
// launch_chffrplus.sh builds this on a comma three and LD_PRELOADs it. It wraps ioctl() on the rotator:
// - the hardware does the jobs. msgq wakes a subscriber's thread with SIGUSR2 for every message (hundreds a
//   second on the UI's), and each one landing in the driver's wait for a job logged "<SDEROT_ERR> fail dqbuf
//   ... r:-512" (the wait restarts, so nothing else showed): ~90 kernel lines a second, 10% of a core in
//   journald and 5 MB a minute in the rlog. SIGUSR2 is held off for the wait and delivered right after.
// - if a job fails, the CPU does them from then on (raylib drops that frame and restarts the rotator's queues),
//   with the same transform the rotator would apply, into the same panel buffers raylib flips. The driver
//   still takes the formats and controls, which are kept for that.
// Every other ioctl, and every other device, goes straight to libc.
//
//   TICI_CPU_ROTATOR=1     the CPU does the jobs from the start
//   TICI_HW_ROTATOR=1      the hardware only, even when its jobs fail (to test it)
//   TICI_DISPLAY_ROT180=1  turn the picture by another 180 degrees
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#include <linux/videodev2.h>

#define MAX_CAPTURE 4
#define MAX_MAPPINGS 4
#define MAX_OTHER_DEVICES 16
#define TILE 32

typedef int (*ioctl_fn)(int, unsigned long, ...);
static ioctl_fn real_ioctl;
enum { MODE_AUTO, MODE_HW, MODE_CPU };
static int mode;
static int cpu_jobs;  // the CPU does the jobs: from the start (TICI_CPU_ROTATOR), or since one failed on the hardware
static int extra_rotation;

static int call_real(int fd, unsigned long request, void *arg) {
  if (real_ioctl) return real_ioctl(fd, request, arg);
  return (int)syscall(SYS_ioctl, fd, request, arg);
}

static int env_set(const char *name) {
  const char *value = getenv(name);
  return value && strcmp(value, "1") == 0;
}

static void read_settings(void) {
  mode = env_set("TICI_CPU_ROTATOR") ? MODE_CPU : env_set("TICI_HW_ROTATOR") ? MODE_HW : MODE_AUTO;
  cpu_jobs = mode == MODE_CPU;
  extra_rotation = env_set("TICI_DISPLAY_ROT180") ? 180 : 0;
}

__attribute__((constructor)) static void init(void) {
  real_ioctl = (ioctl_fn)dlsym(RTLD_NEXT, "ioctl");
  read_settings();
}

typedef struct {
  int fd;
  size_t length;
  uint8_t *map;
} mapping;

typedef struct {
  int index, fd;
  size_t length;
} queued;

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct {
  // devices seen on the ioctls below: the rotator's, and the ones that aren't
  int rotator_known;
  dev_t rotator;
  int n_others;
  dev_t others[MAX_OTHER_DEVICES];

  int rotate, vflip, hflip;
  int have_source, have_dest;
  struct v4l2_pix_format source, dest;  // the OUTPUT queue's (what raylib drew) and the CAPTURE queue's

  int source_queued, source_done;
  queued source_buffer;
  int n_capture;
  queued capture[MAX_CAPTURE];
  uint32_t sequence;

  // mappings of the buffers' dmabuf fds, kept while raylib keeps them: the target's pages fault in
  // only once. raylib's buffers change only with a new setup, which starts with VIDIOC_REQBUFS
  mapping maps[MAX_MAPPINGS];
  int next_map;
  int announced, warned, hw_announced;
} rot;

static void forget_mappings(void) {
  for (int i = 0; i < MAX_MAPPINGS; i++) {
    if (rot.maps[i].map) munmap(rot.maps[i].map, rot.maps[i].length);
    rot.maps[i] = (mapping){.fd = -1};
  }
  rot.next_map = 0;
}

static void forget_queues(void) {
  rot.source_queued = rot.source_done = 0;
  rot.n_capture = 0;
}

static uint8_t *map_buffer(int fd, size_t length) {
  for (int i = 0; i < MAX_MAPPINGS; i++) {
    if (rot.maps[i].map && rot.maps[i].fd == fd && rot.maps[i].length >= length) return rot.maps[i].map;
  }
  void *map = mmap(NULL, length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (map == MAP_FAILED) return NULL;
  mapping *slot = &rot.maps[rot.next_map];
  rot.next_map = (rot.next_map + 1) % MAX_MAPPINGS;
  if (slot->map) munmap(slot->map, slot->length);
  *slot = (mapping){.fd = fd, .length = length, .map = map};
  return map;
}

// whether fd is the rotator: its device is looked up once, by the driver's name
static int is_rotator(int fd) {
  struct stat st;
  if (fstat(fd, &st) || !S_ISCHR(st.st_mode)) return 0;
  if (rot.rotator_known && st.st_rdev == rot.rotator) return 1;
  for (int i = 0; i < rot.n_others; i++) {
    if (st.st_rdev == rot.others[i]) return 0;
  }
  struct v4l2_capability cap;
  memset(&cap, 0, sizeof(cap));
  int rotator = call_real(fd, VIDIOC_QUERYCAP, &cap) == 0 && strcmp((const char *)cap.driver, "sde_rotator") == 0;
  if (rotator) {
    rot.rotator = st.st_rdev;
    rot.rotator_known = 1;
  } else if (rot.n_others < MAX_OTHER_DEVICES) {
    rot.others[rot.n_others++] = st.st_rdev;
  }
  return rotator;
}

// the rotator's transform: flips first, then a clockwise rotation (90 with a vertical flip is a transpose).
// the source pixel of destination pixel (r, c) is at base + r * step_r + c * step_c bytes
static int transform(ptrdiff_t *base, ptrdiff_t *step_r, ptrdiff_t *step_c) {
  const struct v4l2_pix_format *s = &rot.source, *d = &rot.dest;
  int w = (int)s->width, h = (int)s->height;
  int rotate = (rot.rotate + extra_rotation) % 360;
  int quarter = rotate == 90 || rotate == 270;
  if (s->pixelformat != d->pixelformat || w <= 0 || h <= 0) return -EINVAL;
  if ((int)d->width != (quarter ? h : w) || (int)d->height != (quarter ? w : h)) return -EINVAL;
  if (s->bytesperline < (uint32_t)w * 4 || d->bytesperline < d->width * 4) return -EINVAL;

  // flipped source row and column of (r, c): a + b * r + c * c
  int ar, br, cr, ac, bc, cc;
  switch (rotate) {
    case 0:   ar = 0;     br = 1;  cr = 0;  ac = 0;     bc = 0;  cc = 1;  break;
    case 90:  ar = h - 1; br = 0;  cr = -1; ac = 0;     bc = 1;  cc = 0;  break;
    case 180: ar = h - 1; br = -1; cr = 0;  ac = w - 1; bc = 0;  cc = -1; break;
    case 270: ar = 0;     br = 0;  cr = 1;  ac = w - 1; bc = -1; cc = 0;  break;
    default: return -EINVAL;
  }
  if (rot.vflip) { ar = h - 1 - ar; br = -br; cr = -cr; }
  if (rot.hflip) { ac = w - 1 - ac; bc = -bc; cc = -cc; }

  ptrdiff_t stride = s->bytesperline;
  *base = ar * stride + ac * 4;
  *step_r = br * stride + bc * 4;
  *step_c = cr * stride + cc * 4;
  return 0;
}

// 32 bit pixels, in tiles: the source's lines of a tile stay cached, the destination is written in runs
static void rotate_frame(const uint8_t *src, uint8_t *dst, ptrdiff_t base, ptrdiff_t step_r, ptrdiff_t step_c) {
  int width = (int)rot.dest.width, height = (int)rot.dest.height;
  ptrdiff_t dst_stride = rot.dest.bytesperline;
  for (int r0 = 0; r0 < height; r0 += TILE) {
    int r1 = r0 + TILE < height ? r0 + TILE : height;
    for (int c0 = 0; c0 < width; c0 += TILE) {
      int c1 = c0 + TILE < width ? c0 + TILE : width;
      for (int r = r0; r < r1; r++) {
        const uint8_t *s = src + base + r * step_r + c0 * step_c;
        uint32_t *d = (uint32_t *)(dst + r * dst_stride) + c0;
        for (int c = c0; c < c1; c++, s += step_c) {
          uint32_t pixel;
          memcpy(&pixel, s, sizeof(pixel));
          *d++ = pixel;
        }
      }
    }
  }
#if defined(__aarch64__)
  __asm__ volatile("dsb st" ::: "memory");  // the panel buffer is write-combined, and the display reads it next
#else
  __atomic_thread_fence(__ATOMIC_SEQ_CST);
#endif
}

static size_t frame_size(const struct v4l2_pix_format *f) {
  size_t size = (size_t)f->bytesperline * f->height;
  return f->sizeimage > size ? f->sizeimage : size;
}

static int run_job(const queued *dest) {
  ptrdiff_t base, step_r, step_c;
  if (!rot.have_source || !rot.have_dest || transform(&base, &step_r, &step_c)) return -EINVAL;
  size_t source_size = frame_size(&rot.source), dest_size = frame_size(&rot.dest);
  if (rot.source_buffer.length < source_size || dest->length < dest_size) return -EINVAL;

  const uint8_t *src = map_buffer(rot.source_buffer.fd, rot.source_buffer.length);
  uint8_t *dst = map_buffer(dest->fd, dest->length);
  if (!src || !dst) return -errno ? -errno : -ENOMEM;
  rotate_frame(src, dst, base, step_r, step_c);

  if (!rot.announced) {
    fprintf(stderr, "tici_rotator: rotating %ux%u -> %ux%u on the CPU (rotate %d, vflip %d, hflip %d, extra %d)\n",
            rot.source.width, rot.source.height, rot.dest.width, rot.dest.height, rot.rotate, rot.vflip, rot.hflip, extra_rotation);
    rot.announced = 1;
  }
  return 0;
}

static void fill_done(struct v4l2_buffer *b, const queued *q, size_t bytes) {
  struct timespec now;
  clock_gettime(CLOCK_MONOTONIC, &now);
  b->index = (uint32_t)q->index;
  b->memory = V4L2_MEMORY_USERPTR;
  b->m.userptr = (unsigned long)q->fd;
  b->length = (uint32_t)q->length;
  b->bytesused = (uint32_t)bytes;
  b->flags = V4L2_BUF_FLAG_TIMESTAMP_MONOTONIC;
  b->field = V4L2_FIELD_NONE;
  b->timestamp.tv_sec = now.tv_sec;
  b->timestamp.tv_usec = now.tv_nsec / 1000;
  b->sequence = rot.sequence;
}

static int queue_buffer(struct v4l2_buffer *b) {
  if (b->memory != V4L2_MEMORY_USERPTR) return -EINVAL;
  // the rotator takes the dmabuf fd as the user pointer
  queued q = {.index = (int)b->index, .fd = (int)b->m.userptr, .length = b->length};
  if (b->type == V4L2_BUF_TYPE_VIDEO_OUTPUT) {
    if (rot.source_queued) return -EBUSY;
    rot.source_buffer = q;
    rot.source_queued = 1;
    rot.source_done = 0;
    return 0;
  }
  if (rot.n_capture == MAX_CAPTURE) return -EBUSY;
  rot.capture[rot.n_capture++] = q;
  return 0;
}

static int dequeue_buffer(struct v4l2_buffer *b) {
  if (b->type == V4L2_BUF_TYPE_VIDEO_OUTPUT) {
    if (!rot.source_done) return -EAGAIN;
    fill_done(b, &rot.source_buffer, rot.source_buffer.length);
    rot.source_queued = rot.source_done = 0;
    return 0;
  }
  if (!rot.source_queued || rot.source_done || rot.n_capture == 0) return -EAGAIN;
  queued dest = rot.capture[0];
  memmove(&rot.capture[0], &rot.capture[1], (size_t)(rot.n_capture - 1) * sizeof(queued));
  rot.n_capture--;

  int ret = run_job(&dest);
  if (ret && !rot.warned) {
    fprintf(stderr, "tici_rotator: can't rotate %ux%u (%u bytes per line) -> %ux%u (%u bytes per line): %s\n",
            rot.source.width, rot.source.height, rot.source.bytesperline,
            rot.dest.width, rot.dest.height, rot.dest.bytesperline, strerror(-ret));
    rot.warned = 1;
  }
  rot.source_done = 1;
  rot.sequence++;
  fill_done(b, &dest, rot.dest.sizeimage);
  if (ret) b->flags |= V4L2_BUF_FLAG_ERROR;
  return 0;
}

// -1 with errno set, as ioctl() returns
static int fail(int ret) {
  if (ret < 0) {
    errno = -ret;
    return -1;
  }
  return ret;
}

static int rotator_ioctl(int fd, unsigned long request, void *arg) {
  switch (request) {
    case VIDIOC_QBUF:
    case VIDIOC_DQBUF: {
      struct v4l2_buffer *b = arg;
      if (b->type != V4L2_BUF_TYPE_VIDEO_OUTPUT && b->type != V4L2_BUF_TYPE_VIDEO_CAPTURE) return call_real(fd, request, arg);
      return fail(request == VIDIOC_QBUF ? queue_buffer(b) : dequeue_buffer(b));
    }
    case VIDIOC_S_FMT: {
      int ret = call_real(fd, request, arg);
      const struct v4l2_format *f = arg;
      if (ret == 0 && f->type == V4L2_BUF_TYPE_VIDEO_OUTPUT) {
        rot.source = f->fmt.pix;
        rot.have_source = 1;
      } else if (ret == 0 && f->type == V4L2_BUF_TYPE_VIDEO_CAPTURE) {
        rot.dest = f->fmt.pix;
        rot.have_dest = 1;
      }
      return ret;
    }
    case VIDIOC_S_CTRL: {
      int ret = call_real(fd, request, arg);
      const struct v4l2_control *c = arg;
      if (ret == 0 && c->id == V4L2_CID_ROTATE) rot.rotate = c->value;
      if (ret == 0 && c->id == V4L2_CID_VFLIP) rot.vflip = !!c->value;
      if (ret == 0 && c->id == V4L2_CID_HFLIP) rot.hflip = !!c->value;
      return ret;
    }
    case VIDIOC_REQBUFS:
      forget_mappings();
      forget_queues();
      return call_real(fd, request, arg);
    case VIDIOC_STREAMOFF:
      forget_queues();
      return call_real(fd, request, arg);
    default:
      return call_real(fd, request, arg);
  }
}

static const char *mode_name(void) {
  return mode == MODE_HW ? "hardware only" : "the CPU takes over if a job fails";
}

// a job on the hardware: QBUF, or DQBUF waiting for it with SIGUSR2 held off. Called without the lock: the wait
// can take a frame. A failed one (other than EAGAIN/EINTR) hands the jobs to the CPU, unless TICI_HW_ROTATOR
static int hardware_job(int fd, unsigned long request, struct v4l2_buffer *b) {
  int ret, saved;
  if (request == VIDIOC_DQBUF) {
    sigset_t usr2, old;
    sigemptyset(&usr2);
    sigaddset(&usr2, SIGUSR2);
    pthread_sigmask(SIG_BLOCK, &usr2, &old);
    ret = call_real(fd, request, b);
    saved = errno;
    pthread_sigmask(SIG_SETMASK, &old, NULL);  // a SIGUSR2 that came in the meantime is delivered here
  } else {
    ret = call_real(fd, request, b);
    saved = errno;
  }
  int failed = ret ? (saved != EAGAIN && saved != EINTR) : (request == VIDIOC_DQBUF && (b->flags & V4L2_BUF_FLAG_ERROR));

  pthread_mutex_lock(&lock);
  if (failed && mode == MODE_AUTO && !cpu_jobs) {
    cpu_jobs = 1;
    forget_queues();
    fprintf(stderr, "tici_rotator: the display's rotator failed a job (%s), the CPU rotates from now on\n",
            ret ? strerror(saved) : "error flag");
  } else if (!failed && !ret && request == VIDIOC_DQBUF && b->type == V4L2_BUF_TYPE_VIDEO_CAPTURE && !rot.hw_announced) {
    fprintf(stderr, "tici_rotator: the display's rotator turns the frames (%s)\n", mode_name());
    rot.hw_announced = 1;
  }
  pthread_mutex_unlock(&lock);
  errno = saved;
  return ret;
}

int ioctl(int fd, unsigned long request, ...) {
  va_list ap;
  va_start(ap, request);
  void *arg = va_arg(ap, void *);
  va_end(ap);

  switch (request) {
    case VIDIOC_QBUF:
    case VIDIOC_DQBUF:
    case VIDIOC_S_FMT:
    case VIDIOC_S_CTRL:
    case VIDIOC_REQBUFS:
    case VIDIOC_STREAMOFF:
      if (arg) break;
      return call_real(fd, request, arg);
    default:
      return call_real(fd, request, arg);
  }

  int job = request == VIDIOC_QBUF || request == VIDIOC_DQBUF;
  pthread_mutex_lock(&lock);
  int rotator = is_rotator(fd);
  int on_hardware = rotator && job && !cpu_jobs;
  // the CPU's jobs, and the formats, controls and queue resets either way (the driver takes those too)
  int ret = rotator && !on_hardware ? rotator_ioctl(fd, request, arg) : 0;
  int saved = errno;
  pthread_mutex_unlock(&lock);
  if (!rotator) return call_real(fd, request, arg);
  if (on_hardware) {
    struct v4l2_buffer *b = arg;
    if (b->type != V4L2_BUF_TYPE_VIDEO_OUTPUT && b->type != V4L2_BUF_TYPE_VIDEO_CAPTURE) return call_real(fd, request, arg);
    return hardware_job(fd, request, b);
  }
  errno = saved;
  return ret;
}
