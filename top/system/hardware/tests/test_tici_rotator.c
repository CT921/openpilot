// tests for ../tici_rotator.c: the transform, raylib's call sequence, passthrough, the hardware's jobs with
// msgq's SIGUSR2 coming in, the fallback to the CPU and the settings, then TOP's later fixes (B-xx), a section each.
// run by test_tici_rotator.py
#include "tici_rotator.c"

#include <assert.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/wait.h>

// a stand-in sde_rotator for the hardware's jobs: real_ioctl points here
static int fake_fd = -1;
static struct {
  int qbuf, dqbuf, other, interrupted, fail;
  int out_queued, cap_queued, cap_index;
  int rotation, refuse_rotation;  // the last V4L2_CID_ROTATE it took; refuses any but 0 and 90 when set
  int querycap_fail;              // QUERYCAPs that fail with EINTR first
  int raise_in_driver;            // raises SIGUSR1 in the next S_CTRL, as a signal landing in the driver's call
} drv;

static int fake_driver(int fd, unsigned long request, ...) {
  va_list ap;
  va_start(ap, request);
  void *arg = va_arg(ap, void *);
  va_end(ap);
  if (fd != fake_fd) {
    errno = ENOTTY;
    return -1;
  }
  struct v4l2_buffer *b = arg;
  switch (request) {
    case VIDIOC_QBUF:
      drv.qbuf++;
      if (b->type == V4L2_BUF_TYPE_VIDEO_OUTPUT) {
        drv.out_queued = 1;
      } else {
        drv.cap_queued = 1;
        drv.cap_index = (int)b->index;
      }
      return 0;
    case VIDIOC_DQBUF:
      drv.dqbuf++;
      if (b->type == V4L2_BUF_TYPE_VIDEO_CAPTURE) {
        if (!drv.out_queued || !drv.cap_queued) {
          errno = EAGAIN;
          return -1;
        }
        // the job takes 4 ms. a signal let through cuts the driver's wait short: the kernel logs
        // "fail dqbuf ... r:-512" and waits again
        struct timespec left = {0, 4000000};
        while (nanosleep(&left, &left) == -1 && errno == EINTR) drv.interrupted++;
        drv.cap_queued = 0;
        b->index = (uint32_t)drv.cap_index;
        b->flags = drv.fail ? V4L2_BUF_FLAG_ERROR : 0;
        return 0;
      }
      if (!drv.out_queued) {
        errno = EAGAIN;
        return -1;
      }
      drv.out_queued = 0;
      b->index = 0;
      b->flags = 0;
      return 0;
    case VIDIOC_STREAMOFF:
      if (*(int *)arg == V4L2_BUF_TYPE_VIDEO_OUTPUT) drv.out_queued = 0;
      else drv.cap_queued = 0;
      return 0;
    case VIDIOC_QUERYCAP:
      if (drv.querycap_fail > 0) {
        drv.querycap_fail--;
        errno = EINTR;
        return -1;
      }
      strcpy((char *)((struct v4l2_capability *)arg)->driver, "sde_rotator");
      return 0;
    case VIDIOC_S_CTRL: {
      struct v4l2_control *c = arg;
      drv.other++;
      if (drv.raise_in_driver) {
        drv.raise_in_driver = 0;
        raise(SIGUSR1);
      }
      if (c->id != V4L2_CID_ROTATE) return 0;
      if (drv.refuse_rotation && c->value != 0 && c->value != 90) {
        errno = EINVAL;
        return -1;
      }
      drv.rotation = c->value;
      return 0;
    }
    default:  // S_FMT, STREAMON, REQBUFS
      drv.other++;
      return 0;
  }
}

// msgq: a SIGUSR2 to the subscriber's thread for every message, with std::signal's handler (SA_RESTART)
static volatile sig_atomic_t usr2_seen;
static volatile int signalling;
static pid_t main_tid;

static void on_usr2(int signal) {
  (void)signal;
  usr2_seen++;
}

