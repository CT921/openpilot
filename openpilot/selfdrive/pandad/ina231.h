#pragma once

// TOP: the car's voltage and the device's current from the INA231 on the device's input, for the comma three: its panda
// (dos) can't measure the voltage (sunnypilot: it reads low), and hardwared shuts the device down offroad on a low one.
// openpilot read it for every device before the panda's.

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <optional>
#include <string>
#include <system_error>
#include <utility>

namespace ina231 {

struct Reading {
  int voltage_mV;
  int current_mA;
};

class Ina231 {
public:
  explicit Ina231(std::string hwmon_path = "/sys/class/hwmon") : hwmon(std::move(hwmon_path)) {}

  // nullopt without an INA231, or when it doesn't give a voltage it can measure: 0 would pass for an empty car battery,
  // and one that's too high for a full one
  std::optional<Reading> read() {
    // hwmon numbering depends on probe order. Without one, looked for again every RESCAN reads
    if (dir.empty() && reads++ % RESCAN == 0) find();
    auto voltage = number("in1_input");
    if (!voltage && !dir.empty()) {
      // it can't be read any more: maybe it has another number (probed again)
      find();
      voltage = number("in1_input");
    }
    if (!voltage || *voltage <= 0 || *voltage > MAX_VOLTAGE_MV) return std::nullopt;
    return Reading{*voltage, std::max(number("curr1_input").value_or(0), 0)};
  }

  static constexpr int RESCAN = 20;  // 10 s at peripheralState's 2 Hz
  static constexpr int MAX_VOLTAGE_MV = 28000;  // what an INA231 measures up to

private:
  void find() {
    dir.clear();
    std::error_code ec;
    for (std::filesystem::directory_iterator it(hwmon, ec), end; !ec && it != end; it.increment(ec)) {
      std::string name;
      std::ifstream(it->path() / "name") >> name;
      if (name == "ina231") {
        dir = it->path();
        return;
      }
    }
  }

  std::optional<int> number(const char *file) const {
    if (dir.empty()) return std::nullopt;
    int value = 0;
    std::ifstream f(dir / file);
    return (f >> value) ? std::optional<int>(value) : std::nullopt;
  }

  std::string hwmon;
  std::filesystem::path dir;
  int reads = 0;
};

}  // namespace ina231
