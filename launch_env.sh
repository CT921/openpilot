#!/usr/bin/env bash

export OMP_NUM_THREADS=1
export MKL_NUM_THREADS=1
export NUMEXPR_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export VECLIB_MAXIMUM_THREADS=1
if [ -s /data/params/d/CarModel ] && [ "$(cat /data/params/d/CarModel)" != "[-Not selected-]" ]; then
  export FINGERPRINT="$(cat /data/params/d/CarModel)"
fi

# models get lower priority than ui
# - ui is ~5ms
# - modeld is 20ms
# - DM is 10ms
# in order to run ui at 60fps (16.67ms), we need to allow
# it to preempt the model workloads. we have enough
# headroom for this until ui is moved to the CPU.
export QCOM_PRIORITY=12

if [ -z "$AGNOS_VERSION" ]; then
  export AGNOS_VERSION="19.9"
fi

export STAGING_ROOT="/data/safe_staging"

# TOP: a comma three can't take this branch's AGNOS from the updater of a release older than the openpilot/ move
# (TOP01030 and before), when switching branches in the settings. Its agnos.py replaces only abl and boot on a comma three,
# from an agnos_tici.json it looks for next to system/hardware/tici/agnos.json: none there, so its background flash
# stops, the update never goes in and the device comes back on the old release after the reboot. With one there, it
# would take the rest from the shared manifest, whose AGNOS 20 xbl boot loops a comma three under the 12.8 abl. So,
# asked by that updater for the AGNOS of the update it's preparing (in $STAGING_ROOT/merged), this answers the running
# one: no background flash, the update goes in, and at the next boot this branch's launch_chffrplus.sh changes AGNOS
# with its own agnos.py (agnos_tici.json). Never add a system/hardware/tici/agnos_tici.json.
if [ ! -e /data/openpilot/openpilot/common/hardware/comma/agnos.py ] && [ -f /data/openpilot/system/hardware/tici/agnos.py ] &&
   [ "$(pwd -P)" = "$(cd "$STAGING_ROOT/merged" 2> /dev/null && pwd -P)" ] &&
   grep -qa "comma tici" /sys/firmware/devicetree/base/model 2> /dev/null; then
  AGNOS_VERSION="$(< /VERSION)"
fi
