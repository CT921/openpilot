#!/usr/bin/env python3
"""TOP: the comma three's modem service on AGNOS 20, run in place of AGNOS's own (launch_chffrplus.sh, tici_modem_service).

AGNOS's /usr/comma/modem.py is written for the comma 3X/four. On AGNOS 20.8 it dials PPP and leaves the modem's USB
mode alone, but it turns on SIM detection (AT+QSIMDET=1,0, AT+QSIMSTAT=1) on any EG25. The comma three doesn't wire
the SIM tray's detect pin (openpilot only ever sent it to the comma 3X), so the modem takes the SIM for removed: no
cellular, on any AGNOS, as the modem keeps the setting across reboots.

This runs AGNOS's service as it is (PPP, APN, roaming, polling, /dev/shm/modem), except:
- the modem settings in SETTINGS are never sent: _configure_modem goes through, without those commands
- before the identity read, which never finishes while the SIM looks removed, it undoes what AGNOS 20.7's service
  left: ECM ("usbnet" 1, whose USB Ethernet takes the default route from Wi-Fi on an older AGNOS) and SIM detection,
  in one modem reset, once
If AGNOS's service ever sets those anywhere but _configure_modem (20.7 set ECM in its own data setup), this doesn't run
it, and the modem is left alone: no cellular, never ECM.
"""
import ast
import importlib.machinery
import importlib.util
import logging
import os
import re
import signal
import time
from typing import NoReturn

AGNOS_MODEM = "/usr/comma/modem.py"
# modem settings that stay off on a comma three. AGNOS's service may only send them from _configure_modem
SETTINGS = ("usbnet", "qcautoconnect", "QSIMDET", "QSIMSTAT")
FILTERED = "_configure_modem"
# what this builds on
MODEM_METHODS = ("__init__", "_initialize", "_read_identity", FILTERED, "_at", "_atv", "run", "stop")
# undoing what an older AGNOS left: a few modem resets at most, then go on as AGNOS (no cellular)
RESTORE_TRIES = 3
GLOBALS = ("AT_PORT",)
log = logging.getLogger("tici_modem")  # to the root logger, which main and AGNOS set up
NO_IDENTITY = {"imei": "", "iccid": "", "mcc_mnc": "", "modem_version": ""}


