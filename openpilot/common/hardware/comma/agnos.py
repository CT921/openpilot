#!/usr/bin/env python3
import sys
import hashlib
import json
import lzma
import os
import struct
import subprocess
import time
from collections.abc import Generator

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


def check_hardware() -> None:
  # TOP (as StarPilot): on any other AGNOS device (no model, a comma device after the four) the boot chain could be
  # anything, so no AGNOS from here. launch_chffrplus.sh keeps the AGNOS it has. A PC (no /AGNOS) goes on: tests, tools
  if not os.path.isfile(AGNOS_MARKER):
    return
  model = device_model()
  if model not in KNOWN_MODELS:
    raise Exception(f"unknown hardware ({model or 'no model'}), not a comma three, 3X or four: refusing to flash AGNOS")


def load_manifest(manifest_path: str) -> list[dict]:
  check_hardware()
  with open(manifest_path) as f:
    update: list[dict] = json.load(f)
  if not is_tici():
    return update
  # a comma three AGNOS as it is (12.8, e.g. switching to a -c3 branch): nothing to replace
  if any(p["name"] == "abl" and p.get("hash_raw") == TICI_ABL for p in update):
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
  # the stock abl is built for the comma 3X/four: whichever AGNOS this is, the tici manifest must not carry it
  stock_abl = {p.get("hash_raw") for p in update if p["name"] == "abl"}
  update = [overrides.get(p["name"], p) for p in update]
  bad = [p["name"] for p in update if p["name"] == "abl" and p.get("hash_raw") in (INCOMPATIBLE_TICI_ABL | stock_abl)]
  if bad:
    raise Exception(f"{bad} would not boot a comma three, refusing to flash AGNOS on tici")
  return update


class StreamingDecompressor:
  def __init__(self, url: str) -> None:
    self.buf = b""

    self.req = requests.get(url, stream=True, headers={'Accept-Encoding': 'identity'}, timeout=60)
    self.it = self.req.iter_content(chunk_size=1024 * 1024)
    self.decompressor = lzma.LZMADecompressor(format=lzma.FORMAT_AUTO)
    self.eof = False
    self.sha256 = hashlib.sha256()

  def read(self, length: int) -> bytes:
    while len(self.buf) < length and not self.eof:
      if self.decompressor.needs_input:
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
      # TODO: yield in smaller chunks. Yielding only block_sz is too slow. Largest observed data chunk is 252 MB.
      yield f.read(out_blocks * block_sz)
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


def extract_compressed_image(target_slot_number: int, partition: dict, cloudlog):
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


def flash_partition(target_slot_number: int, partition: dict, cloudlog, standalone=False):
  cloudlog.info(f"Downloading and writing {partition['name']}")

  if verify_partition(target_slot_number, partition):
    cloudlog.info(f"Already flashed {partition['name']}")
    return

  # Clear hash before flashing in case we get interrupted
  full_check = partition['full_check']
  if not full_check:
    clear_partition_hash(target_slot_number, partition)

  path = get_partition_path(target_slot_number, partition)

  extract_compressed_image(target_slot_number, partition, cloudlog)

  # Write hash after successful flash
  if not full_check:
    with open(path, 'wb+') as out:
      out.seek(partition['size'])
      out.write(partition['hash_raw'].lower().encode())


def swap(manifest_path: str, target_slot_number: int, cloudlog) -> None:
  update = load_manifest(manifest_path)
  for partition in update:
    if not partition.get('full_check', False):
      clear_partition_hash(target_slot_number, partition)

  while True:
    out = subprocess.check_output(f"abctl --set_active {target_slot_number}", shell=True, stderr=subprocess.STDOUT, encoding='utf8')
    if ("No such file or directory" not in out) and ("lun as boot lun" in out):
      cloudlog.info(f"Swap successful {out}")
      break
    else:
      cloudlog.error(f"Swap failed {out}")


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


if __name__ == "__main__":
  import argparse
  import logging

  parser = argparse.ArgumentParser(description="Flash and verify AGNOS update",
                                   formatter_class=argparse.ArgumentDefaultsHelpFormatter)

  parser.add_argument("--verify", action="store_true", help="Verify and perform swap if update ready")
  parser.add_argument("--swap", action="store_true", help="Verify and perform swap, downloads if necessary")
  parser.add_argument("manifest", help="Manifest json")
  args = parser.parse_args()

  logging.basicConfig(level=logging.INFO)
  logger = logging.getLogger("agnos")

  target_slot_number = get_target_slot_number()
  if args.verify:
    if verify_agnos_update(args.manifest, target_slot_number):
      swap(args.manifest, target_slot_number, logger)
      sys.exit(0)
    sys.exit(1)
  elif args.swap:
    while not verify_agnos_update(args.manifest, target_slot_number):
      logger.error("Verification failed. Flashing AGNOS")
      flash_agnos_update(args.manifest, target_slot_number, logger, standalone=True)

    logger.warning(f"Verification succeeded. Swapping to slot {target_slot_number}")
    swap(args.manifest, target_slot_number, logger)
  else:
    flash_agnos_update(args.manifest, target_slot_number, logger, standalone=True)
