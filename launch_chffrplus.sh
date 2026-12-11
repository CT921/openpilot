#!/usr/bin/env bash

DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" >/dev/null && pwd )"

source "$DIR/launch_env.sh"

# TOP: AGNOS changes, up or down. Every main-* branch carries these, so a device installed from the AGNOS setup screen
# boots whichever branch it gets, from whatever AGNOS it's on: a comma three, or a 3X/four coming from a newer AGNOS
# (another fork, or a newer official release).

# Flash this branch's AGNOS without a screen, then boot it, when no updater has (agnos_update).
# Same download, flash, verify and swap as the updater (agnos.py --swap), up or down; the boot logo stays up for the
# few minutes it takes. A try that fails is tried again, as the updater's Retry would (e.g. a download started right
# after boot, before WiFi is up)
function agnos_flash {
  echo "flashing AGNOS $AGNOS_VERSION over $(< /VERSION) without the updater, this takes a few minutes"
  until "$AGNOS_PY" --swap "$MANIFEST"; do
    echo "AGNOS flash failed, retrying in 10s"
    sleep 10
  done
  sudo reboot
  while true; do sleep 60; done
}

# Change AGNOS with the update screen when one can come up, else without one (agnos_flash).
# An updater only runs on the AGNOS it was built with: it brings no UI library of its own. This branch's dies on an AGNOS
# with another one, either way across AGNOS 20 (raylib_nb): on a 3X/four coming back from a newer official release,
# "module 'pyray' has no attribute 'GuiTextAlignment'" and the screen stays on the comma logo. So the updater is the
# running AGNOS's own (/usr/comma/updater, AGNOS 16 and up, built for itself), on every device and either way:
# - on a comma three from AGNOS 20 its display goes through the rotator, which fails on the comma three's kernel:
#   tici_rotator.c does that part on the CPU (LD_PRELOAD)
# - before AGNOS 16: on a comma three, the weston updater on AGNOS 12.8 and 13.1; on a 3X/four, this branch's
# The updater waits for Install to be tapped. If it quits without flashing, agnos_flash carries on without a screen.
# So it does on a comma three with nothing flashing after 5 minutes: its screen can stay black, or nobody's there.
function agnos_update {
  local updater="" preload="${LD_PRELOAD:-}" waited=0 pid
  local weston_updater="$DIR/openpilot/common/hardware/comma/updater_weston" rotator_src="$DIR/openpilot/common/hardware/comma/tici_rotator.c"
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
    LD_PRELOAD="$preload" "$updater" "$AGNOS_PY" "$MANIFEST" &
    pid=$!
    while kill -0 "$pid" 2>/dev/null; do
      if pgrep -f -- "$AGNOS_PY --swap" > /dev/null; then
        # flashing on the screen: the updater reboots when it's done, or shows the failure with a reboot button
        wait "$pid"
        sleep 30
        break
      fi
      if [ -n "$TICI_HW" ] && [ "$((++waited))" -ge 300 ]; then
        break
      fi
      sleep 1
    done
    kill "$pid" 2>/dev/null
    # never two flashes at once: one the updater left behind would write the same slot
    pkill -f -- "$AGNOS_PY --swap"
    sleep 2
  fi
  agnos_flash
}

function agnos_init {
  # TODO: move this to agnos
  sudo rm -f /data/etc/NetworkManager/system-connections/*.nmmeta
  rm -f /data/scons_cache/config.lock

  # set success flag for current boot slot
  sudo abctl --set_success

  # TODO: do this without udev in AGNOS
  # udev does this, but sometimes we startup faster
  sudo chgrp gpu /dev/adsprpc-smd /dev/ion /dev/kgsl-3d0
  sudo chmod 660 /dev/adsprpc-smd /dev/ion /dev/kgsl-3d0

  # Check if AGNOS update is required
  if [ "$(< /VERSION)" != "$AGNOS_VERSION" ]; then
    AGNOS_PY="$DIR/openpilot/common/hardware/comma/agnos.py"
    MANIFEST="$DIR/openpilot/system/hardware/comma/agnos.json"
    if "$AGNOS_PY" --verify "$MANIFEST"; then
      sudo reboot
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
  set_aux_panda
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

# comma three (tici) family only: a unit without the amplifier at i2c 0x10
# (e.g. O3 Lite) has no speaker, driver camera or modem
function set_lite_hw {
  grep -q "tici" /sys/firmware/devicetree/base/model 2>/dev/null || return 0

  if [ -z "$(i2cget -y 0 0x10 0x00 2>/dev/null)" ]; then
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

function launch {
  # Remove orphaned git lock if it exists on boot
  [ -f "$DIR/.git/index.lock" ] && rm -f "$DIR/.git/index.lock"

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
          [ ! -L system/hardware/tici/agnos.json ] && /data/safe_staging/old_openpilot/openpilot/common/hardware/comma/agnos.py --verify system/hardware/tici/agnos.json && sudo reboot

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

  # hardware specific init
  if [ -f /AGNOS ]; then
    set_tici_hw
    set_lite_hw
    mount_nvme
    agnos_init
  fi

  # write tmux scrollback to a file
  tmux capture-pane -pq -S-1000 > /tmp/launch_log

  # TOP: car list for the car model selector (openpilot/selfdrive/ui/layouts/settings/top_common.py)
  mkdir -p "$DIR/openpilot/selfdrive/car/top_tmp"
  python ./opendbc_repo/opendbc/car/fingerprints.py > "$DIR/openpilot/selfdrive/car/top_tmp/AllCars"

  python ./force_car_recognition.py

  # TOP: fleetmanager needs flask, which AGNOS doesn't ship: install it only when it's missing, with a time limit. This
  # used to rewrite resolv.conf, restart NetworkManager, apt update and upgrade pip as root on every boot, which can
  # break captive portals and local DNS, drops the WiFi for a moment and slows every boot without internet.
  if ! python3 -c "import flask" 2> /dev/null; then
    pip3_bin="$(command -v pip3 || true)"
    if [ -n "$pip3_bin" ]; then
      timeout 120 sudo "$pip3_bin" install flask || echo "flask install failed, fleetmanager stays off"
    fi
  fi

  # start manager
  cd openpilot/system/manager
  if [ ! -f "$DIR/prebuilt" ]; then
    ./build.py
  fi
  ./manager.py

  # if broken, keep on screen error
  while true; do sleep 1; done
}

launch
