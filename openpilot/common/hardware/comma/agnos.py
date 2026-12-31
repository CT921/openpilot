#!/usr/bin/env python3
import sys
import hashlib
import json
import lzma
import os
import struct
import subprocess
import time
from collections.abc import Callable, Generator, Iterator
from typing import IO

import requests

SPARSE_CHUNK_FMT = struct.Struct('H2xI4x')

AGNOS_MANIFEST_FILE = "openpilot/system/hardware/comma/agnos.json"

# comma three (tici) support was dropped from the AGNOS bootloader and kernel after 12.8, but the
# newer userspaces run on top of them. On tici, every partition in agnos_tici.json replaces the one from
# agnos.json: abl + boot from AGNOS 12.8 always, and a branch can pin the rest of the boot chain there too
# (main-0.11.3-dev keeps xbl/xbl_config/aop/devcfg at main-0.11.2's, AGNOS 19.9's). Only system follows
# the branch's AGNOS then. Same approach as dragonpilot (credit: Rick Lan, dragonpilot-community/dragonpilot).
TICI_MANIFEST_NAME = "agnos_tici.json"
# what agnos_tici.json has to carry at least
TICI_PARTITIONS = ("abl", "boot")
# bootloaders known not to boot a comma three: AGNOS 19.9's abl (it hangs at the logo), never flash these on tici
INCOMPATIBLE_TICI_ABL = {
  "29fd7ed1c012e599420764840f9f11286d34dbff4adaf102a447f06d8c5e0b35",
}
# the comma three's own abl (AGNOS 12.8, as in agnos_tici.json): a manifest that already carries it is a comma three
# AGNOS (release-tici, flash.comma.ai, this fork's -c3 branches) and is flashed as it is
TICI_ABL = "32a2174b5f764e95dfc54cf358ba01752943b1b3b90e626149c3da7d5f1830b6"

# TOP: comma three boot chains known to boot, a manifest carrying one of them is flashed as it is: AGNOS 12.8's own
# (release-tici, flash.comma.ai, this fork's -c3 branches, which have no agnos_tici.json), and the one agnos_tici.json
# pins on the main branches (AGNOS 19.9's xbl/xbl_config/aop/devcfg, 12.8's abl/boot). The 12.8 abl alone isn't
# enough: with another AGNOS's xbl or kernel it boot loops.
TICI_BOOT_CHAIN = ("xbl", "xbl_config", "abl", "aop", "devcfg", "boot")
TICI_BOOT_CHAINS = (
  {  # AGNOS 12.8
    "xbl": "effa23294138e2297b85a5b482a885184c437b5ab25d74f2a62d4fce4e68f63b",
    "xbl_config": "63d019efed684601f145ef37628e62c8da73f5053a8e51d7de09e72b8b11f97c",
    "abl": TICI_ABL,
    "aop": "21370172e590bd4ea907a558bcd6df20dc7a6c7d38b8e62fdde18f4a512ba9e9",
    "devcfg": "d7d7e52963bbedbbf8a7e66847579ca106a0a729ce2cf60f4b8d8ea4b535d620",
    "boot": "0191529aa97d90d1fa04b472d80230b777606459e1e1e9e2323c9519839827b4",
  },
  {  # main-0.11.2, main-0.11.3-dev
    "xbl": "e8acf2a9cc7f0ce84cb803bfea9477f765c0d7b4daf26048e59651b9e6a7bfbb",
    "xbl_config": "758552ecf92b5569677197783bf0ccb73d7f961685308e45d3276ac9dd974f85",
    "abl": TICI_ABL,
    "aop": "78b2287ca219a0811b3004c523fa0f4749e4d1fd92be3aba61699305b7943ad1",
    "devcfg": "f71df3a86958c093ba3969254c4db025187eef9385427f1ade946742939b43cc",
    "boot": "0191529aa97d90d1fa04b472d80230b777606459e1e1e9e2323c9519839827b4",
  },
)

