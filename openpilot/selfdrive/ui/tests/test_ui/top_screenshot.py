"""TOP: save what raylib has drawn this frame as a PNG.

raylib draws on the CPU, its screen's rows are bottom up. raylib_nb binds no export_image, so the PNG is written here.
"""
import struct
import zlib

import numpy as np
import raylib_nb as rl


def _chunk(kind: bytes, data: bytes) -> bytes:
  return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)


def write_png(path: str, rgba: np.ndarray) -> None:
  height, width, channels = rgba.shape
  assert channels == 4 and rgba.dtype == np.uint8
  # every row starts with filter type 0 (none)
  rows = np.concatenate([np.zeros((height, 1), dtype=np.uint8), rgba.reshape(height, width * 4)], axis=1)
  png = b"\x89PNG\r\n\x1a\n"
  png += _chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))  # 8 bit RGBA
  png += _chunk(b"IDAT", zlib.compress(rows.tobytes(), 6))
  png += _chunk(b"IEND", b"")
  with open(path, "wb") as f:
    f.write(png)


def save_screen(path: str) -> None:
  write_png(path, np.ascontiguousarray(rl.cpu.screen()[::-1]))
