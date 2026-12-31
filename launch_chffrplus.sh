#!/usr/bin/env bash

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null && pwd )"

source "$DIR/launch_env.sh"

# TOP: AGNOS changes, up or down. Every main-* branch carries these, so a device installed from the AGNOS setup screen
# boots whichever branch it gets, from whatever AGNOS it's on: a comma three, or a 3X/four coming from a newer AGNOS
# (another fork, or a newer official release).

# Flash this branch's AGNOS without a screen, then boot it, when no updater has (agnos_update).
# Same download, flash, verify and swap as the updater (agnos.py --swap), up or down; the boot logo stays up for the
# few minutes it takes. A try that fails is tried again, as the updater's Retry would (e.g. a download started right
# after boot, before WiFi is up). A partition already flashed isn't flashed again (verify_partition), but one that
# failed is downloaded again, so the wait between tries doubles: not a ~1 GB download every 10 s, over cellular too,
# while something is broken. After AGNOS_FLASH_TRIES failed tries it gives up until the next boot and openpilot starts
# on the AGNOS the device has: the flash writes the other slot and only swaps once it's verified, so the running one is
# untouched. It used to try forever, behind the boot logo, until reflashed over USB. Each try flashes once (agnos.py
# --flash-tries 1, its own retries would multiply these), and within it a partition's download is tried up to 10 times,
# 10 s apart (agnos.py's flash_agnos_update, as upstream). So at worst, behind the boot logo: with no network, about 60
# download tries and 6 x 100 + 10+20+40+80+160 = 910 s of waits (each try's own connection timeouts on top); with
# downloads that work but don't verify, 6 downloads of the partitions (~1 GB each time for a whole AGNOS).

# TOP: a reboot while the Wi-Fi chip starts, some 8 s after the kernel did, leaves it stuck: it keeps its power through
# the reboot, and there's no Wi-Fi from then on until the device is unplugged. A switch to a branch with another AGNOS
# reboots right about then. AGNOS waits for it itself from 21 on (agnos-builder #806, 15 s), not 20.8 and older ones,
# whose Wi-Fi may start later: up to 30 s after the kernel, less where it's up already or a flash came first
function wait_wifi_start {
  while [ ! -e /sys/class/net/wlan0 ] && [ "$(cut -d. -f1 /proc/uptime)" -lt 30 ]; do
    sleep 0.1
  done
}

# Reboot into the AGNOS just flashed, or verified: its slot is the boot slot now. TOP (B-74): a reboot that fails is
# tried twice more; still failing, openpilot starts on the AGNOS this boot has, and the next boot is on the new one. It
# used to wait for good behind the boot logo (after a flash), or flash the whole AGNOS again (after --verify)
function agnos_reboot {
  local i
  wait_wifi_start
  for i in 1 2 3; do
    if sudo reboot; then
      while true; do sleep 60; done  # going down
    fi
    echo "reboot into AGNOS $AGNOS_VERSION failed (try $i/3)"
    sleep 5
  done
  echo "couldn't reboot into AGNOS $AGNOS_VERSION: starting openpilot on AGNOS $(< /VERSION)"
  return 1
}

function agnos_flash {
  local delay=10 tries=0 max_tries="${AGNOS_FLASH_TRIES:-6}"
  # 1 to 999: not a number would never end the loop below (the comparison fails), nor would one past bash's integers
  [[ "$max_tries" =~ ^[1-9][0-9]{0,2}$ ]] || max_tries=6
  echo "flashing AGNOS $AGNOS_VERSION over $(< /VERSION) without the updater, this takes a few minutes"
  until "$AGNOS_PY" --swap --flash-tries 1 "$MANIFEST"; do
    tries=$((tries + 1))
    if [ "$tries" -ge "$max_tries" ]; then
      echo "AGNOS flash failed $tries times, giving up until the next boot: starting openpilot on AGNOS $(< /VERSION)"
      return 1
    fi
    echo "AGNOS flash failed (try $tries/$max_tries), retrying in ${delay}s"
    sleep "$delay"
    delay=$((delay * 2 > 600 ? 600 : delay * 2))
  done
  agnos_reboot
}