AGNOS_MARKER = "/AGNOS"
DEVICE_MODEL = "/sys/firmware/devicetree/base/model"
# the devices whose bootloaders and kernels these manifests are for: comma three, 3X, four
KNOWN_MODELS = ("comma tici", "comma tizi", "comma mici")


def device_model() -> str:
  try:
    with open(DEVICE_MODEL) as f:
      return f.read().strip("\x00").strip()
  except OSError:
    return ""


def is_tici() -> bool:
  return device_model().split("comma ")[-1] == "tici"


def known_hardware() -> bool:
  """TOP (as StarPilot): a device this branch's AGNOS may go on: a comma three, 3X or four. On any other AGNOS device
  (no model, a comma device after the four) the boot chain could be anything, so no AGNOS from here: launch_chffrplus.sh
  keeps the AGNOS it has, and so does updated (B-72). A PC (no /AGNOS) goes on: tests, tools"""
  return not os.path.isfile(AGNOS_MARKER) or device_model() in KNOWN_MODELS


def check_hardware() -> None:
  if not known_hardware():
    model = device_model()
    raise Exception(f"unknown hardware ({model or 'no model'}), not a comma three, 3X or four: refusing to flash AGNOS")


def load_manifest(manifest_path: str) -> list[dict]:
  check_hardware()
  with open(manifest_path) as f:
    update: list[dict] = json.load(f)
  if not is_tici():
    return update
  # a comma three AGNOS as it is (12.8, e.g. switching to a -c3 branch): nothing to replace
  chain = {p["name"]: p.get("hash_raw") for p in update if p["name"] in TICI_BOOT_CHAIN}
  if chain in TICI_BOOT_CHAINS:
    return update

  # agnos.json is reached through symlinks (system/hardware/tici/agnos.json, openpilot/system/hardware/comma/agnos.json),
  # agnos_tici.json sits next to the real file in openpilot/common/hardware/comma
  tici_manifest_path = os.path.join(os.path.dirname(os.path.realpath(manifest_path)), TICI_MANIFEST_NAME)
  with open(tici_manifest_path) as f:
    overrides = {p["name"]: p for p in json.load(f)}

  # never flash a bootloader/kernel that can't boot a comma three
  missing = set(TICI_PARTITIONS) - set(overrides)
  if missing:
    raise Exception(f"{tici_manifest_path} is missing {sorted(missing)}, refusing to flash AGNOS on tici")
  update = [overrides.get(p["name"], p) for p in update]
  # every partition agnos_tici.json pins has to be in the manifest: one AGNOS renamed would otherwise keep its own
  not_applied = set(overrides) - {p["name"] for p in update}
  if not_applied:
    raise Exception(f"{sorted(not_applied)} from {TICI_MANIFEST_NAME} aren't in this AGNOS, refusing to flash AGNOS on tici")
  # TOP: the abl is the comma three's (TICI_ABL, AGNOS 12.8's: the only one known to boot it), not only none of those
  # known not to (INCOMPATIBLE_TICI_ABL, this AGNOS's stock one): an agnos_tici.json changed by mistake to another
  # abl was flashed, the hash checked only against itself. The rest of the boot chain may move on with a branch
  abl = next(p.get("hash_raw") for p in update if p["name"] == "abl")  # there: missing and not_applied above
  if abl != TICI_ABL:
    raise Exception(f"abl {str(abl)[:12]} would not boot a comma three (only AGNOS 12.8's does), refusing to flash AGNOS on tici")
  return update


# TOP: images that were downloaded while driving (top/system/update_ahead.py), which flashes them too, and what flashes here finds them if
# that didn't come to its end. Without the internet. Their content is checked as ever, by the manifest's hashes
AHEAD_IMAGES = os.path.join(os.getenv("TOP_UPDATE_ROOT", "/data/top_update"), "agnos")


def ahead_image(url: str) -> str | None:
  path = os.path.join(AHEAD_IMAGES, os.path.basename(url))
  return path if os.path.isfile(path) else None