static void *publisher(void *unused) {
  (void)unused;
  while (signalling) {
    syscall(SYS_tkill, main_tid, SIGUSR2);
    usleep(100);
  }
  return NULL;
}

static int make_buffer(size_t size, uint8_t **map) {
  int fd = memfd_create("buf", 0);
  assert(fd >= 0 && ftruncate(fd, (off_t)size) == 0);
  *map = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
  assert(*map != MAP_FAILED);
  return fd;
}

// the rotator's documented order, pixel by pixel: flip the source, then rotate clockwise
static uint32_t reference(const uint32_t *src, int w, int h, int rotate, int vflip, int hflip, int r, int c) {
  int fr, fc;
  switch (rotate) {
    case 0: fr = r; fc = c; break;
    case 90: fr = h - 1 - c; fc = r; break;
    case 180: fr = h - 1 - r; fc = w - 1 - c; break;
    default: fr = c; fc = w - 1 - r; break;
  }
  int sr = vflip ? h - 1 - fr : fr;
  int sc = hflip ? w - 1 - fc : fc;
  return src[sr * w + sc];
}

static void set_formats(int w, int h, int rotate, int vflip, int hflip, int dest_pad) {
  int quarter = rotate % 180 != 0;
  rot.source = (struct v4l2_pix_format){.width = (uint32_t)w, .height = (uint32_t)h, .pixelformat = 0x34324241,
                                        .bytesperline = (uint32_t)w * 4, .sizeimage = (uint32_t)(w * h * 4)};
  uint32_t dw = (uint32_t)(quarter ? h : w), dh = (uint32_t)(quarter ? w : h);
  rot.dest = (struct v4l2_pix_format){.width = dw, .height = dh, .pixelformat = 0x34324241,
                                      .bytesperline = dw * 4 + (uint32_t)dest_pad, .sizeimage = (dw * 4 + (uint32_t)dest_pad) * dh};
  rot.have_source = rot.have_dest = 1;
  rot.rotate = rotate;
  rot.vflip = vflip;
  rot.hflip = hflip;
}

static int qbuf(int fd, int type, int index, int buffer_fd, size_t length) {
  struct v4l2_buffer b = {.type = (uint32_t)type, .memory = V4L2_MEMORY_USERPTR, .index = (uint32_t)index,
                          .m.userptr = (unsigned long)buffer_fd, .length = (uint32_t)length, .bytesused = (uint32_t)length};
  return ioctl(fd, VIDIOC_QBUF, &b);
}

static int dqbuf(int fd, int type, struct v4l2_buffer *out) {
  *out = (struct v4l2_buffer){.type = (uint32_t)type, .memory = V4L2_MEMORY_USERPTR};
  return ioctl(fd, VIDIOC_DQBUF, out);
}

// raylib's display_rotate: queue the target and a panel buffer, wait for the capture, then the output.
// 0, or < 0 after restarting the queues as raylib does when a job fails
static int raylib_frame(int fd, int target_fd, size_t target_size, int back, int panel_fd, size_t panel_size) {
  struct v4l2_buffer done;
  int ret = qbuf(fd, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, target_fd, target_size);
  if (!ret) ret = qbuf(fd, V4L2_BUF_TYPE_VIDEO_CAPTURE, back, panel_fd, panel_size);
  if (!ret) ret = dqbuf(fd, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) ? -1 : (done.flags & V4L2_BUF_FLAG_ERROR) ? -2 : 0;
  if (!ret) assert(done.index == (uint32_t)back);
  if (!ret) ret = dqbuf(fd, V4L2_BUF_TYPE_VIDEO_OUTPUT, &done) ? -1 : (done.flags & V4L2_BUF_FLAG_ERROR) ? -2 : 0;
  if (ret) {
    int output = V4L2_BUF_TYPE_VIDEO_OUTPUT, capture = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    ioctl(fd, VIDIOC_STREAMOFF, &output);
    ioctl(fd, VIDIOC_STREAMOFF, &capture);
    ioctl(fd, VIDIOC_STREAMON, &output);
    ioctl(fd, VIDIOC_STREAMON, &capture);
  }
  return ret;
}

