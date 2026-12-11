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
import signal
import time
from typing import NoReturn

AGNOS_MODEM = "/usr/comma/modem.py"
# modem settings that stay off on a comma three. AGNOS's service may only send them from _configure_modem
SETTINGS = ("usbnet", "qcautoconnect", "QSIMDET", "QSIMSTAT")
FILTERED = "_configure_modem"
# what this builds on
MODEM_METHODS = ("__init__", "_initialize", "_read_identity", FILTERED, "_at", "_atv", "run", "stop")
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
    if isinstance(n, ast.Constant) and isinstance(n.value, str) and any(s in n.value for s in SETTINGS) \
       and where != f"Modem.{FILTERED}":
      problems.append(f"{where} sets {n.value!r}")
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
      self._restore_tried = False

    def _reset_modem(self) -> bool:
      """True once the modem is gone for the reset, else init would talk to the old one"""
      self._at("AT+CFUN=1,1")
      for _ in range(100):
        if not os.path.exists(agnos.AT_PORT):
          return True
        time.sleep(0.1)
      return False

    def _restore_tici_modem(self) -> bool:
      """Undo what AGNOS 20.7's service left: ECM and SIM detection, in one reset, once. True when there's nothing
      to undo (or it can't be told)."""
      if self._restore_tried:
        return True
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
      self._restore_tried = True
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
        if any(s in cmd for s in SETTINGS):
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