def file_chunks(path: str, size: int = 1024 * 1024) -> Generator[bytes, None, None]:
  with open(path, "rb") as f:
    while len(chunk := f.read(size)) > 0:
      yield chunk


class StreamingDecompressor:
  def __init__(self, url: str) -> None:
    self.buf = b""

    self.req: requests.Response | None = None
    self.it: Iterator[bytes]
    if (local := ahead_image(url)) is not None:
      self.it = file_chunks(local)
    else:
      self.req = requests.get(url, stream=True, headers={'Accept-Encoding': 'identity'}, timeout=60)
      self.it = self.req.iter_content(chunk_size=1024 * 1024)
    self.decompressor = lzma.LZMADecompressor(format=lzma.FORMAT_AUTO)
    self.eof = False
    self.sha256 = hashlib.sha256()

  def read(self, length: int) -> bytes:
    while len(self.buf) < length and not self.eof:
      if self.decompressor.needs_input:
        if self.req is not None:
          self.req.raise_for_status()

        try:
          compressed = next(self.it)
        except StopIteration:
          self.eof = True
          break
      else:
        compressed = b''

      self.buf += self.decompressor.decompress(compressed, max_length=length)

      if self.decompressor.eof:
        self.eof = True
        break

    result = self.buf[:length]
    self.buf = self.buf[length:]

    self.sha256.update(result)
    return result


