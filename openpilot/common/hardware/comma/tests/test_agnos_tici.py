import json
import os
import shutil
import tempfile

from openpilot.common.basedir import BASEDIR
from openpilot.common.hardware.comma import agnos
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase

# the paths the updater and launch_chffrplus.sh pass in, both symlinks to openpilot/common/hardware/comma/agnos.json
MANIFESTS = [os.path.join(BASEDIR, "openpilot/system/hardware/comma/agnos.json"),
             os.path.join(BASEDIR, "system/hardware/tici/agnos.json")]
TICI_MANIFEST = os.path.join(BASEDIR, "openpilot/common/hardware/comma", agnos.TICI_MANIFEST_NAME)
C3_BOOT_CHAIN = {
  "xbl": "e8acf2a9cc7f0ce84cb803bfea9477f765c0d7b4daf26048e59651b9e6a7bfbb",
  "xbl_config": "758552ecf92b5569677197783bf0ccb73d7f961685308e45d3276ac9dd974f85",
  "aop": "78b2287ca219a0811b3004c523fa0f4749e4d1fd92be3aba61699305b7943ad1",
  "devcfg": "f71df3a86958c093ba3969254c4db025187eef9385427f1ade946742939b43cc",
  "abl": "32a2174b5f764e95dfc54cf358ba01752943b1b3b90e626149c3da7d5f1830b6",
  "boot": "0191529aa97d90d1fa04b472d80230b777606459e1e1e9e2323c9519839827b4",
}


def load(path: str) -> list[dict]:
  with open(path) as f:
    return json.load(f)


class TestAgnosTici(OpenpilotTestCase):
  def setup_method(self):
    self.tmp = tempfile.mkdtemp()

  def teardown_method(self):
    shutil.rmtree(self.tmp)

  def _manifest(self, manifest: list[dict], tici: bool = True) -> str:
    # a branch's manifest, with or without agnos_tici.json next to it
    path = os.path.join(self.tmp, "agnos.json")
    with open(path, "w") as f:
      json.dump(manifest, f)
    if tici:
      shutil.copy(TICI_MANIFEST, os.path.join(self.tmp, agnos.TICI_MANIFEST_NAME))
    return path

  @parameterized.expand([(m,) for m in MANIFESTS], names=("manifest",))
  def test_tici_overrides(self, manifest, mocker):
    tici = {p["name"]: p for p in load(TICI_MANIFEST)}
    stock = {p["name"]: p for p in load(manifest)}
    mocker.patch.object(agnos, "is_tici", return_value=True)
    update = {p["name"]: p for p in agnos.load_manifest(manifest)}

    assert list(update) == list(stock)
    for name, p in update.items():
      assert p == (tici[name] if name in tici else stock[name])
    assert update["abl"]["hash_raw"] == agnos.TICI_ABL
    # the comma 3X/four take it as is
    mocker.patch.object(agnos, "is_tici", return_value=False)
    assert agnos.load_manifest(manifest) == load(manifest)

  def test_any_agnos_gets_the_tici_boot_chain(self, mocker):
    # a newer AGNOS (as after an upstream merge, with a new XBL) goes on a comma three with only its system
    newer = [{**p, "hash_raw": "0" * 64} if p["name"] in ("xbl", "system") else p for p in load(MANIFESTS[0])]
    mocker.patch.object(agnos, "is_tici", return_value=True)
    update = {p["name"]: p["hash_raw"] for p in agnos.load_manifest(self._manifest(newer))}
    tici = {p["name"]: p["hash_raw"] for p in load(TICI_MANIFEST)}
    assert all(update[n] == h for n, h in tici.items())
    assert update["system"] == "0" * 64

  @parameterized.expand([(m,) for m in MANIFESTS], names=("manifest",))
  def test_c3_boot_chain(self, manifest, mocker):
    # main-0.11.2 and main-0.11.3-dev put the same boot chain on a comma three, the one main-0.11.2 has run on:
    # AGNOS 19.9's xbl/xbl_config/aop/devcfg and 12.8's abl/boot. Switching between them only changes system
    mocker.patch.object(agnos, "is_tici", return_value=True)
    update = {p["name"]: p["hash_raw"] for p in agnos.load_manifest(manifest)}
    assert {n: update[n] for n in C3_BOOT_CHAIN} == C3_BOOT_CHAIN

  def test_takes_the_next_branchs_boot_chain(self, mocker):
    # switching branches from the settings runs this branch's agnos.py on the next branch's manifest: whatever its
    # agnos_tici.json pins goes on, not only abl/boot
    stock = load(MANIFESTS[0])
    path = self._manifest(stock, tici=False)
    pinned = [p for p in load(TICI_MANIFEST) if p["name"] != "xbl"]
    pinned.append({**next(p for p in stock if p["name"] == "xbl"), "hash_raw": "1" * 64})
    with open(os.path.join(self.tmp, agnos.TICI_MANIFEST_NAME), "w") as f:
      json.dump(pinned, f)
    mocker.patch.object(agnos, "is_tici", return_value=True)
    update = {p["name"]: p["hash_raw"] for p in agnos.load_manifest(path)}
    assert update["xbl"] == "1" * 64
    assert update["abl"] == agnos.TICI_ABL

  def test_tici_agnos_as_it_is(self, mocker):
    # comma's own comma three AGNOS (12.8: release-tici, -c3 branches) carries the tici abl/boot already,
    # and those branches have no agnos_tici.json
    tici = {p["name"]: p for p in load(TICI_MANIFEST)}
    native = [tici.get(p["name"], p) for p in load(MANIFESTS[0])]
    mocker.patch.object(agnos, "is_tici", return_value=True)
    assert agnos.load_manifest(self._manifest(native, tici=False)) == native

  def test_tici_abl(self):
    assert {p["hash_raw"] for p in load(TICI_MANIFEST) if p["name"] == "abl"} == {agnos.TICI_ABL}
    assert agnos.TICI_ABL not in agnos.INCOMPATIBLE_TICI_ABL

  def test_refuses_incompatible_abl(self, mocker):
    stock = load(MANIFESTS[0])
    path = self._manifest(stock, tici=False)
    # a tici manifest that slipped in the stock abl (built for the comma 3X/four)
    with open(os.path.join(self.tmp, agnos.TICI_MANIFEST_NAME), "w") as f:
      json.dump([p for p in stock if p["name"] in agnos.TICI_PARTITIONS], f)
    mocker.patch.object(agnos, "is_tici", return_value=True)
    with self.assertRaisesRegex(Exception, "would not boot a comma three"):
      agnos.load_manifest(path)

  def test_refuses_without_tici_manifest(self, mocker):
    # a branch without agnos_tici.json would put the comma 3X/four bootloader on a comma three
    mocker.patch.object(agnos, "is_tici", return_value=True)
    with self.assertRaises(FileNotFoundError):
      agnos.load_manifest(self._manifest(load(MANIFESTS[0]), tici=False))


