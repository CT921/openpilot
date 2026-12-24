"""
QR code to the fleetmanager's home page: navigation (the destination) and the recordings (raylib port of TOP's Qt
MyFootagePopup, which went to the recordings).
"""
import time

import raylib_nb as rl

from openpilot.common.params import Params
from openpilot.common.qrcode import make_texture
from openpilot.common.swaglog import cloudlog
from openpilot.common.hardware import HARDWARE
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.multilang import tr, tr_noop
from openpilot.system.ui.lib.wrap_text import wrap_text
from openpilot.system.ui.widgets import Widget
from openpilot.system.ui.widgets.button import IconButton
from openpilot.top.system.opview_api.pairing import pairing_code

FLEETMANAGER_PORT = 8082
# s, how often the IP is re-read while the QR code is on screen: Wi-Fi can connect or change networks after
# the page opened. Not every frame though. Opening the page always re-reads it.
IP_REFRESH_INTERVAL = 3.0

PAIRING_CODE_TEXT = tr_noop("Pairing code: {}")
PAGE_DESCRIPTION = tr_noop("Set the navigation destination, and watch or download the recordings of the device's cameras")


def fleetmanager_url() -> str:
  """fleetmanager home page on the device's current IP, empty when not on a network: navigation and the recordings
  (Device > Navigation & DashCam, on the comma four too)"""
  ip = HARDWARE.get_ip_address() or ""
  return f"http://{ip}:{FLEETMANAGER_PORT}/" if ip and ip != "--" else ""


def qr_url(url: str, code: str) -> str:
  """what the QR code opens: with the pairing code, whoever scans it stands in front of the device"""
  return f"{url}?token={code}"


def make_qr_texture(data: str, inverted: bool = False) -> "rl.Texture | None":
  """Black on white with a quiet zone, or inverted: white on black without one (mici)"""
  try:
    return make_texture(data, inverted)
  except Exception:
    cloudlog.exception("QR code generation failed")
    return None


class FootageDialog(Widget):
  def __init__(self):
    super().__init__()
    self._qr_texture: rl.Texture | None = None
    self._url = ""
    self._code = ""
    self._last_refresh = float('-inf')
    self._regenerate = True
    self._close_btn = IconButton(gui_app.texture("icons/close.png", 80, 80))
    self._close_btn.set_click_callback(gui_app.pop_widget)

  def show_event(self):
    super().show_event()
    # the settings page keeps this dialog for the whole boot: every time it opens, read the current IP and
    # generate a new QR code, so it never shows one (or "connect to Wi-Fi") left over from an earlier network
    self._regenerate = True
    self._last_refresh = float('-inf')

  def _refresh(self):
    url, code = fleetmanager_url(), pairing_code(Params())
    if (url, code) == (self._url, self._code) and self._qr_texture is not None and not self._regenerate:
      return
    self._regenerate = False
    self._url, self._code = url, code
    self._unload()
    if not url:
      return

    self._qr_texture = make_qr_texture(qr_url(url, code))

  def _unload(self):
    if self._qr_texture is not None and self._qr_texture.id != 0:
      rl.unload_texture(self._qr_texture)
    self._qr_texture = None

  def _render(self, rect: rl.Rectangle) -> int:
    rl.clear_background(rl.Color(224, 224, 224, 255))

    now = time.monotonic()
    if now - self._last_refresh >= IP_REFRESH_INTERVAL:
      self._refresh()
      self._last_refresh = now

    margin = 70
    content = rl.Rectangle(rect.x + margin, rect.y + margin, rect.width - 2 * margin, rect.height - 2 * margin)
    y = content.y

    close_size, pad = 80, 20
    self._close_btn.render(rl.Rectangle(content.x - pad, y - pad, close_size + pad * 2, close_size + pad * 2))
    y += close_size + 40

    left_width = int(content.width * 0.5 - 15)
    font = gui_app.font(FontWeight.NORMAL)
    title = wrap_text(font, tr(PAGE_DESCRIPTION), 75, left_width)
    rl.draw_text_ex(font, "\n".join(title), rl.Vector2(content.x, y), 75, 0.0, rl.BLACK)
    y += len(title) * 75 + 60

    bold = gui_app.font(FontWeight.BOLD)
    if self._url:
      hint = "\n".join((tr("Scan the QR code with a phone on the same network as the device, or open:"), self._url,
                        tr(PAIRING_CODE_TEXT).format(self._code)))
    else:
      hint = tr("Connect the device to Wi-Fi (or your phone's hotspot) to open the page.")
    hint_lines = wrap_text(bold, hint, 47, left_width)
    rl.draw_text_ex(bold, "\n".join(hint_lines), rl.Vector2(content.x, y), 47, 0.0, rl.BLACK)

    right_width = content.width // 2 - 20
    qr_size = min(right_width, content.height) - 40
    qr_rect = rl.Rectangle(content.x + left_width + 40 + (right_width - qr_size) // 2, content.y, qr_size, qr_size)
    if self._qr_texture is not None:
      rl.draw_texture_pro(self._qr_texture, rl.Rectangle(0, 0, self._qr_texture.width, self._qr_texture.height),
                          qr_rect, rl.Vector2(0, 0), 0, rl.WHITE)
    else:
      rl.draw_rectangle_rounded(qr_rect, 0.1, 20, rl.Color(240, 240, 240, 255))
    return -1

  def __del__(self):
    self._unload()
