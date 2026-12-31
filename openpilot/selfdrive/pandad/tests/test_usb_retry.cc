// TOP (B-51): how pandad's USB transfers are tried again (usb_retry.h), on a simulated clock
#include <algorithm>
#include <atomic>
#include <functional>
#include <vector>

#include "common/tests/native_test.h"
#include "selfdrive/pandad/usb_retry.h"

using usb_retry::Kind;
using usb_retry::Try;

struct FakeLock {
  bool held = false;
  void lock() { CHECK(!held); held = true; }
  void unlock() { held = false; }
};

struct Sim {
  double t = 0.;
  FakeLock lock;
  usb_retry::Link link{0.};
  std::atomic<bool> connected = true;
  int tries = 0;
  int pauses = 0;
  double longest_hold = 0.;

  // one try that waits wait_ms under the lock and ends as result
  Try attempt(double wait_ms, Try result) {
    CHECK(lock.held);
    tries += 1;
    t += wait_ms;
    longest_hold = std::max(longest_hold, wait_ms);
    return result;
  }

  template <typename TryOnce>
  Try call(int max_tries, TryOnce try_once, Kind kind = Kind::control) {
    return usb_retry::transfer(lock, link, connected, kind, max_tries, try_once, [this]() { return t; }, [this](int ms) {
      CHECK(!lock.held);  // the other thread's transfers go on meanwhile
      pauses += 1;
      t += ms;
      if (between) {
        auto other = between;
        between = nullptr;  // not between its own tries
        other();
        between = other;
      }
    });
  }
  std::function<void()> between;  // the other thread, while a call pauses

  // a hung device: every try waits its whole timeout
  Try hung(unsigned int timeout, int max_tries) {
    return call(max_tries, [&]() { return attempt(timeout, Try::failed); });
  }
  Try hung_quick() { return hung(usb_retry::QUICK_TIMEOUT_MS, usb_retry::QUICK_TRIES); }
  Try hung_read() { return call(usb_retry::QUICK_TRIES, [&]() { return attempt(usb_retry::BULK_READ_TIMEOUT_MS, Try::missed); }, Kind::bulk); }
  // CAN read or sent
  Try can(Try result = Try::ok) { return call(usb_retry::QUICK_TRIES, [&]() { return attempt(1, result); }, Kind::bulk); }
  Try quick() { return call(usb_retry::QUICK_TRIES, [&]() { return attempt(1, Try::ok); }); }
};

void test_requests() {
  for (int request : {0xb0, 0xb1, 0xb2, 0xb6, 0xc2, 0xd2, 0xf3}) {
    CHECK(usb_retry::quick_request(request));
  }
  // setting the safety mode, the CAN speed, loopback (they init the CAN buses), the alternative experience
  for (int request : {0xdc, 0xde, 0xe5, 0xdf, 0xc0, 0xc1, 0xd3}) {
    CHECK(!usb_retry::quick_request(request));
  }
  CHECK(usb_retry::try_timeout(0, 50) == 50);  // libusb's 0 is forever
  CHECK(usb_retry::try_timeout(5, 50) == 5);
  CHECK(usb_retry::try_timeout(60000, 50) == usb_retry::MAX_TIMEOUT_MS);
}

void test_quick_request_on_a_hung_device() {
  // the main loop's heartbeat or health: 3 tries of 50 ms, the lock let go between. It held it up to 10 tries of 1 s
  Sim sim;
  CHECK(sim.hung_quick() == Try::failed);
  CHECK(sim.tries == 3 && sim.pauses == 2 && sim.t == 3 * 50 + 1 + 2);
  CHECK(sim.longest_hold == usb_retry::QUICK_TIMEOUT_MS && sim.connected);
}

void test_hung_device_lost_within_a_second() {
  // the main loop at 100 Hz: CAN read and the panda's log every cycle, health, CAN health and heartbeat at 10 Hz
  Sim sim;
  int frame = 0;
  while (sim.connected && sim.t < 10000.) {
    const double start = sim.t;
    sim.hung_read();
    sim.hung_quick();
    if (frame % 10 == 0) {
      for (int i = 0; i < 5 && sim.connected; i++) {
        sim.hung_quick();
      }
    }
    sim.t = std::max(sim.t, start + 10.);
    frame += 1;
  }
  CHECK(!sim.connected);
  CHECK(sim.t >= usb_retry::LOST_AFTER_MS && sim.t < usb_retry::LOST_AFTER_MS + 1000.);
  CHECK(sim.longest_hold <= usb_retry::QUICK_TIMEOUT_MS);
}

void test_setup_request_on_a_hung_device() {
  // setting the safety mode: tries of 1 s, lost at the 3rd (it was 10, about 10 s)
  Sim sim;
  CHECK(sim.hung(usb_retry::SETUP_TIMEOUT_MS, usb_retry::TRIES) == Try::lost);
  CHECK(sim.tries == 3 && sim.t == 3 * 1000 + 1 + 2 && !sim.connected);
}

void test_control_requests_hung_with_can_going_through() {
  // the panda's control endpoint hangs, its CAN goes on: every CAN read started the count again, and it was never lost
  Sim sim;
  sim.quick();
  const double start = sim.t;
  while (sim.connected && sim.t < start + 10000.) {
    CHECK(sim.can() == Try::ok);
    sim.hung_quick();
  }
  CHECK(!sim.connected);
  CHECK(sim.t - start >= usb_retry::LOST_AFTER_MS && sim.t - start < usb_retry::LOST_AFTER_MS + 200.);
}

