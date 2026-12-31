// TOP: the comma three's voltage comes from its INA231 (ina231.h)
#include <filesystem>
#include <fstream>
#include <string>

#include <unistd.h>

#include "common/tests/native_test.h"
#include "selfdrive/pandad/ina231.h"

namespace fs = std::filesystem;
using ina231::Ina231;

struct Hwmon {
  fs::path root;
  explicit Hwmon(const std::string &name) : root(fs::temp_directory_path() / ("test_ina231_" + name + std::to_string(getpid()))) {
    fs::remove_all(root);
    fs::create_directories(root);
  }
  ~Hwmon() { fs::remove_all(root); }
  void write(const std::string &file, const std::string &text) const {
    fs::create_directories((root / file).parent_path());
    std::ofstream(root / file) << text << "\n";
  }
};

static void test_reads_the_ina231_whatever_its_number() {
  Hwmon hwmon("reads");
  hwmon.write("hwmon0/name", "battery");
  hwmon.write("hwmon0/in1_input", "3900");
  hwmon.write("hwmon3/name", "ina231");
  hwmon.write("hwmon3/in1_input", "12450");
  hwmon.write("hwmon3/curr1_input", "610");

  Ina231 device(hwmon.root);
  auto r = device.read();
  CHECK(r && r->voltage_mV == 12450 && r->current_mA == 610);
  hwmon.write("hwmon3/in1_input", "11790");
  hwmon.write("hwmon3/curr1_input", "-2");
  r = device.read();
  CHECK(r && r->voltage_mV == 11790 && r->current_mA == 0);
}

static void test_no_voltage_is_no_reading() {
  // 0 would shut the device down offroad, as an empty car battery
  Hwmon hwmon("none");
  hwmon.write("hwmon1/name", "ina231");
  Ina231 device(hwmon.root);
  CHECK(!device.read());  // in1_input missing
  for (const char *text : {"0", "", "x", "-5", "28001", "99999999999"}) {
    hwmon.write("hwmon1/in1_input", text);
    CHECK(!device.read());
  }
  hwmon.write("hwmon1/in1_input", "12000");
  auto r = device.read();
  CHECK(r && r->voltage_mV == 12000 && r->current_mA == 0);  // curr1_input missing
}

static void test_found_again() {
  // probed again, under another number: there the next time it's read
  Hwmon hwmon("again");
  hwmon.write("hwmon1/name", "ina231");
  hwmon.write("hwmon1/in1_input", "12000");
  Ina231 device(hwmon.root);
  CHECK(device.read()->voltage_mV == 12000);
  fs::remove_all(hwmon.root / "hwmon1");
  hwmon.write("hwmon1/name", "battery");
  hwmon.write("hwmon4/name", "ina231");
  hwmon.write("hwmon4/in1_input", "12100");
  auto r = device.read();
  CHECK(r && r->voltage_mV == 12100);

  // it doesn't answer for a while: read as soon as it does
  hwmon.write("hwmon4/in1_input", "");
  for (int i = 0; i < 3; i++) CHECK(!device.read());
  hwmon.write("hwmon4/in1_input", "12200");
  r = device.read();
  CHECK(r && r->voltage_mV == 12200);

  // gone, and back later
  fs::remove_all(hwmon.root / "hwmon4");
  CHECK(!device.read());
  hwmon.write("hwmon2/name", "ina231");
  hwmon.write("hwmon2/in1_input", "12300");
  bool found = false;
  for (int i = 0; i < Ina231::RESCAN && !found; i++) found = device.read().has_value();
  CHECK(found);
}

static void test_without_an_ina231() {
  CHECK(!Ina231("/nonexistent").read());

  Hwmon hwmon("without");
  hwmon.write("hwmon0/name", "battery");
  hwmon.write("hwmon0/in1_input", "3900");
  Ina231 device(hwmon.root);
  CHECK(!device.read());
  // probed later
  hwmon.write("hwmon1/name", "ina231");
  hwmon.write("hwmon1/in1_input", "12000");
  for (int i = 1; i < Ina231::RESCAN; i++) CHECK(!device.read());
  CHECK(device.read().has_value());
}

int main() {
  return run_native_test([] {
    test_reads_the_ina231_whatever_its_number();
    test_no_voltage_is_no_reading();
    test_found_again();
    test_without_an_ina231();
  });
}