class TestUnknownHardware(OpenpilotTestCase):
  """TOP (as StarPilot): no AGNOS on an AGNOS device that isn't a comma three, 3X or four"""

  def setup_method(self):
    self.tmp = tempfile.mkdtemp()
    self.marker = os.path.join(self.tmp, "AGNOS")
    self.model = os.path.join(self.tmp, "model")

  def teardown_method(self):
    shutil.rmtree(self.tmp)

  def _device(self, mocker, model: str | None, agnos_device: bool = True) -> None:
    if agnos_device:
      open(self.marker, "w").close()
    if model is not None:
      with open(self.model, "wb") as f:
        f.write(model.encode() + b"\0")
    mocker.patch.object(agnos, "AGNOS_MARKER", self.marker)
    mocker.patch.object(agnos, "DEVICE_MODEL", self.model)

  @parameterized.expand([("comma tizi",), ("comma mici",)], names=("model",))
  def test_3x_and_four(self, model, mocker):
    self._device(mocker, model)
    assert agnos.load_manifest(MANIFESTS[0]) == load(MANIFESTS[0])

  def test_three(self, mocker):
    self._device(mocker, "comma tici")
    update = {p["name"]: p["hash_raw"] for p in agnos.load_manifest(MANIFESTS[0])}
    assert update["abl"] == agnos.TICI_ABL

  @parameterized.expand([("",), ("comma",), ("comma tici extra",), ("comma pc",), ("comma five",), (None,)], names=("model",))
  def test_unknown(self, model, mocker):
    self._device(mocker, model)
    with self.assertRaisesRegex(Exception, "unknown hardware"):
      agnos.load_manifest(MANIFESTS[0])
    # before any partition is read or written
    verify = mocker.patch.object(agnos, "verify_partition")
    flash = mocker.patch.object(agnos, "flash_partition")
    for run in (lambda: agnos.verify_agnos_update(MANIFESTS[0], 0), lambda: agnos.swap(MANIFESTS[0], 0, None),
                lambda: agnos.flash_agnos_update(MANIFESTS[0], 0, None)):
      with self.assertRaisesRegex(Exception, "unknown hardware"):
        run()
    verify.assert_not_called()
    flash.assert_not_called()

  @parameterized.expand([("",), ("unknown",), (None,)], names=("model",))
  def test_pc(self, model, mocker):
    # no /AGNOS: tests and tools read the manifests as they are
    self._device(mocker, model, agnos_device=False)
    assert agnos.load_manifest(MANIFESTS[0]) == load(MANIFESTS[0])
