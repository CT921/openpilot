#pragma once

// TOP (B-51): how pandad's USB transfers (the comma three's "dos" panda) are tried again, apart from libusb so it's
// tested. Each try holds hw_lock only while it runs: between tries the other thread's transfers go on (sendcan's
// CAN while the main loop's heartbeat fails, and the other way). A try waits a bounded time, short for what the main
// loop sends every cycle, and the device counts as lost once nothing has gone through for a while: pandad ends and
// manager restarts it to reconnect. All tries of a call used to hold the lock, up to 10 tries of 1 s: a hung device
// stopped CAN, pandaStates and the heartbeat for about 10 s.

#include <algorithm>
#include <atomic>
#include <cstdint>
#include <mutex>

namespace usb_retry {

// what the main loop sends every cycle and the panda answers at once: IR and fan power, fan rpm, its log, CAN health,
// health, heartbeat. Others can take longer (setting the safety mode, the CAN speed or loopback inits the CAN buses)
inline bool quick_request(uint8_t request) {
  switch (request) {
    case 0xb0: case 0xb1: case 0xb2: case 0xb6: case 0xc2: case 0xd2: case 0xf3:
      return true;
    default:
      return false;
  }
}

constexpr unsigned int QUICK_TIMEOUT_MS = 50;      // a quick request's try (answered within a few ms)
constexpr unsigned int SETUP_TIMEOUT_MS = 1000;    // another request's try
constexpr unsigned int BULK_READ_TIMEOUT_MS = 20;  // an empty read is answered at once too (a zero length packet)
constexpr unsigned int MAX_TIMEOUT_MS = 1000;      // a caller's own timeout at most (0 is forever in libusb)
constexpr int QUICK_TRIES = 3;                     // a quick request's tries: the next cycle sends it again
constexpr int TRIES = 10;

// a try's timeout: the caller's, at most MAX_TIMEOUT_MS, else the one for this kind of transfer
inline unsigned int try_timeout(unsigned int timeout, unsigned int fallback) {
  return (timeout == 0) ? fallback : std::min(timeout, MAX_TIMEOUT_MS);
}

// the pause after a call's 1st, 2nd ... failed try: 1, 2, 4 ... 64 ms, without the lock
inline int pause_ms(int failed_tries) {
  return 1 << std::clamp(failed_tries - 1, 0, 6);
}

// the device is lost after LOST_AFTER_FAILURES failed tries in a row, whichever transfers and threads, with nothing
// through for LOST_AFTER_MS. A burst of errors between good transfers doesn't end pandad
constexpr int LOST_AFTER_FAILURES = 3;
constexpr double LOST_AFTER_MS = 1000.;

// TOP: also when the control requests alone fail that long: health, the heartbeat and the safety mode go by them. CAN
// (bulk) going through started the count again every cycle, so a panda whose control endpoint hung was never lost: the
// main loop went on without a heartbeat, and a setup request's 10 tries of 1 s held it up for about 10 s
enum class Kind { control, bulk };

class Link {
public:
  explicit Link(double now_ms) : any(now_ms), control(now_ms) {}

  void ok(double now_ms, Kind kind) {
    any.ok(now_ms);
    if (kind == Kind::control) control.ok(now_ms);
  }

  // a failed try: true once the device counts as lost
  bool failed(double now_ms, Kind kind) {
    const bool lost = any.failed(now_ms);
    return (kind == Kind::control && control.failed(now_ms)) || lost;
  }

private:
  struct Count {
    explicit Count(double now_ms) : last_ok_ms(now_ms) {}
    void ok(double now_ms) {
      failures = 0;
      last_ok_ms = now_ms;
    }
    bool failed(double now_ms) {
      return ++failures >= LOST_AFTER_FAILURES && now_ms - last_ok_ms >= LOST_AFTER_MS;
    }
    std::atomic<int> failures = 0;
    std::atomic<double> last_ok_ms;
  };
  Count any, control;
};

enum class Try {
  ok,      // went through: the call is done
  more,    // the device took part of it (a short write): go on with the rest
  busy,    // the device answered but has no room (a full CAN TX buffer NAKs): stop, the messages are dropped
  missed,  // no answer, counted, not tried again in this call (a read, the next cycle reads again)
  failed,  // counted and tried again
  lost,    // returned by transfer(): the device counts as lost, connected is false
};

// runs try_once() under the lock until the call is done, its tries are used up or the device is lost (or gone:
// try_once clears connected on LIBUSB_ERROR_NO_DEVICE), pausing between failed tries without the lock. TOP: one call
// that fails as long by itself is lost too: a setup request, with the other thread's requests going through between its tries
template <typename Mutex, typename TryOnce, typename Now, typename Sleep>
Try transfer(Mutex &lock, Link &link, std::atomic<bool> &connected, Kind kind, int max_tries, TryOnce try_once, Now now_ms, Sleep sleep_ms) {
  Try result = Try::failed;
  int failed_tries = 0;
  double last_ok_ms = now_ms();
  while (connected) {
    {
      std::lock_guard<Mutex> lk(lock);
      result = try_once();
    }

    if (result == Try::ok || result == Try::more) {
      last_ok_ms = now_ms();
      link.ok(last_ok_ms, kind);
      if (result == Try::ok) break;
      continue;
    }
    if (result == Try::busy) break;

    failed_tries += 1;
    const double now = now_ms();
    const bool lost = link.failed(now, kind);
    if (lost || (failed_tries >= LOST_AFTER_FAILURES && now - last_ok_ms >= LOST_AFTER_MS)) {
      connected = false;
      return Try::lost;
    }
    if (result == Try::missed || failed_tries >= max_tries || !connected) break;
    sleep_ms(pause_ms(failed_tries));
  }
  return result;
}

}  // namespace usb_retry
