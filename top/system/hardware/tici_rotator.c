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
//   TICI_DISPLAY_ROT180=1  turn the picture by another 180 degrees: the rotation raylib sets goes to the driver with
//                          180 more, and the CPU's jobs turn by it too
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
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

static void after_fork(void);

__attribute__((constructor)) static void init(void) {
  real_ioctl = (ioctl_fn)dlsym(RTLD_NEXT, "ioctl");
  read_settings();
  pthread_atfork(NULL, NULL, after_fork);
}

typedef struct {
  int fd;   // the caller's number for the buffer
  int own;  // our dup of it: the same open file as long as fd still names that buffer (TOP, B-80)
  size_t length;
  uint8_t *map;
  unsigned long used;  // when a job last used it: the least recently used one is dropped for a new one
} mapping;

typedef struct {
  int index, fd;
  size_t length;
} queued;

// TOP (B-86): the lock covers what the CPU's jobs and the driver's setup share, CPU jobs included (raylib's one thread
// does them, nothing else waits). It's preloaded into every process: a fork's child starts with it free
// (after_fork), an intercepted ioctl from a signal handler on a thread holding it goes straight to the driver
// (in_shim), and messages are written after letting go of it (a full stderr pipe would hold it)
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
#define THREAD_LOCAL __thread __attribute__((tls_model("initial-exec")))
static THREAD_LOCAL int in_shim;
static THREAD_LOCAL char note_text[320];

// a message to write once the lock is let go
__attribute__((format(printf, 1, 2))) static void note(const char *fmt, ...) {
  va_list ap;
  va_start(ap, fmt);
  vsnprintf(note_text, sizeof(note_text), fmt, ap);
  va_end(ap);
}

static void shim_lock(void) {
  pthread_mutex_lock(&lock);
  in_shim = 1;
}

static void shim_unlock(void) {
  in_shim = 0;
  pthread_mutex_unlock(&lock);
  if (note_text[0]) {
    fprintf(stderr, "%s\n", note_text);
    note_text[0] = 0;
  }
}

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
  // only once. raylib's buffers change only with a new setup, which starts with VIDIOC_REQBUFS. TOP (B-80): each
  // is checked to still be the same buffer before a job uses it: a closed fd's number comes back for the next one
  mapping maps[MAX_MAPPINGS];
  unsigned long jobs;
  int hw_turned;  // the driver took raylib's rotation with extra_rotation added (TOP, B-79)
  int announced, warned, hw_announced;
} rot;

static void drop_mapping(mapping *m) {
  if (m->map) {  // own is ours only with a mapping: an empty slot's may be 0 (zeroed), stdin
    munmap(m->map, m->length);
    close(m->own);
  }
  *m = (mapping){.fd = -1, .own = -1};
}

static void forget_mappings(void) {
  for (int i = 0; i < MAX_MAPPINGS; i++) drop_mapping(&rot.maps[i]);
}

static void forget_queues(void) {
  rot.source_queued = rot.source_done = 0;
  rot.n_capture = 0;
}

// whether fd and own (a dup) are still the same open file. A dup shares the open file's status flags: one turned on own
// shows on fd only when it's the same file. Not by st_ino: the comma three's kernel (4.9) gives every dma-buf the same
// anonymous inode (one each since 5.3). dma-bufs don't use O_NONBLOCK, it's put back right away
static int same_file(int fd, int own) {
  int flags = fcntl(own, F_GETFL);
  if (flags < 0 || fcntl(fd, F_GETFL) != flags) return 0;
  if (fcntl(own, F_SETFL, flags ^ O_NONBLOCK)) return 0;
  int same = fcntl(fd, F_GETFL) == (flags ^ O_NONBLOCK);
  fcntl(own, F_SETFL, flags);
  return same;
}