// 90 + vflip of the bottom-up target: the panel's row r, column c is the target's row c, column r
static void check_transpose(const uint8_t *panel) {
  for (int r = 0; r < 2160; r += 7) {
    for (int c = 0; c < 1080; c += 5) {
      uint32_t got;
      memcpy(&got, panel + (size_t)r * rot.dest.bytesperline + (size_t)c * 4, 4);
      assert(got == (uint32_t)(c * 2160 + r));
    }
  }
}

static void fill(uint8_t *map, size_t size, uint32_t first) {
  for (size_t i = 0; i < size / 4; i++) ((uint32_t *)map)[i] = first + (uint32_t)i;
}

// a CPU job from src to dst: 0, or the error flag
static int cpu_job(int rotator, int src_fd, size_t src_size, int dst_fd, size_t dst_size) {
  struct v4l2_buffer done;
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, src_fd, src_size) == 0);
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, 0, dst_fd, dst_size) == 0);
  assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) == 0);
  int error = (done.flags & V4L2_BUF_FLAG_ERROR) != 0;
  assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, &done) == 0);
  return error;
}

// whether dst is src turned as the rotator would (rotation, vflip, hflip of rot.*, extra_rotation added)
static int turned(const uint8_t *src, const uint8_t *dst) {
  int w = (int)rot.source.width, h = (int)rot.source.height, rotate = (rot.rotate + extra_rotation) % 360;
  for (uint32_t r = 0; r < rot.dest.height; r++) {
    for (uint32_t c = 0; c < rot.dest.width; c++) {
      uint32_t got;
      memcpy(&got, dst + r * rot.dest.bytesperline + c * 4, 4);
      if (got != reference((const uint32_t *)src, w, h, rotate, rot.vflip, rot.hflip, (int)r, (int)c)) return 0;
    }
  }
  return 1;
}

// runs fn in a child that's killed after 2 s: 1 if it returned 0, 0 if it failed or hung (a deadlock)
static int in_child(int (*fn)(int), int rotator) {
  pid_t pid = fork();
  assert(pid >= 0);
  if (pid == 0) {
    alarm(2);
    _exit(fn(rotator));
  }
  int status;
  assert(waitpid(pid, &status, 0) == pid);
  return WIFEXITED(status) && WEXITSTATUS(status) == 0;
}

// another thread holds the lock as the process forks
static volatile int holding, release_lock;
static void *hold_lock(void *unused) {
  (void)unused;
  shim_lock();
  holding = 1;
  while (!release_lock) usleep(1000);
  shim_unlock();
  return NULL;
}

static int ioctl_in_child(int rotator) {
  struct v4l2_control vflip = {.id = V4L2_CID_VFLIP, .value = 1};
  return ioctl(rotator, VIDIOC_S_CTRL, &vflip) == 0 ? 0 : 1;
}

// a signal handler's ioctl on the thread that holds the lock (the driver's call is interrupted)
static int handler_rotator = -1;
static volatile int handler_ret = -1;
static void on_usr1(int signal) {
  (void)signal;
  struct v4l2_control hflip = {.id = V4L2_CID_HFLIP, .value = 0};
  handler_ret = ioctl(handler_rotator, VIDIOC_S_CTRL, &hflip);
}

static int ioctl_from_handler(int rotator) {
  handler_rotator = rotator;
  signal(SIGUSR1, on_usr1);
  drv.raise_in_driver = 1;
  struct v4l2_control vflip = {.id = V4L2_CID_VFLIP, .value = 1};
  return ioctl(rotator, VIDIOC_S_CTRL, &vflip) == 0 && handler_ret == 0 ? 0 : 1;
}

// a message while stderr is a full pipe (nobody reading): it was written holding the lock
static int failing_job_rotator = -1;
static void *failing_job(void *unused) {
  (void)unused;
  uint8_t *src, *dst;
  int src_fd = make_buffer(4096, &src), dst_fd = make_buffer(rot.dest.sizeimage, &dst);
  cpu_job(failing_job_rotator, src_fd, 4096, dst_fd, rot.dest.sizeimage);  // too small: a job error, a message
  return NULL;
}