# Stop the updater (pid $1, if any) and every agnos.py --swap, and wait until they're gone: a flash left running would
# write the same slot as the next one. SIGTERM, then SIGKILL after AGNOS_STOP_WAIT seconds (30)
function stop_agnos_flash {
  local pid="${1:-}" waited=0 wait_s="${AGNOS_STOP_WAIT:-30}"
  # TOP (B-73): 1 to 9999, as the other limits: not a number, or one below 1, never matched the count below, and a flash
  # that ignores SIGTERM was waited for for good behind the boot logo
  [[ "$wait_s" =~ ^[1-9][0-9]{0,3}$ ]] || wait_s=30
  [ -n "$pid" ] && kill "$pid" 2>/dev/null
  pkill -f -- "$AGNOS_PY --swap"
  while { [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; } || pgrep -f -- "$AGNOS_PY --swap" > /dev/null; do
    if [ "$waited" -ge "$wait_s" ]; then
      echo "AGNOS updater or flash still running after ${wait_s}s, killing it"
      [ -n "$pid" ] && kill -KILL "$pid" 2>/dev/null
      pkill -KILL -f -- "$AGNOS_PY --swap"
    fi
    waited=$((waited + 1))
    sleep 1
  done
  [ -n "$pid" ] && wait "$pid" 2>/dev/null
  return 0
}

# Change AGNOS with the update screen when one can come up, else without one (agnos_flash).
# An updater only runs on the AGNOS it was built with: it brings no UI library of its own. This branch's dies on an AGNOS
# with another one, either way across AGNOS 20 (raylib_nb): on a 3X/four coming back from a newer official release,
# "module 'pyray' has no attribute 'GuiTextAlignment'" and the screen stays on the comma logo. So the updater is the
# running AGNOS's own (/usr/comma/updater, AGNOS 16 and up, built for itself), on every device and either way:
# - on a comma three from AGNOS 20 its display goes through the rotator, whose jobs failed on some comma three boots:
#   tici_rotator.c (LD_PRELOAD) has the CPU take them over if they do
# - before AGNOS 16: on a comma three, the weston updater on AGNOS 12.8 and 13.1; on a 3X/four, this branch's
# The updater waits for Install to be tapped. If it quits without flashing, agnos_flash carries on without a screen.
# So it does with nothing flashing after 5 minutes on a comma three (its screen can stay black, or nobody's there), and
# (TOP, F-29) after AGNOS_UPDATER_WAIT seconds, 30 minutes, on a 3X/four: an updater that hangs kept the boot logo up
# for good. A flash the updater started is waited for however long it takes; a failed one leaves the updater on its
# failure screen, which was waited for for good too: AGNOS_UPDATER_DONE_WAIT (60 s) after the flash ends with the
# updater still up, agnos_flash takes over.
function agnos_update {
  local updater="" preload="${LD_PRELOAD:-}" waited=0 pid wait_s idle done_s
  local weston_updater="$DIR/openpilot/common/hardware/comma/updater_weston" rotator_src="$DIR/top/system/hardware/tici_rotator.c"
  # which updater shows this AGNOS on the screen:
  # - comma 3X/four: this branch's own, as upstream. AGNOS's /usr/comma/updater only where this branch's can't run: one
  #   for AGNOS 19 (a pyray zipapp) on AGNOS 20 (raylib_nb). AGNOS's own before 20.2 is an older openpilot that also
  #   imports from /data/pythonpath, i.e. from this branch
  # - comma three: AGNOS's (from AGNOS 20 with the CPU rotator), or weston's
  local installed target
  installed="$(cut -d. -f1 /VERSION)"
  target="${AGNOS_VERSION%%.*}"
  if [ -n "$TICI_HW" ]; then
    if [ -x /usr/comma/updater ]; then
      updater=/usr/comma/updater
      if [ "$installed" -ge 20 ] 2>/dev/null && [[ "$preload" != *tici_rotator* ]]; then
        local cc
        cc="$(command -v clang || command -v cc)"
        if [ -n "$cc" ] && [ -f "$rotator_src" ] && "$cc" -O2 -fPIC -shared -o /tmp/tici_rotator.so "$rotator_src" -ldl -lpthread; then
          preload="/tmp/tici_rotator.so${preload:+:$preload}"
        fi
      fi
    elif systemctl is-active --quiet weston-ready && [ -x "$weston_updater" ]; then
      updater="$weston_updater"
    fi
  elif [ "$target" -lt 20 ] 2>/dev/null && [ "$installed" -ge 20 ] 2>/dev/null && [ -x /usr/comma/updater ]; then
    updater=/usr/comma/updater
  else
    updater="$DIR/openpilot/common/hardware/comma/updater"
  fi
  if [ -n "$updater" ]; then
    echo "AGNOS $AGNOS_VERSION over $(< /VERSION): $updater, waiting for Install on the screen"
    wait_s=300
    [ -z "$TICI_HW" ] && wait_s="${AGNOS_UPDATER_WAIT:-1800}"
    [[ "$wait_s" =~ ^[1-9][0-9]{0,5}$ ]] || wait_s=1800
    LD_PRELOAD="$preload" "$updater" "$AGNOS_PY" "$MANIFEST" &
    pid=$!
    done_s="${AGNOS_UPDATER_DONE_WAIT:-60}"
    [[ "$done_s" =~ ^[1-9][0-9]{0,4}$ ]] || done_s=60
    while kill -0 "$pid" 2>/dev/null; do
      if pgrep -f -- "$AGNOS_PY --swap" > /dev/null; then
        # flashing on the screen: the updater reboots when it's done, or shows the failure with a reboot button
        idle=0
        while kill -0 "$pid" 2>/dev/null && [ "$idle" -lt "$done_s" ]; do
          if pgrep -f -- "$AGNOS_PY --swap" > /dev/null; then idle=0; else idle=$((idle + 1)); fi
          sleep 1
        done
        if kill -0 "$pid" 2>/dev/null; then
          echo "the updater's flash ended ${done_s}s ago and it's still up: flashing AGNOS without the updater"
        else
          sleep 30  # it quit on its own, as for its reboot
        fi
        break
      fi
      if [ "$((++waited))" -ge "$wait_s" ]; then
        # Install tapped just now: a flash that started since the check above is waited for too
        pgrep -f -- "$AGNOS_PY --swap" > /dev/null && continue
        echo "nothing flashing after ${wait_s}s: flashing AGNOS without the updater"
        break
      fi
      sleep 1
    done
    # never two flashes at once: one the updater left behind would write the same slot
    stop_agnos_flash "$pid"
  fi
  agnos_flash
}

function device_model {
  tr -d '\0' < /sys/firmware/devicetree/base/model 2> /dev/null
}

# TOP (as StarPilot): this branch's AGNOS goes only on a comma three, 3X or four. On any other device (no model, a comma
# device after the four) the bootloaders and kernel could be anything: it keeps the AGNOS it has and starts on it.
# agnos.py refuses the same (check_hardware), for the updater and updated too
function known_hardware {
  case "$(device_model)" in
    "comma tici"|"comma tizi"|"comma mici") return 0 ;;
  esac
  return 1
}