// the slot of fd's mapping (length bytes at least), mapped now if it isn't: >= 0, or -errno. The new one takes an
// empty slot or the least recently used one, never keep's: the job's source, already mapped (TOP, B-80: the next
// slot in turn was dropped, which could be the source's, and the job then read memory no longer mapped)
static int map_buffer(int fd, size_t length, int keep) {
  for (int i = 0; i < MAX_MAPPINGS; i++) {
    mapping *m = &rot.maps[i];
    if (!m->map || m->fd != fd) continue;
    if (m->length >= length && same_file(fd, m->own)) {
      m->used = rot.jobs;
      return i;
    }
    if (i != keep) drop_mapping(m);  // fd names another buffer now (or a bigger one)
  }

  // TOP (B-80): a mapping past the buffer's end faults (SIGBUS) on the job's first touch there. lseek gives a
  // dma-buf's size (and a memfd's), anything else is left to mmap
  off_t size = lseek(fd, 0, SEEK_END);
  if (size >= 0) {
    lseek(fd, 0, SEEK_SET);
    if ((size_t)size < length) return -EINVAL;
  }
  void *map = mmap(NULL, length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  if (map == MAP_FAILED) return -errno;
  int own = fcntl(fd, F_DUPFD_CLOEXEC, 0);
  if (own < 0) {
    int err = errno;
    munmap(map, length);
    return -err;
  }

  int slot = -1;
  for (int i = 0; i < MAX_MAPPINGS; i++) {
    if (i == keep) continue;
    if (!rot.maps[i].map) {
      slot = i;
      break;
    }
    if (slot < 0 || rot.maps[i].used < rot.maps[slot].used) slot = i;
  }
  drop_mapping(&rot.maps[slot]);
  rot.maps[slot] = (mapping){.fd = fd, .own = own, .length = length, .map = map, .used = rot.jobs};
  return slot;
}

// TOP (B-86): a fork's child has only the thread that forked: the lock another one held, and what it was in the middle
// of, would stay so. The child starts with the lock free and nothing queued; its mappings are left alone (an exec
// drops them, our dups are close-on-exec)
static void after_fork(void) {
  pthread_mutex_init(&lock, NULL);
  in_shim = 0;
  note_text[0] = 0;
  for (int i = 0; i < MAX_MAPPINGS; i++) rot.maps[i] = (mapping){.fd = -1, .own = -1};
  forget_queues();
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
  int ret = call_real(fd, VIDIOC_QUERYCAP, &cap);
  // TOP (B-81): kept as not the rotator only when that's its answer: another driver's name, or no V4L2 at all. A
  // QUERYCAP that failed otherwise (EINTR, EAGAIN) is asked again next time: kept, the shim stayed out of the whole
  // process, the jobs without the CPU to fall back on nor SIGUSR2 held off
  if (ret && errno != ENOTTY && errno != EINVAL) return 0;
  int rotator = ret == 0 && strcmp((const char *)cap.driver, "sde_rotator") == 0;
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

  rot.jobs++;
  int src = map_buffer(rot.source_buffer.fd, rot.source_buffer.length, -1);
  if (src < 0) return src;
  int dst = map_buffer(dest->fd, dest->length, src);
  if (dst < 0) return dst;
  rotate_frame(rot.maps[src].map, rot.maps[dst].map, base, step_r, step_c);

  if (!rot.announced) {
    note("tici_rotator: rotating %ux%u -> %ux%u on the CPU (rotate %d, vflip %d, hflip %d, extra %d)",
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
    note("tici_rotator: can't rotate %ux%u (%u bytes per line) -> %ux%u (%u bytes per line): %s",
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

// TOP (B-79): raylib's rotation goes to the driver with extra_rotation added, so the hardware's jobs turn the picture
// too: only the CPU's did (its transform adds it), the driver got raylib's as it was. A driver that refuses it
// gets raylib's, and the CPU does the jobs (unless TICI_HW_ROTATOR). The CPU's transform keeps raylib's in rot.rotate
static int set_rotation(int fd, struct v4l2_control *c) {
  int asked = c->value, saved;
  c->value = (asked + extra_rotation) % 360;
  int ret = call_real(fd, VIDIOC_S_CTRL, c);
  int turned = ret == 0;
  if (!turned && extra_rotation) {
    saved = errno;
    c->value = asked;
    ret = call_real(fd, VIDIOC_S_CTRL, c);
    if (ret == 0 && mode == MODE_AUTO && !cpu_jobs) {
      cpu_jobs = 1;
      forget_queues();
      note("tici_rotator: the display's rotator refused rotation %d (%s), the CPU rotates by it from now on",
           (asked + extra_rotation) % 360, strerror(saved));
    } else if (ret == 0 && mode == MODE_HW) {
      note("tici_rotator: the display's rotator refused rotation %d (%s): not turned by another %d",
           (asked + extra_rotation) % 360, strerror(saved), extra_rotation);
    }
  }
  saved = errno;
  c->value = asked;  // the caller's control as it set it
  if (ret == 0) {
    rot.rotate = asked;
    rot.hw_turned = turned;
  }
  errno = saved;
  return ret;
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
      struct v4l2_control *c = arg;
      if (c->id == V4L2_CID_ROTATE) return set_rotation(fd, c);
      int ret = call_real(fd, request, arg);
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

  shim_lock();
  if (failed && mode == MODE_AUTO && !cpu_jobs) {
    cpu_jobs = 1;
    forget_queues();
    note("tici_rotator: the display's rotator failed a job (%s), the CPU rotates from now on", ret ? strerror(saved) : "error flag");
  } else if (!failed && !ret && request == VIDIOC_DQBUF && b->type == V4L2_BUF_TYPE_VIDEO_CAPTURE && !rot.hw_announced) {
    note("tici_rotator: the display's rotator turns the frames (%s, extra %d)", mode_name(), rot.hw_turned ? extra_rotation : 0);
    rot.hw_announced = 1;
  }
  shim_unlock();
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
  // TOP (B-86): from a signal handler on a thread that holds the lock: straight to the driver, not a deadlock
  if (in_shim) return call_real(fd, request, arg);

  int job = request == VIDIOC_QBUF || request == VIDIOC_DQBUF;
  shim_lock();
  int rotator = is_rotator(fd);
  int on_hardware = rotator && job && !cpu_jobs;
  // the CPU's jobs, and the formats, controls and queue resets either way (the driver takes those too)
  int ret = rotator && !on_hardware ? rotator_ioctl(fd, request, arg) : 0;
  int saved = errno;
  shim_unlock();
  if (!rotator) return call_real(fd, request, arg);
  if (on_hardware) {
    struct v4l2_buffer *b = arg;
    if (b->type != V4L2_BUF_TYPE_VIDEO_OUTPUT && b->type != V4L2_BUF_TYPE_VIDEO_CAPTURE) return call_real(fd, request, arg);
    return hardware_job(fd, request, b);
  }
  errno = saved;
  return ret;
}