def unsparsify(f: StreamingDecompressor) -> Generator[bytes, None, None]:
  # https://source.android.com/devices/bootloader/images#sparse-format
  magic = struct.unpack("I", f.read(4))[0]
  assert(magic == 0xed26ff3a)

  # Version
  major = struct.unpack("H", f.read(2))[0]
  minor = struct.unpack("H", f.read(2))[0]
  assert(major == 1 and minor == 0)

  f.read(2)  # file header size
  f.read(2)  # chunk header size

  block_sz = struct.unpack("I", f.read(4))[0]
  f.read(4)  # total blocks
  num_chunks = struct.unpack("I", f.read(4))[0]
  f.read(4)  # crc checksum

  for _ in range(num_chunks):
    chunk_type, out_blocks = SPARSE_CHUNK_FMT.unpack(f.read(12))

    if chunk_type == 0xcac1:  # Raw
      # TOP: in pieces of 4 MB. The largest observed chunk is 252 MB, which was all in the memory at once: it's flashed while driving too
      left = out_blocks * block_sz
      while left > 0 and (piece := f.read(min(left, 4 * 1024 * 1024))):
        yield piece
        left -= len(piece)
    elif chunk_type == 0xcac2:  # Fill
      filler = f.read(4) * (block_sz // 4)
      for _ in range(out_blocks):
        yield filler
    elif chunk_type == 0xcac3:  # Don't care
      yield b""
    else:
      raise Exception("Unhandled sparse chunk type")


# noop wrapper with same API as unsparsify() for non sparse images
def noop(f: StreamingDecompressor) -> Generator[bytes, None, None]:
  while len(chunk := f.read(1024 * 1024)) > 0:
    yield chunk


def get_target_slot_number() -> int:
  current_slot = subprocess.check_output(["abctl", "--boot_slot"], encoding='utf-8').strip()
  return 1 if current_slot == "_a" else 0


def slot_number_to_suffix(slot_number: int) -> str:
  assert slot_number in (0, 1)
  return '_a' if slot_number == 0 else '_b'


def get_partition_path(target_slot_number: int, partition: dict) -> str:
  path = f"/dev/disk/by-partlabel/{partition['name']}"

  if partition.get('has_ab', True):
    path += slot_number_to_suffix(target_slot_number)

  return path


def get_raw_hash(path: str, partition_size: int) -> str:
  raw_hash = hashlib.sha256()
  pos, chunk_size = 0, 1024 * 1024

  with open(path, 'rb+') as out:
    while pos < partition_size:
      n = min(chunk_size, partition_size - pos)
      raw_hash.update(out.read(n))
      pos += n

  return raw_hash.hexdigest().lower()


def verify_partition(target_slot_number: int, partition: dict[str, str | int], force_full_check: bool = False) -> bool:
  full_check = partition['full_check'] or force_full_check
  path = get_partition_path(target_slot_number, partition)

  if not isinstance(partition['size'], int):
    return False

  partition_size: int = partition['size']

  if not isinstance(partition['hash_raw'], str):
    return False

  partition_hash: str = partition['hash_raw']

  if full_check:
    return get_raw_hash(path, partition_size) == partition_hash.lower()
  else:
    with open(path, 'rb+') as out:
      out.seek(partition_size)
      return out.read(64) == partition_hash.lower().encode()


def clear_partition_hash(target_slot_number: int, partition: dict) -> None:
  path = get_partition_path(target_slot_number, partition)
  with open(path, 'wb+') as out:
    partition_size = partition['size']

    out.seek(partition_size)
    out.write(b"\x00" * 64)
    os.sync()


def extract_compressed_image(target_slot_number: int, partition: dict, cloudlog, pace: Callable[[IO[bytes], int], None] | None = None):
  path = get_partition_path(target_slot_number, partition)
  downloader = StreamingDecompressor(partition['url'])

  with open(path, 'wb+') as out:
    # Flash partition
    last_p = 0
    raw_hash = hashlib.sha256()
    f = unsparsify if partition['sparse'] else noop
    for chunk in f(downloader):
      raw_hash.update(chunk)
      out.write(chunk)
      if pace is not None:
        pace(out, len(chunk))
      p = int(out.tell() / partition['size'] * 100)
      if p != last_p:
        last_p = p
        print(f"Installing {partition['name']}: {p}", flush=True)

    if raw_hash.hexdigest().lower() != partition['hash_raw'].lower():
      raise Exception(f"Raw hash mismatch '{raw_hash.hexdigest().lower()}'")

    if downloader.sha256.hexdigest().lower() != partition['hash'].lower():
      raise Exception("Uncompressed hash mismatch")

    if out.tell() != partition['size']:
      raise Exception("Uncompressed size mismatch")

    os.sync()


def flash_partition(target_slot_number: int, partition: dict, cloudlog, standalone=False, pace: Callable[[IO[bytes], int], None] | None = None):
  cloudlog.info(f"Downloading and writing {partition['name']}")

  if verify_partition(target_slot_number, partition):
    cloudlog.info(f"Already flashed {partition['name']}")
    return

  # Clear hash before flashing in case we get interrupted
  full_check = partition['full_check']
  if not full_check:
    clear_partition_hash(target_slot_number, partition)

  path = get_partition_path(target_slot_number, partition)

  local = ahead_image(partition['url'])
  try:
    extract_compressed_image(target_slot_number, partition, cloudlog, pace)
  except Exception:
    if local is None or pace is not None:  # update_ahead.py's: it downloads it again itself
      raise
    # TOP: not what the manifest says, or cut short: from the internet, as without it
    cloudlog.exception(f"the image of {partition['name']} that was downloaded ahead isn't right")
    os.unlink(local)
    extract_compressed_image(target_slot_number, partition, cloudlog)

  # Write hash after successful flash
  if not full_check:
    with open(path, 'wb+') as out:
      out.seek(partition['size'])
      out.write(partition['hash_raw'].lower().encode())


# TOP (F-10): how often --swap flashes a slot that still doesn't verify, and how often abctl gets to make it the boot
# slot, before agnos.py gives up (exit 1). Both used to go on forever: the device stayed at the boot logo for good, with
# a ~1 GB download each time. launch_chffrplus.sh's agnos_flash runs it a few times, then boots the AGNOS it has
FLASH_TRIES = 3
SWAP_TRIES = 10


def swap(manifest_path: str, target_slot_number: int, cloudlog) -> None:
  update = load_manifest(manifest_path)
  for partition in update:
    if not partition.get('full_check', False):
      clear_partition_hash(target_slot_number, partition)

  for _ in range(SWAP_TRIES):
    out = subprocess.check_output(f"abctl --set_active {target_slot_number}", shell=True, stderr=subprocess.STDOUT, encoding='utf8')
    if ("No such file or directory" not in out) and ("lun as boot lun" in out):
      cloudlog.info(f"Swap successful {out}")
      return
    cloudlog.error(f"Swap failed {out}")
    time.sleep(1)
  raise RuntimeError(f"couldn't make slot {target_slot_number} the boot slot after {SWAP_TRIES} tries")


def flash_and_swap(manifest_path: str, target_slot_number: int, cloudlog, tries: int = FLASH_TRIES) -> bool:
  """--swap: flash until the slot verifies, at most `tries` times, then make it the boot slot. False if it never
  verified (TOP, F-10)."""
  flashes = 0
  while not verify_agnos_update(manifest_path, target_slot_number):
    if flashes >= tries:
      cloudlog.error(f"AGNOS still doesn't verify after {flashes} flashes, giving up")
      return False
    cloudlog.error("Verification failed. Flashing AGNOS")
    flash_agnos_update(manifest_path, target_slot_number, cloudlog, standalone=True)
    flashes += 1

  cloudlog.warning(f"Verification succeeded. Swapping to slot {target_slot_number}")
  swap(manifest_path, target_slot_number, cloudlog)
  return True


def flash_agnos_update(manifest_path: str, target_slot_number: int, cloudlog, standalone=False) -> None:
  update = load_manifest(manifest_path)

  cloudlog.info(f"Target slot {target_slot_number}")

  # set target slot as unbootable
  subprocess.run(f"abctl --set_unbootable {target_slot_number}", shell=True)

  for partition in update:
    success = False

    for retries in range(10):
      try:
        flash_partition(target_slot_number, partition, cloudlog, standalone)
        success = True
        break

      except requests.exceptions.RequestException:
        cloudlog.exception("Failed")
        cloudlog.info(f"Failed to download {partition['name']}, retrying ({retries})")
        time.sleep(10)

    if not success:
      cloudlog.info(f"Failed to flash {partition['name']}, aborting")
      raise Exception("Maximum retries exceeded")

  cloudlog.info(f"AGNOS ready on slot {target_slot_number}")


def verify_agnos_update(manifest_path: str, target_slot_number: int) -> bool:
  update = load_manifest(manifest_path)
  return all(verify_partition(target_slot_number, partition) for partition in update)


def parse_args(argv=None):
  import argparse
  parser = argparse.ArgumentParser(description="Flash and verify AGNOS update",
                                   formatter_class=argparse.ArgumentDefaultsHelpFormatter)

  parser.add_argument("--verify", action="store_true", help="Verify and perform swap if update ready")
  parser.add_argument("--swap", action="store_true", help="Verify and perform swap, downloads if necessary")
  # TOP: launch_chffrplus.sh's agnos_flash runs it with 1 and retries itself (a few times a boot), so the two don't
  # multiply: 6 runs of 3 flashes were up to 18 downloads behind the boot logo
  parser.add_argument("--flash-tries", type=int, default=FLASH_TRIES, help="--swap: flashes at most, while it doesn't verify")
  parser.add_argument("manifest", help="Manifest json")
  return parser.parse_args(argv)


def main(argv=None) -> int:
  """the exit status (TOP: a function, so the tests can see what --flash-tries gets to)"""
  import logging

  args = parse_args(argv)

  logging.basicConfig(level=logging.INFO)
  logger = logging.getLogger("agnos")

  target_slot_number = get_target_slot_number()
  if args.verify:
    if verify_agnos_update(args.manifest, target_slot_number):
      swap(args.manifest, target_slot_number, logger)
      return 0
    return 1
  elif args.swap:
    return 0 if flash_and_swap(args.manifest, target_slot_number, logger, tries=max(args.flash_tries, 1)) else 1
  else:
    flash_agnos_update(args.manifest, target_slot_number, logger, standalone=True)
    return 0


if __name__ == "__main__":
  sys.exit(main())