static double now_ms(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (double)t.tv_sec * 1e3 + (double)t.tv_nsec / 1e6;
}

static int message_while_stderr_full(int rotator) {
  int p[2];
  if (pipe(p)) return 1;
  fcntl(p[1], F_SETFL, O_NONBLOCK);
  char block[4096] = {0};
  while (write(p[1], block, sizeof(block)) > 0) {}
  fcntl(p[1], F_SETFL, 0);
  dup2(p[1], STDERR_FILENO);

  rot.warned = 0;
  failing_job_rotator = rotator;
  pthread_t job;
  pthread_create(&job, NULL, failing_job, NULL);
  usleep(100000);  // its message is blocked in the write by now

  double t0 = now_ms();
  struct v4l2_control vflip = {.id = V4L2_CID_VFLIP, .value = 1};
  int ret = ioctl(rotator, VIDIOC_S_CTRL, &vflip);
  double took = now_ms() - t0;

  while (read(p[0], block, sizeof(block)) == (ssize_t)sizeof(block)) {}  // the reader comes back
  pthread_join(job, NULL);
  return ret == 0 && took < 50. ? 0 : 1;
}

int main(void) {
  // the transform tests below are the CPU's jobs
  mode = MODE_CPU;
  cpu_jobs = 1;

  // a stand-in rotator: a character device whose number is the rotator's
  int rotator = open("/dev/null", O_RDWR);
  struct stat st;
  assert(rotator >= 0 && fstat(rotator, &st) == 0);
  rot.rotator = st.st_rdev;
  rot.rotator_known = 1;

  // every transform, at sizes that leave partial tiles, and a padded destination
  int sizes[][2] = {{37, 23}, {64, 32}, {70, 33}};
  for (size_t s = 0; s < sizeof(sizes) / sizeof(sizes[0]); s++) {
    int w = sizes[s][0], h = sizes[s][1];
    for (int rotate = 0; rotate < 360; rotate += 90) {
      for (int flips = 0; flips < 4; flips++) {
        int vflip = flips & 1, hflip = flips >> 1, pad = (flips == 3) ? 64 : 0;
        set_formats(w, h, rotate, vflip, hflip, pad);
        uint8_t *src, *dst;
        size_t src_size = (size_t)w * h * 4, dst_size = rot.dest.sizeimage;
        int src_fd = make_buffer(src_size, &src), dst_fd = make_buffer(dst_size, &dst);
        for (int i = 0; i < w * h; i++) ((uint32_t *)src)[i] = 0x10000000u + (uint32_t)i;
        forget_mappings();
        forget_queues();

        assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, src_fd, src_size) == 0);
        assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, 1, dst_fd, dst_size) == 0);
        struct v4l2_buffer done;
        assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) == 0);
        assert(done.index == 1 && !(done.flags & V4L2_BUF_FLAG_ERROR));
        assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, &done) == 0 && done.index == 0);

        for (uint32_t r = 0; r < rot.dest.height; r++) {
          for (uint32_t c = 0; c < rot.dest.width; c++) {
            uint32_t got;
            memcpy(&got, dst + r * rot.dest.bytesperline + c * 4, 4);
            uint32_t want = reference((const uint32_t *)src, w, h, rotate, vflip, hflip, (int)r, (int)c);
            if (got != want) {
              fprintf(stderr, "mismatch %dx%d rot %d v %d h %d at (%u, %u): %08x != %08x\n", w, h, rotate, vflip, hflip, r, c, got, want);
              return 1;
            }
          }
        }
        munmap(src, src_size);
        munmap(dst, dst_size);
        close(src_fd);
        close(dst_fd);
      }
    }
  }
  printf("transforms ok\n");

  // raylib's own calls on the comma three's panel: 1080x2160 portrait, landscape target, rotate 90 + vflip
  forget_mappings();
  forget_queues();
  set_formats(2160, 1080, 90, 1, 0, 0);
  uint8_t *target, *panel[2];
  size_t target_size = rot.source.sizeimage, panel_size = rot.dest.sizeimage;
  int target_fd = make_buffer(target_size, &target);
  int panel_fd[2] = {make_buffer(panel_size, &panel[0]), make_buffer(panel_size, &panel[1])};
  for (int i = 0; i < 2160 * 1080; i++) ((uint32_t *)target)[i] = (uint32_t)i;

  // nothing queued yet
  struct v4l2_buffer done;
  assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) == -1 && errno == EAGAIN);

  struct timespec t0, t1;
  int frames = 40, back = 0;
  clock_gettime(CLOCK_MONOTONIC, &t0);
  for (int f = 0; f < frames; f++) {
    assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, target_fd, target_size) == 0);
    assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, back, panel_fd[back], panel_size) == 0);
    assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) == 0);
    assert(done.index == (uint32_t)back && !(done.flags & V4L2_BUF_FLAG_ERROR));
    assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, &done) == 0);
    back ^= 1;
  }
  clock_gettime(CLOCK_MONOTONIC, &t1);
  double ms = ((double)(t1.tv_sec - t0.tv_sec) * 1e3 + (double)(t1.tv_nsec - t0.tv_nsec) / 1e6) / frames;

  check_transpose(panel[0]);
  printf("raylib sequence ok, %.2f ms per 2160x1080 frame on this machine\n", ms);

  // a frame that doesn't fit the formats comes back as an error, which raylib reports
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, target_fd, 4096) == 0);
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, 0, panel_fd[0], panel_size) == 0);
  assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) == 0 && (done.flags & V4L2_BUF_FLAG_ERROR));
  assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, &done) == 0);

  // STREAMOFF (raylib's restart) drops what's queued, and goes on to the driver
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, target_fd, target_size) == 0);
  int type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
  assert(ioctl(rotator, VIDIOC_STREAMOFF, &type) == -1 && errno == ENOTTY);
  assert(dqbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, &done) == -1 && errno == EAGAIN);
  printf("errors and restarts ok\n");

  // anything else goes to the driver: /dev/zero isn't the rotator, and isn't asked twice
  int other = open("/dev/zero", O_RDWR);
  struct v4l2_buffer b = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory = V4L2_MEMORY_USERPTR};
  assert(ioctl(other, VIDIOC_QBUF, &b) == -1 && errno == ENOTTY);
  assert(rot.n_others == 1);
  assert(ioctl(other, VIDIOC_DQBUF, &b) == -1 && errno == ENOTTY);
  assert(rot.n_others == 1);
  int pipefd[2];
  assert(pipe(pipefd) == 0);
  int avail = -1;
  assert(ioctl(pipefd[0], FIONREAD, &avail) == 0 && avail == 0);
  printf("passthrough ok\n");

  // ---- the hardware does the jobs (the default) ----
  real_ioctl = (ioctl_fn)fake_driver;
  fake_fd = rotator;
  unsetenv("TICI_CPU_ROTATOR");
  unsetenv("TICI_HW_ROTATOR");
  read_settings();
  assert(mode == MODE_AUTO && !cpu_jobs);
  forget_mappings();
  forget_queues();
  memset(&drv, 0, sizeof(drv));

  // raylib's setup goes to the driver, and what the CPU would need is kept
  rot.have_source = rot.have_dest = rot.rotate = rot.vflip = rot.hflip = 0;
  struct v4l2_format out_fmt = {.type = V4L2_BUF_TYPE_VIDEO_OUTPUT};
  out_fmt.fmt.pix = (struct v4l2_pix_format){.width = 2160, .height = 1080, .pixelformat = 0x34324241,
                                             .bytesperline = 2160 * 4, .sizeimage = 2160 * 1080 * 4};
  struct v4l2_format cap_fmt = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE};
  cap_fmt.fmt.pix = (struct v4l2_pix_format){.width = 1080, .height = 2160, .pixelformat = 0x34324241,
                                             .bytesperline = 1080 * 4, .sizeimage = 1080 * 2160 * 4};
  struct v4l2_control rotate = {.id = V4L2_CID_ROTATE, .value = 90}, vflip = {.id = V4L2_CID_VFLIP, .value = 1};
  assert(ioctl(rotator, VIDIOC_S_FMT, &out_fmt) == 0 && ioctl(rotator, VIDIOC_S_FMT, &cap_fmt) == 0);
  assert(ioctl(rotator, VIDIOC_S_CTRL, &rotate) == 0 && ioctl(rotator, VIDIOC_S_CTRL, &vflip) == 0);
  assert(drv.other == 4 && rot.have_source && rot.have_dest && rot.rotate == 90 && rot.vflip && !rot.hflip);

  // msgq's SIGUSR2 coming in all along, as on the UI's thread
  main_tid = (pid_t)syscall(SYS_gettid);
  signal(SIGUSR2, on_usr2);
  signalling = 1;
  pthread_t publisher_thread;
  assert(pthread_create(&publisher_thread, NULL, publisher, NULL) == 0);

  // as it was: the driver's wait, with SIGUSR2 let through
  struct v4l2_buffer b1 = {.type = V4L2_BUF_TYPE_VIDEO_OUTPUT, .memory = V4L2_MEMORY_USERPTR};
  struct v4l2_buffer b2 = {.type = V4L2_BUF_TYPE_VIDEO_CAPTURE, .memory = V4L2_MEMORY_USERPTR};
  assert(fake_driver(rotator, VIDIOC_QBUF, &b1) == 0 && fake_driver(rotator, VIDIOC_QBUF, &b2) == 0);
  assert(fake_driver(rotator, VIDIOC_DQBUF, &b2) == 0 && fake_driver(rotator, VIDIOC_DQBUF, &b1) == 0);
  int cut_before = drv.interrupted;
  assert(cut_before > 0);

  memset(&drv, 0, sizeof(drv));
  usr2_seen = 0;
  for (int f = 0; f < 20; f++) assert(raylib_frame(rotator, target_fd, target_size, f & 1, panel_fd[f & 1], panel_size) == 0);
  int seen = usr2_seen;
  signalling = 0;
  pthread_join(publisher_thread, NULL);
  assert(drv.qbuf == 40 && drv.dqbuf == 40 && !cpu_jobs);  // every job on the hardware
  assert(drv.interrupted == 0);                             // no wait cut short, so nothing for the kernel to log
  assert(seen > 0);                                          // and msgq's signals still get there, after each wait
  sigset_t mask;
  pthread_sigmask(SIG_BLOCK, NULL, &mask);
  assert(!sigismember(&mask, SIGUSR2));
  // not the rotator: straight to the driver, mask untouched
  int other_dev = open("/dev/zero", O_RDWR);
  assert(dqbuf(other_dev, V4L2_BUF_TYPE_VIDEO_CAPTURE, &done) == -1 && errno == ENOTTY);
  printf("hardware jobs ok: SIGUSR2 cut one job's wait %d times before, none in 20 frames now (%d delivered after the waits)\n",
         cut_before, seen);

  // ---- a job fails on the hardware: the CPU takes over, raylib loses that one frame ----
  memset(panel[0], 0, panel_size);
  memset(&drv, 0, sizeof(drv));
  drv.fail = 1;
  assert(raylib_frame(rotator, target_fd, target_size, 0, panel_fd[0], panel_size) == -2);
  assert(cpu_jobs && drv.qbuf == 2 && drv.dqbuf == 1);
  for (int f = 0; f < 3; f++) assert(raylib_frame(rotator, target_fd, target_size, 0, panel_fd[0], panel_size) == 0);
  assert(drv.qbuf == 2 && drv.dqbuf == 1);  // the driver no longer gets the jobs
  check_transpose(panel[0]);
  printf("fallback ok\n");

  // ---- the settings ----
  setenv("TICI_HW_ROTATOR", "1", 1);
  read_settings();
  assert(mode == MODE_HW && !cpu_jobs);
  memset(&drv, 0, sizeof(drv));
  drv.fail = 1;
  assert(raylib_frame(rotator, target_fd, target_size, 0, panel_fd[0], panel_size) == -2);
  assert(raylib_frame(rotator, target_fd, target_size, 0, panel_fd[0], panel_size) == -2);
  assert(!cpu_jobs && drv.qbuf == 4);  // hardware only: its failures stay with it

  setenv("TICI_CPU_ROTATOR", "1", 1);  // wins over TICI_HW_ROTATOR
  read_settings();
  assert(mode == MODE_CPU && cpu_jobs);
  memset(panel[1], 0, panel_size);
  memset(&drv, 0, sizeof(drv));
  assert(raylib_frame(rotator, target_fd, target_size, 1, panel_fd[1], panel_size) == 0);
  assert(drv.qbuf == 0 && drv.dqbuf == 0);
  check_transpose(panel[1]);

  unsetenv("TICI_CPU_ROTATOR");
  unsetenv("TICI_HW_ROTATOR");
  setenv("TICI_DISPLAY_ROT180", "1", 1);
  read_settings();
  assert(mode == MODE_AUTO && !cpu_jobs && extra_rotation == 180);
  printf("settings ok\n");

  // ---- TOP (B-79): the extra 180 on the hardware too, it went to the driver as raylib set it ----
  memset(&drv, 0, sizeof(drv));
  assert(ioctl(rotator, VIDIOC_S_CTRL, &rotate) == 0);
  assert(drv.rotation == 270 && rotate.value == 90);  // the driver turns by 270, raylib's control as it set it
  assert(rot.rotate == 90 && rot.hw_turned && !cpu_jobs);
  // the CPU's jobs (a fallback) turn by the same: 90 + 180 with raylib's vflip
  cpu_jobs = 1;
  forget_mappings();
  forget_queues();
  set_formats(64, 32, 90, 1, 0, 0);
  uint8_t *rsrc, *rdst;
  int rsrc_fd = make_buffer(rot.source.sizeimage, &rsrc), rdst_fd = make_buffer(rot.dest.sizeimage, &rdst);
  fill(rsrc, rot.source.sizeimage, 0x20000000u);
  assert(cpu_job(rotator, rsrc_fd, rot.source.sizeimage, rdst_fd, rot.dest.sizeimage) == 0 && turned(rsrc, rdst));
  // a driver that refuses 270: raylib's 90 goes to it, the CPU does the jobs, with the extra 180
  cpu_jobs = 0;
  memset(&drv, 0, sizeof(drv));
  drv.refuse_rotation = 1;
  assert(ioctl(rotator, VIDIOC_S_CTRL, &rotate) == 0 && drv.rotation == 90 && rotate.value == 90);
  assert(cpu_jobs && !rot.hw_turned && rot.rotate == 90);
  // hardware only (TICI_HW_ROTATOR): it stays on the hardware, without the extra 180
  mode = MODE_HW;
  cpu_jobs = 0;
  assert(ioctl(rotator, VIDIOC_S_CTRL, &rotate) == 0 && drv.rotation == 90 && !cpu_jobs);
  // without TICI_DISPLAY_ROT180: as raylib sets it
  unsetenv("TICI_DISPLAY_ROT180");
  read_settings();
  memset(&drv, 0, sizeof(drv));
  assert(ioctl(rotator, VIDIOC_S_CTRL, &rotate) == 0 && drv.rotation == 90 && rot.hw_turned && extra_rotation == 0);
  printf("extra rotation ok\n");

  // ---- TOP (B-80): the buffers' mappings ----
  mode = MODE_CPU;
  cpu_jobs = 1;
  extra_rotation = 0;  // the buffers' contents compared as they are
  forget_mappings();
  forget_queues();
  set_formats(64, 32, 0, 0, 0, 0);
  size_t fsize = rot.source.sizeimage;
  uint8_t *a, *d;
  int a_fd = make_buffer(fsize, &a), d_fd = make_buffer(fsize, &d);
  fill(a, fsize, 0x30000000u);
  assert(cpu_job(rotator, a_fd, fsize, d_fd, fsize) == 0 && memcmp(a, d, fsize) == 0);
  uint8_t *kept = rot.maps[0].map;
  assert(cpu_job(rotator, a_fd, fsize, d_fd, fsize) == 0 && rot.maps[0].map == kept);  // the same buffer: mapped once
  // a closed fd's number comes back for another buffer: the job reads that one, not the old mapping
  munmap(a, fsize);
  close(a_fd);
  uint8_t *nb;
  int nb_fd = make_buffer(fsize, &nb);
  assert(nb_fd == a_fd);
  fill(nb, fsize, 0x40000000u);
  assert(cpu_job(rotator, nb_fd, fsize, d_fd, fsize) == 0 && memcmp(nb, d, fsize) == 0);
  // more buffers than mappings: the source's mapping is never the one dropped for the destination's (the next one
  // in turn was, and the job then read memory no longer mapped)
  uint8_t *dsts[MAX_MAPPINGS + 1];
  int dst_fds[MAX_MAPPINGS + 1];
  for (int i = 0; i <= MAX_MAPPINGS; i++) dst_fds[i] = make_buffer(fsize, &dsts[i]);
  for (int round = 0; round < 3; round++) {
    for (int i = 0; i <= MAX_MAPPINGS; i++) {
      memset(dsts[i], 0, fsize);
      assert(cpu_job(rotator, nb_fd, fsize, dst_fds[i], fsize) == 0 && memcmp(nb, dsts[i], fsize) == 0);
    }
  }
  // a buffer smaller than raylib says: an error, not a SIGBUS on the CPU's writes past its end
  uint8_t *small;
  int small_fd = make_buffer(fsize / 2, &small);
  assert(cpu_job(rotator, nb_fd, fsize, small_fd, fsize) == 1);
  assert(cpu_job(rotator, nb_fd, fsize, d_fd, fsize) == 0);  // and on to the next frame
  forget_mappings();
  printf("buffers ok\n");

  // ---- TOP (B-81): a QUERYCAP that fails (EINTR) isn't kept as "not the rotator" ----
  mode = MODE_CPU;
  cpu_jobs = 1;
  set_formats(64, 32, 0, 0, 0, 0);
  uint8_t *qmap;
  size_t qsize = rot.source.sizeimage;
  int q_fd = make_buffer(qsize, &qmap);
  rot.rotator_known = 0;
  rot.n_others = 0;
  memset(&drv, 0, sizeof(drv));
  drv.querycap_fail = 1;
  forget_queues();
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, q_fd, qsize) == 0 && drv.qbuf == 1);  // to the driver, this once
  assert(!rot.rotator_known && rot.n_others == 0);
  assert(qbuf(rotator, V4L2_BUF_TYPE_VIDEO_OUTPUT, 0, q_fd, qsize) == 0 && drv.qbuf == 1);  // asked again: the rotator
  assert(rot.rotator_known && rot.n_others == 0);
  forget_queues();
  printf("querycap ok\n");

  // ---- TOP (B-86): forks and signals while the lock is held, messages with stderr full ----
  mode = MODE_CPU;
  cpu_jobs = 1;
  pthread_t holder;
  assert(pthread_create(&holder, NULL, hold_lock, NULL) == 0);
  while (!holding) usleep(1000);
  assert(in_child(ioctl_in_child, rotator));  // the child's lock is free
  release_lock = 1;
  pthread_join(holder, NULL);
  assert(in_child(ioctl_from_handler, rotator));
  set_formats(64, 32, 0, 0, 0, 0);
  assert(in_child(message_while_stderr_full, rotator));
  printf("forks and signals ok\n");
  return 0;
}