void test_setup_request_hung_with_the_rest_going_through() {
  // the safety mode's request hangs, the other thread's CAN and health go through between its tries: lost at its 3rd
  // try too, not after 10 tries of 1 s with the lock
  for (bool control : {false, true}) {
    Sim sim;
    sim.between = [&]() {
      CHECK(sim.can() == Try::ok);
      if (control) CHECK(sim.quick() == Try::ok);
    };
    CHECK(sim.hung(usb_retry::SETUP_TIMEOUT_MS, usb_retry::TRIES) == Try::lost);
    CHECK(!sim.connected && sim.t > 3 * 1000 && sim.t < 3 * 1000 + 20);
  }
}

void test_can_errors_with_control_requests_going_through() {
  // the other way: CAN errors at once, the control requests fine. As before, not lost by it (a bus error, the panda's own)
  Sim sim;
  while (sim.t < 10 * usb_retry::LOST_AFTER_MS) {
    sim.call(usb_retry::TRIES, [&]() { return sim.attempt(0.1, Try::failed); }, Kind::bulk);
    CHECK(sim.quick() == Try::ok);
  }
  CHECK(sim.connected);
}

void test_a_slow_start_is_no_loss() {
  // a request that fails twice and then goes through, over a second: the device stays
  Sim sim;
  int i = 0;
  CHECK(sim.call(usb_retry::TRIES, [&]() { return sim.attempt(1000, ++i < 3 ? Try::failed : Try::ok); }) == Try::ok);
  CHECK(sim.connected && sim.tries == 3);
}

void test_errors_between_good_transfers() {
  // a burst of errors with good transfers between doesn't end pandad
  Sim sim;
  for (int i = 0; i < 1000; i++) {
    sim.hung_quick();
    sim.call(1, [&]() { return sim.attempt(1, Try::ok); });
  }
  CHECK(sim.connected && sim.t > 10 * usb_retry::LOST_AFTER_MS);
}

void test_a_few_errors_quickly() {
  // the old way, 10 failed tries in a row lost the device even within a few ms. Now it takes a second with nothing through
  Sim sim;
  sim.call(1, [&]() { return sim.attempt(1, Try::ok); });
  for (int i = 0; i < 3; i++) {  // 30 failed tries in a row, under a second with their pauses
    sim.call(usb_retry::TRIES, [&]() { return sim.attempt(0.1, Try::failed); });
  }
  CHECK(sim.tries == 1 + 30 && sim.connected && sim.t < usb_retry::LOST_AFTER_MS);
}

void test_full_can_tx_buffer() {
  // the panda NAKs while its CAN TX buffer is full: dropped, not tried again, not counted
  Sim sim;
  for (int i = 0; i < 1000; i++) {
    CHECK(sim.call(usb_retry::TRIES, [&]() { return sim.attempt(5, Try::busy); }) == Try::busy);
  }
  CHECK(sim.tries == 1000 && sim.pauses == 0 && sim.connected);
}

void test_read_without_answer() {
  // a CAN read the panda didn't answer: one try (the next cycle reads again), counted
  Sim sim;
  CHECK(sim.hung_read() == Try::missed && sim.tries == 1 && sim.pauses == 0);
}

void test_short_writes() {
  // the rest of a short write goes on without a pause, and the device answered
  Sim sim;
  std::vector<Try> results = {Try::more, Try::more, Try::ok};
  size_t i = 0;
  CHECK(sim.call(usb_retry::TRIES, [&]() { return sim.attempt(1, results[i++]); }) == Try::ok);
  CHECK(sim.tries == 3 && sim.pauses == 0);
  // one that takes over a second, with a burst of errors at its end: counted from its last part that went through
  Sim slow;
  results = {Try::more, Try::more, Try::failed, Try::failed, Try::failed, Try::ok};
  i = 0;
  CHECK(slow.call(usb_retry::TRIES, [&]() {
    const Try result = results[i++];
    return slow.attempt(result == Try::more ? 600 : 1, result);
  }, Kind::bulk) == Try::ok);
  CHECK(slow.connected);
}

void test_device_gone() {
  // LIBUSB_ERROR_NO_DEVICE clears connected in the try: no more tries
  Sim sim;
  CHECK(sim.call(usb_retry::TRIES, [&]() { sim.connected = false; return sim.attempt(1, Try::failed); }) == Try::failed);
  CHECK(sim.tries == 1 && sim.pauses == 0);
  sim.call(usb_retry::TRIES, [&]() { return sim.attempt(1, Try::ok); });
  CHECK(sim.tries == 1);  // not connected: no try
}

int main() {
  return run_native_test([] {
    test_requests();
    test_quick_request_on_a_hung_device();
    test_hung_device_lost_within_a_second();
    test_setup_request_on_a_hung_device();
    test_control_requests_hung_with_can_going_through();
    test_setup_request_hung_with_the_rest_going_through();
    test_can_errors_with_control_requests_going_through();
    test_a_slow_start_is_no_loss();
    test_errors_between_good_transfers();
    test_a_few_errors_quickly();
    test_full_can_tx_buffer();
    test_read_without_answer();
    test_short_writes();
    test_device_gone();
  });
}