function agnos_init {
  # TODO: move this to agnos
  sudo rm -f /data/etc/NetworkManager/system-connections/*.nmmeta
  rm -f /data/scons_cache/config.lock

  # set success flag for current boot slot
  sudo abctl --set_success

  # Check if AGNOS update is required
  if [ "$(< /VERSION)" != "$AGNOS_VERSION" ] && ! known_hardware; then
    echo "AGNOS $AGNOS_VERSION is for a comma three, 3X or four, this is '$(device_model)': keeping AGNOS $(< /VERSION)"
  elif [ "$(< /VERSION)" != "$AGNOS_VERSION" ]; then
    AGNOS_PY="$DIR/openpilot/common/hardware/comma/agnos.py"
    MANIFEST="$DIR/openpilot/system/hardware/comma/agnos.json"
    if "$AGNOS_PY" --verify "$MANIFEST"; then
      agnos_reboot
      return
    fi
    # TOP: with the updater this AGNOS can show, or without a screen (agnos_update)
    agnos_update
  fi
}

# comma three (tici) family only. The internal panda (dos, STM32F4) runs the same panda firmware
# as the comma 3X/four now (F4 support restored in TOP's panda), so no separate panda stack.
function set_tici_hw {
  grep -q "tici" /sys/firmware/devicetree/base/model 2>/dev/null || return 0
  export TICI_HW=1
  set_tici_gpios
  set_tici_display
  set_aux_panda
}

# AGNOS 20 set up its GPIOs for the comma 3X/four only (boot.sh's setup_gpios). On a comma three the internal
# panda and the modem sit behind a USB hub that AGNOS 12.x took out of reset at boot (gpio.sh: HUB_RST_N=30 high);
# without it neither shows up ("panda didn't enter DFU", no IMEI so no registration). pigeond also drives the
# u-blox's reset and safeboot pins (32, 33), which AGNOS 20 exports on the comma four only. 1264 is the INA231's power
# alert (tici_power_drop).
function set_tici_gpios {
  local p d i
  for p in 30 32 33 1264; do
    d=/sys/class/gpio/gpio$p
    [ -d "$d" ] || echo "$p" | sudo tee /sys/class/gpio/export > /dev/null
    for i in $(seq 1 20); do
      [ -d "$d" ] && break
      sleep 0.05
    done
    sudo chgrp -f gpio "$d" "$d"/{active_low,direction,edge,value}
    sudo chmod -f 770 "$d" "$d"/{active_low,direction,edge,value}
  done
  tici_power_drop
  # before the hub lets the modem show up
  tici_modem_service
  # awake: asleep, the root hub can miss the hub showing up, and the panda and modem with it (as sunnypilot does)
  d=/sys/bus/usb/devices/usb1/power/control
  if [ -e "$d" ]; then echo on | sudo tee "$d" > /dev/null; fi
  # an output that starts high: a hub that's already up isn't reset
  echo high | sudo tee /sys/class/gpio/gpio30/direction > /dev/null
}

# AGNOS halts cleanly when the input voltage drops (power_drop_monitor.service, on the comma three too): it waits on the
# INA231's power alert, GPIO 1264, which AGNOS 12.x exported on the comma three and AGNOS 20 only does on the comma 3X.
# Without it the service failed at boot until systemd gave up on it: started again now that the pin is there.
function tici_power_drop {
  [ -d /sys/class/gpio/gpio1264 ] || return 0
  systemctl cat power_drop_monitor.service > /dev/null 2>&1 || return 0
  systemctl is-active --quiet power_drop_monitor.service && return 0
  sudo systemctl reset-failed power_drop_monitor.service
  sudo systemctl restart --no-block power_drop_monitor.service
}

# AGNOS 20's modem service is written for the comma 3X/four. On a comma three's EG25 it turns on SIM detection, which
# the comma three doesn't wire, so the modem takes the SIM for removed (20.7's also set ECM mode, whose USB Ethernet
# takes the default route from Wi-Fi on an older AGNOS). The modem keeps both across reboots and AGNOS versions. Until
# the next reboot, the service runs ours instead (top/system/hardware/tici_modem_service.py): AGNOS's own without SIM
# detection, undoing what 20.7 left. If that can't be set up, it doesn't run at all: no cellular, the modem left alone.
function tici_modem_service {
  [ -f /usr/comma/modem.py ] && systemctl cat modem.service > /dev/null 2>&1 || return 0
  local svc="$DIR/top/system/hardware/tici_modem_service.py"
  local d=/run/systemd/system/modem.service.d
  if ! systemctl show modem.service -p ExecStart --value | grep -qF "$svc"; then
    sudo mkdir -p "$d"
    printf '[Service]\nExecStart=\nExecStart=/usr/bin/python3 -u %s\n' "$svc" | sudo tee "$d/tici.conf" > /dev/null
    sudo systemctl daemon-reload
    sudo systemctl restart modem.service
  fi
  if ! systemctl show modem.service -p ExecStart --value | grep -qF "$svc"; then
    echo "tici modem: AGNOS's modem service couldn't be replaced, stopping it"
    sudo systemctl mask --runtime --now modem.service
  fi
}

# The UI draws on the CPU and has the display's rotator (sde_rotator) turn each frame to the panel.
# On some comma three boots (agnos_tici.json's AGNOS 12.8 boot, on earlier AGNOS 20 releases) every rotator job failed
# with "COMMA: Failed to rotate the frame: Input/output error", so the screen stayed dark; on 20.8 it works.
# tici_rotator.so, preloaded into everything started from here, leaves the jobs to the rotator, keeps msgq's
# SIGUSR2 off its waits (each one interrupted logged a kernel error line, ~90 a second), and has the CPU do
# the jobs from the first one that fails.
function set_tici_display {
  local src="$DIR/top/system/hardware/tici_rotator.c"
  local lib="$DIR/top/system/hardware/tici_rotator.so"
  [ -f "$src" ] || return 0
  if [ ! -f "$lib" ] || [ "$src" -nt "$lib" ]; then
    local cc
    cc="$(command -v clang || command -v cc)"
    if [ -z "$cc" ] || ! "$cc" -O2 -fPIC -shared -o "$lib.tmp" "$src" -ldl -lpthread; then
      echo "tici display: failed to build $lib"
      rm -f "$lib.tmp"
      return 0
    fi
    mv -f "$lib.tmp" "$lib"
  fi
  export LD_PRELOAD="$lib${LD_PRELOAD:+:$LD_PRELOAD}"
  # touch these to turn the picture around, to have the CPU do every job, or to keep them on the rotator even
  # when they fail (to test it)
  [ -f /data/tici_display_rot180 ] && export TICI_DISPLAY_ROT180=1
  [ -f /data/tici_cpu_rotator ] && export TICI_CPU_ROTATOR=1
  [ -f /data/tici_hw_rotator ] && export TICI_HW_ROTATOR=1
  return 0
}

# The aux USB-C port boots in OTG idle ("none"); a 2nd (external) panda there only enumerates
# once the port is in host mode. Keep host mode only if a 2nd panda shows up, otherwise revert
# so the port still works as a USB device (PC connect). Probed every boot (plug/unplug).
# From dragonpilot (credit: Rick Lan).
function set_aux_panda {
  local mode="/sys/devices/platform/soc/a600000.ssusb/mode"
  [ -e "$mode" ] || return 0

  echo "Checking for aux panda (switching USB-C port to host mode)..."
  echo host | sudo tee "$mode" > /dev/null 2>&1
  for i in $(seq 1 6); do
    sleep 0.5
    if [ "$(lsusb 2>/dev/null | grep -c 'comma.ai panda')" -ge 2 ]; then
      echo "aux panda detected (USB host mode kept)"
      return 0
    fi
  done

  echo "no aux panda found; reverting USB-C port to device mode"
  echo none | sudo tee "$mode" > /dev/null 2>&1
}

# TOP (F-71): LITE set to anything made a lite unit, 0 too: everything reads it as getenv("LITE") (loggerd, camerad,
# selfdrived, hardwared, the UI). An empty one or 0 isn't one: unset here, before anything reads it
function lite_env {
  case "${LITE-unset}" in
    ""|0) unset LITE ;;
  esac
}

# comma three (tici) family only: a unit without the amplifier at i2c 0x10
# (e.g. O3 Lite) has no speaker, driver camera or modem
function set_lite_hw {
  grep -q "tici" /sys/firmware/devicetree/base/model 2>/dev/null || return 0

  # TOP: AGNOS 20 has no i2cget, see tici_lite.py. Only its lite exit status (10) makes a lite unit, not a crash
  python3 "$DIR/top/system/hardware/tici_lite.py"
  if [ $? -eq 10 ]; then
    echo "Lite HW"
    export LITE=1
    export DISABLE_DRIVER=1
  fi
}

# comma three (tici) family only: AGNOS 13+ dropped the NVMe from fstab,
# so mount it where the AGNOS 12 fstab did (/data/media)
function mount_nvme {
  grep -q "tici" /sys/firmware/devicetree/base/model 2>/dev/null || return 0
  [ -n "$LITE" ] && return 0
  [ -f /persist/comma/living-in-the-moment ] && return 0

  local dev=/dev/nvme0n1
  for i in $(seq 1 5); do
    [ -b "$dev" ] && break
    sleep 1
  done
  if [ ! -b "$dev" ]; then
    echo "NVMe not found"
    return 0
  fi
  [ -b "${dev}p1" ] && dev="${dev}p1"

  sudo mkdir -p /data/media
  if ! mountpoint -q /data/media; then
    sudo mount -o discard,nosuid,nodev "$dev" /data/media || echo "NVMe mount failed"
  fi

  if mountpoint -q /data/media; then
    sudo mkdir -p /data/media/0/realdata
    sudo chown comma:comma /data/media/0 /data/media/0/realdata
  fi
}

# TOP: after a power cut the device can start from a time long gone (the comma three from its AGNOS image's), and until
# NTP gets through, HTTPS (the AGNOS download, git) can refuse certificates as "not yet valid" and SCons sees files
# from the future. A clock behind this checkout's last commit is certainly wrong: move it up to the commit, never
# back; NTP takes it from there. As ajouatom/openpilot's build_time.py does.
# It isn't the time, only no longer impossible: CLOCK_FLOOR has what the clock was set to and the uptime then, and
# system_time_valid() (openpilot/common/time_helpers.py) is false until something has set the clock since
CLOCK_FLOOR=/dev/shm/clock_floor
function clock_floor {
  local floor
  floor="$(git -C "$DIR" show -s --format=%ct HEAD 2> /dev/null)"
  [[ "$floor" =~ ^[0-9]+$ ]] || return 0
  if [ "$(date +%s)" -lt "$floor" ]; then
    echo "clock $(date -u '+%F %T') is behind this checkout's commit, moving it up to $(date -u -d "@$floor" '+%F %T')"
    sudo date -u -s "@$((floor + 1))" > /dev/null || return 0
    echo "$((floor + 1)) $(cut -d ' ' -f 1 /proc/uptime)" > "$CLOCK_FLOOR"
  fi
}

# TOP: the first build after an install takes many minutes on the device, and the car may switch off in the middle.
# SCons renames files into its cache without flushing them, so one cut by the power can be partly written, and later
# builds take it from the cache as it is. BUILD_MARKER is up while building. Still there on the next boot, the cache
# files written since it went up go, with SCons's record of the tree, and the build starts over from the rest of the
# cache (all of it goes if the clock has gone back since). As ajouatom/openpilot's launch_chffrplus.sh does.
BUILD_MARKER=/data/top_build.interrupted
SCONS_CACHE=/data/scons_cache

# TOP: text on the screen before openpilot is built, by spinner.py, until boot_text_stop. In a subshell: one that's gone
# (SIGPIPE) doesn't end this script. SIGTERM lets it restore the display, as Spinner.close() does. The texts are
# translated in spinner.py (LAUNCH_TEXTS)
BOOT_TEXT_STARTS=5
function boot_text {
  # gone already (killed, or it couldn't have the display yet): started again, BOOT_TEXT_STARTS times in all. It said nothing for good
  if [ -n "${BOOT_TEXT_PID:-}" ] && ! kill -0 "$BOOT_TEXT_PID" 2> /dev/null && [ "${BOOT_TEXT_STARTED:-1}" -lt "$BOOT_TEXT_STARTS" ]; then
    exec {BOOT_TEXT_FD}>&-
    unset BOOT_TEXT_PID BOOT_TEXT_FD
  fi
  if [ -z "${BOOT_TEXT_PID:-}" ]; then
    exec {BOOT_TEXT_FD}> >(cd "$DIR/openpilot/system/ui" && exec ./spinner.py > /dev/null 2>&1)
    BOOT_TEXT_PID=$!
    BOOT_TEXT_STARTED=$((${BOOT_TEXT_STARTED:-0} + 1))
  fi
  (echo "$1" >&"$BOOT_TEXT_FD") 2> /dev/null
  return 0
}

function boot_text_stop {
  [ -n "${BOOT_TEXT_PID:-}" ] || return 0
  kill "$BOOT_TEXT_PID" 2> /dev/null
  local i
  for i in $(seq 20); do
    kill -0 "$BOOT_TEXT_PID" 2> /dev/null || break
    sleep 0.1
  done
  kill -0 "$BOOT_TEXT_PID" 2> /dev/null && kill -KILL "$BOOT_TEXT_PID" 2> /dev/null
  exec {BOOT_TEXT_FD}>&-
  unset BOOT_TEXT_PID BOOT_TEXT_FD
}

# TOP: .lfsconfig's fetchexclude = * (as upstream's) has stock git-lfs leave every LFS file as a pointer, so a switch
# to this branch by an updater that checks out with it (TOP01120's and older) comes up without the models, fonts and
# sounds, and the build fails. Before building, whatever is still a pointer is fetched from comma's bucket with this
# branch's own client, as updated.py does after its own checkouts, and the screen says so.
# Without a network it waits for one, however long, and says what to do: it went on after a minute to a build that
# can't work, which looked like a device that doesn't start (AGNOS turns the device off after an hour nobody touched
# it). Files kept from before (.git/lfs) need none: tried 15 s in, and every LFS_ANYWAY_S of waiting after that, whatever
# lfs_host_answers says: it may be curl that can't, not the pull. No wlan0 after a minute is the Wi-Fi chip
# stuck (wait_wifi_start): only unplugging helps, for a minute at least: plugged in again after 10 s, on a wall
# adapter, the device doesn't start and its LED keeps blinking.
# With a network (lfs_host_answers), a pull that keeps failing (a file that's gone from the bucket) is given up after LFS_TRIES, for the
# build to say what's missing. A failed pull shows its last line, not lfs.py's whole traceback.
LFS_TRIES=10
LFS_ANYWAY_S=120
LFS_HOST=huggingface.co
function lfs_pointers_left {
  # LFS files under 1 KiB whose first line is a pointer's (only small files are read: a model is hundreds of MB).
  # grep -q stops at the first: grep -l is then cut off (SIGPIPE), which xargs reports, hence its 2>/dev/null
  # shellcheck disable=SC2016
  (cd "$DIR" && git ls-files -z ':(attr:filter=lfs)' |
    xargs -0 -r sh -c 'find "$@" -maxdepth 0 -type f -size -1024c -print0 2>/dev/null' sh |
    xargs -0 -r grep -l -m1 -x 'version https://git-lfs.github.com/spec/v1' 2>/dev/null | grep -q .)
}

function lfs_host_answers {
  # a hotspot without data, or Wi-Fi that wants a sign-in, resolves names too: its server has to answer, whatever it says
  getent hosts "$LFS_HOST" > /dev/null || return 1
  ! command -v curl > /dev/null || curl -sI -o /dev/null --connect-timeout 5 --max-time 10 "https://$LFS_HOST"
}

function lfs_pull {
  # its stdout as it comes, its stderr's last line
  { "$DIR/tools/lfs.sh" pull 2>&1 1>&3 3>&- | tail -n 1 >&2; return "${PIPESTATUS[0]}"; } 3>&1
}

function fetch_lfs {
  lfs_pointers_left || return 0
  local tries=0 waited=0 fetched=0 pull_at=15 asked took
  echo "LFS files left as pointers, fetching them"
  boot_text "First start of this version: downloading its models and fonts, up to 1 GB"
  while [ "$tries" -lt "$LFS_TRIES" ]; do
    asked=$SECONDS
    if ! lfs_host_answers; then
      [ "$waited" -eq 0 ] && echo "waiting for the network to fetch the LFS files"
      took=$((SECONDS - asked))
      waited=$((waited + 1 + (took > 1 ? took : 0)))  # and the sleep. 1 may be a second that just changed
      if [ "$waited" -ge "$pull_at" ]; then
        pull_at=$((waited + LFS_ANYWAY_S))
        if lfs_pull; then
          fetched=1
          break
        fi
      fi
      if [ "$waited" -ge 60 ] && [ ! -e /sys/class/net/wlan0 ]; then
        boot_text "The Wi-Fi didn't start. Unplug the device, wait at least a minute, then plug it in again"
      elif [ "$waited" -ge 15 ]; then
        boot_text "No network. Turn on a Wi-Fi or phone hotspot this device knows, to download this version's models and fonts"
      fi
      sleep 1
      continue
    fi
    [ "$waited" -ge 15 ] && boot_text "First start of this version: downloading its models and fonts, up to 1 GB"
    waited=0
    pull_at=15
    tries=$((tries + 1))
    echo "fetching the LFS files ($tries/$LFS_TRIES)"
    if lfs_pull; then
      fetched=1
      break
    fi
    sleep 10
  done
  boot_text_stop
  [ "$fetched" -eq 1 ] || echo "couldn't fetch the LFS files, the build will fail without them"
}

function build_openpilot {
  if [ -f "$BUILD_MARKER" ]; then
    echo "the last build didn't finish (power cut?): dropping what it put in $SCONS_CACHE, building again"
    if [ "$(stat -c %Y "$BUILD_MARKER")" -le "$(date +%s)" ]; then
      [ -d "$SCONS_CACHE" ] && find "$SCONS_CACHE" -type f \( -cnewer "$BUILD_MARKER" -o -name '*.tmp*' \) -delete
    else
      rm -rf "$SCONS_CACHE"
    fi
    rm -f "$DIR/.sconsign.dblite"
  fi
  touch "$BUILD_MARKER" && sync
  if ./build.py; then
    sync
    rm -f "$BUILD_MARKER"
    sync
  fi
}

# TOP: the car list for the car model selector (openpilot/selfdrive/ui/layouts/settings/top_common.py): AllCars, which
# force_car_recognition.py turns into Cars. (B-75) Written next to it and moved in only when fingerprints.py succeeded
# with a list: written in place, it was emptied first, and a run that failed (or a power cut) left the selector empty
function update_car_list {
  local dir="$DIR/openpilot/selfdrive/car/top_tmp"
  mkdir -p "$dir"
  if python ./opendbc_repo/opendbc/car/fingerprints.py > "$dir/AllCars.tmp" && [ -s "$dir/AllCars.tmp" ]; then
    mv -f "$dir/AllCars.tmp" "$dir/AllCars"
  else
    rm -f "$dir/AllCars.tmp"
    echo "car list: fingerprints.py failed or listed nothing, keeping the last one"
  fi
  python ./force_car_recognition.py
}

# TOP: a release that was got ready while driving (top/system/update_ahead.py) takes $DIR's place: it's whole and checked, and nothing but the
# two change places, so this takes no time. For the openpilot it was made for only. Once: what doesn't start isn't put in place again
function install_ahead {
  local root="${TOP_UPDATE_ROOT:-/data/top_update}" base="" commit=""
  [ -f "$root/ready" ] || return 1
  { read -r base; read -r commit; } < "$root/ready"
  rm -f "$root/ready"
  sync
  if [ -z "$base" ] || [ -z "$commit" ] || [ "$(git -C "$DIR" rev-parse HEAD 2> /dev/null)" != "$base" ] ||
     [ "$(git -C "$root/finalized" rev-parse HEAD 2> /dev/null)" != "$commit" ]; then
    echo "the update that was downloaded ahead isn't for this openpilot, not installed"
    return 1
  fi
  # in one step or not at all: the power can go here too, and without $DIR the device wouldn't start any more
  if ! python3 "$DIR/top/system/exchange.py" "$root/finalized" "$DIR"; then
    echo "the update that was downloaded ahead couldn't be put in place, not installed"
    return 1
  fi
  sync
  echo "openpilot $commit, downloaded ahead, is installed"
}

function launch {
  # Remove orphaned git lock if it exists on boot
  [ -f "$DIR/.git/index.lock" ] && rm -f "$DIR/.git/index.lock"

  if install_ahead; then
    cd "$DIR"
    unset AGNOS_VERSION
    exec "${BASH_SOURCE[0]}"
  fi

  # Check to see if there's a valid overlay-based update available. Conditions
  # are as follows:
  #
  # 1. The DIR init file has to exist, with a newer modtime than anything in
  #    the DIR Git repo. This checks for local development work or the user
  #    switching branches/forks, which should not be overwritten.
  # 2. The FINALIZED consistent file has to exist, indicating there's an update
  #    that completed successfully and synced to disk.

  if [ -f "${DIR}/.overlay_init" ]; then
    find "${DIR}/.git" -newer "${DIR}/.overlay_init" | grep -q '.' 2> /dev/null
    if [ $? -eq 0 ]; then
      echo "${DIR} has been modified, skipping overlay update installation"
    else
      if [ -f "${STAGING_ROOT}/finalized/.overlay_consistent" ]; then
        if [ ! -d /data/safe_staging/old_openpilot ]; then
          echo "Valid overlay update found, installing"
          LAUNCHER_LOCATION="${BASH_SOURCE[0]}"

          mv "$DIR" /data/safe_staging/old_openpilot
          mv "${STAGING_ROOT}/finalized" "$DIR"
          cd "$DIR"
          # releases before the openpilot/ move can't swap AGNOS on newer AGNOS, use ours
          [ ! -L system/hardware/tici/agnos.json ] && /data/safe_staging/old_openpilot/openpilot/common/hardware/comma/agnos.py --verify system/hardware/tici/agnos.json && wait_wifi_start && sudo reboot

          echo "Restarting launch script ${LAUNCHER_LOCATION}"
          unset AGNOS_VERSION
          exec "${LAUNCHER_LOCATION}"
        else
          echo "openpilot backup found, not updating"
          # TODO: restore backup? This means the updater didn't start after swapping
        fi
      fi
    fi
  fi

  # handle pythonpath
  ln -sfn "$(pwd)" /data/pythonpath
  export PYTHONPATH="$PWD"

  # submodule package symlinks for PYTHONPATH imports on device.
  # on PC these come from editable installs via pyproject.toml / uv.
  ln -sfn msgq_repo/msgq msgq
  ln -sfn opendbc_repo/opendbc opendbc
  ln -sfn rednose_repo/rednose rednose
  ln -sfn teleoprtc_repo/teleoprtc teleoprtc
  ln -sfn tinygrad_repo/tinygrad tinygrad

  lite_env

  # hardware specific init
  if [ -f /AGNOS ]; then
    clock_floor
    set_tici_hw
    set_lite_hw
    mount_nvme
    agnos_init
  fi

  # write tmux scrollback to a file
  tmux capture-pane -pq -S-1000 > /tmp/launch_log

  update_car_list


  # start manager
  cd openpilot/system/manager
  if [ ! -f "$DIR/prebuilt" ]; then
    fetch_lfs
    build_openpilot
  fi
  ./manager.py

  # if broken, keep on screen error
  while true; do sleep 1; done
}

launch