def _code(node: ast.AST, where: str = ""):
  """(where, node) for everything in the code, where being the class/function it's in. Docstrings aren't code."""
  for child in ast.iter_child_nodes(node):
    if isinstance(child, ast.Expr) and isinstance(child.value, ast.Constant) and isinstance(child.value.value, str):
      continue
    name = where
    if isinstance(child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
      name = f"{where}.{child.name}" if where else child.name
    yield name, child
    yield from _code(child, name)


def _mentions_setting(text: str) -> bool:
  # AT commands don't care about case
  return any(setting.upper() in text.upper() for setting in SETTINGS)


def _folded(node: ast.AST) -> str | None:
  """the string an expression builds from string constants: a constant, a + b, an f-string ({} for what's filled in)"""
  if isinstance(node, ast.Constant) and isinstance(node.value, str):
    return node.value
  if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
    left, right = _folded(node.left), _folded(node.right)
    return left + right if left is not None and right is not None else None
  if isinstance(node, ast.JoinedStr):
    return "".join(v.value if isinstance(v, ast.Constant) and isinstance(v.value, str) else "{}" for v in node.values)
  return None


# what may be sent of SETTINGS: reading them, and turning them off as this service does. Whole commands only
SETTINGS_ALLOWED = re.compile(r'AT\+QCFG="(USBNET|QCAUTOCONNECT)"(,0)?|AT\+QSIMSTAT(\?|=\?|=0)|AT\+QSIMDET(\?|=\?|=0,[01])')


def sends_setting(cmd: str) -> bool:
  """True for a command that turns one of SETTINGS on, or might. Reading them, and turning them off as this service
  does, go. TOP (F-36): each command in it on its own: one string can carry several (AT+A;+B, or lines), and
  "AT+QSIMDET=0,0;+QSIMDET=1,0" went through as one that turns detection off."""
  c = cmd.upper().replace(" ", "").replace("\t", "")
  if not _mentions_setting(c):
    return False
  for part in re.split(r"[;\r\n]+", c):
    if not part:
      continue
    part = part if part.startswith("AT") else "AT" + part
    if _mentions_setting(part) and not SETTINGS_ALLOWED.fullmatch(part):
      return True
  return False


def check_agnos_modem(src: str) -> list[str]:
  """What in AGNOS's modem service keeps this from running it. [] if nothing."""
  try:
    tree = ast.parse(src)
  except SyntaxError as e:
    return [f"can't parse it: {e}"]
  classes = {n.name: n for n in tree.body if isinstance(n, ast.ClassDef)}
  if "Modem" not in classes:
    return ["no Modem"]
  methods = {n.name for n in classes["Modem"].body if isinstance(n, ast.FunctionDef)}
  problems = [f"no Modem.{m}" for m in MODEM_METHODS if m not in methods]
  assigned = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
              for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
  problems += [f"no {g}" for g in GLOBALS if g not in assigned]
  for where, n in _code(tree):
    if where == f"Modem.{FILTERED}":
      continue
    text = _folded(n)
    if text is None or not _mentions_setting(text):
      continue
    # a command put together from pieces counts too ("AT+QSIM" + "DET=1,0"), once: not again for a piece that has it
    if not isinstance(n, ast.Constant) and any(isinstance(c, ast.Constant) and isinstance(c.value, str) and
                                               _mentions_setting(c.value) for c in ast.walk(n)):
      continue
    problems.append(f"{where} sets {text!r}")
  return problems


def load_agnos_modem(path: str = AGNOS_MODEM):
  loader = importlib.machinery.SourceFileLoader("agnos_modem", path)
  spec = importlib.util.spec_from_loader("agnos_modem", loader)
  assert spec is not None
  module = importlib.util.module_from_spec(spec)
  loader.exec_module(module)
  return module


def make_modem(agnos):
  """AGNOS's Modem class, for a comma three"""

  class TiciModem(agnos.Modem):
    def __init__(self):
      super().__init__()
      self._restore_tries = 0

    def _at(self, cmd):
      """AGNOS's, but never turning one of SETTINGS on, from anywhere, however it's written. check_agnos_modem looks
      at the source, this at what's actually sent."""
      if sends_setting(cmd):
        log.warning(f"comma three: not sending {cmd}")
        return []
      return super()._at(cmd)

    def _reset_modem(self) -> bool:
      """True once the modem is gone for the reset, else init would talk to the old one"""
      self._at("AT+CFUN=1,1")
      for _ in range(100):
        if not os.path.exists(agnos.AT_PORT):
          return True
        time.sleep(0.1)
      return False

    def _restore_tici_modem(self) -> bool:
      """Undo what AGNOS 20.7's service left: ECM and SIM detection, in one reset. Read back on the next pass, tried
      again if it didn't take, RESTORE_TRIES times at most. True when there's nothing (more) to undo, or it can't be told."""
      found, cmds = [], []
      v = self._atv('AT+QCFG="usbnet"', "+QCFG:")
      if v is not None and v.split(",")[-1].strip() != "0":
        found.append(f"usbnet {v}")
        cmds += ['AT+QCFG="usbnet",0', 'AT+QCFG="qcautoconnect",0']
      d = self._atv("AT+QSIMDET?", "+QSIMDET:")
      if d is not None and d.split(",")[0].strip() != "0":
        found.append(f"SIM detect {d}")
        cmds.append(f"AT+QSIMDET=0,{d.split(',')[1].strip() if ',' in d else '0'}")
      if not cmds:
        return True
      if self._restore_tries >= RESTORE_TRIES:
        if self._restore_tries == RESTORE_TRIES:
          log.error(f"modem still has {', '.join(found)} after {RESTORE_TRIES} resets, leaving it")
          self._restore_tries += 1
        return True
      self._restore_tries += 1
      log.warning(f"modem left with {', '.join(found)}, undoing that and resetting the modem")
      for c in cmds:
        self._at(c)
      self._reset_modem()
      return False

    def _read_identity(self):
      if not self._restore_tici_modem():
        return dict(NO_IDENTITY)
      return super()._read_identity()

    def _configure_modem(self, modem_version: str):
      """AGNOS's, without the commands for SETTINGS (SIM hot swap: not wired on the comma three)"""
      at = self._at

      def _at(cmd):
        if _mentions_setting(cmd):
          log.info(f"comma three: not sending {cmd}")
          return []
        return at(cmd)

      self._at = _at
      try:
        super()._configure_modem(modem_version)
      finally:
        self._at = at

  return TiciModem


def _idle(path: str, problems: list[str]) -> NoReturn:
  log.error(f"not running {path} on the comma three: {'; '.join(problems)}. The modem is left as it is, no cellular")
  while True:  # a service that exits is started again
    time.sleep(3600)


def main(path: str = AGNOS_MODEM):
  logging.basicConfig(level=logging.INFO, format="%(asctime)s.%(msecs)03d %(levelname)-7s modem: %(message)s",
                      datefmt="%H:%M:%S")
  try:
    with open(path) as f:
      if problems := check_agnos_modem(f.read()):
        _idle(path, problems)
  except OSError as e:
    _idle(path, [str(e)])

  m = make_modem(load_agnos_modem(path))()

  def _sig(*_):
    m.running = False

  signal.signal(signal.SIGINT, _sig)
  signal.signal(signal.SIGTERM, _sig)
  log.info(f"comma three: {path} without SIM detection")
  m.run()
  m.stop()


if __name__ == "__main__":
  main()
