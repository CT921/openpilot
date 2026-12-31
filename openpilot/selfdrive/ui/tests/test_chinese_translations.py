"""TOP: no text of the UI's is left in English when it's in Chinese, on the comma four (mici) too, whose texts are its own.

What fails here is told how to fix in CLAUDE.md, "改畫面文字"."""
import ast
import re
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest import mock

import raylib_nb as rl

from openpilot.common.basedir import BASEDIR
from openpilot.common.esim import lpa
from openpilot.common.parameterized import parameterized
from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.mici.layouts.settings.device import device_layout
from openpilot.selfdrive.ui.mici.layouts.settings.network.esim_ui import ESIM_ERRORS
from openpilot.selfdrive.ui.mici.onroad import alert_renderer as mici_alerts
from openpilot.selfdrive.ui.onroad.alert_renderer import ALERT_TEMPLATES, Alert
from openpilot.selfdrive.ui.translations.potools import parse_po
from openpilot.selfdrive.ui.translations.update_translations import alert_templates, chinese_alert_texts, source_entries, source_files
from openpilot.system.ui import spinner, text
from openpilot.system.ui.lib.multilang import TRANSLATIONS_DIR, load_translations, multilang, tr
from openpilot.system.ui.lib.tr_filled import tr_date, tr_description, tr_filled

UI = "openpilot/selfdrive/ui"
CHINESE = ("zh-CHT", "zh-CHS")
TR = {"tr", "trn", "tr_noop"}

# the comma four's screens: its own (mici), and what it shares with the comma three's
C4_FILES = (f"{UI}/mici/", f"{UI}/body/", f"{UI}/lib/", f"{UI}/onroad/alert_renderer.py", f"{UI}/onroad/road_level.py",
            f"{UI}/layouts/settings/osm_common.py", f"{UI}/layouts/settings/top_common.py", f"{UI}/layouts/settings/common.py",
            f"{UI}/layouts/settings/speed_limit_common.py",
            "openpilot/system/ui/text.py", "openpilot/system/ui/spinner.py", "openpilot/system/ui/widgets/")
# AGNOS's own programs (setup, reset) and comma's updater, built with their text: the copies here aren't what a device runs
NOT_RUN = ("mici_setup.py", "mici_reset.py", "mici_updater.py", "tici_setup.py", "tici_reset.py", "tici_updater.py")
# text that's the same in Chinese, or isn't shown
SAME_IN_CHINESE = {
  "openpilot", "connect.comma.ai", "N/A", "Aa", "V-TSC", "M-TSC", "N-TSC", "km", "mi", "ft", "km/h", "mph", "GB", "MB",
}
NOT_TEXTS = {"[-Not selected-]"}  # CarModel's value for none, shown as "auto detect" there
PARAM_NAME = re.compile(r"[A-Z][a-z]+[A-Z]\w*")
# calls that show their text
SHOWS = re.compile(r"^(gui_label|_?draw_text(_ex)?|_text_in_rect|_text_centered|draw_note|set_(text|value|title|description)|\w*(Label|Button|Dialog|" +
                   r"Toggle|Control|Layout\w*|Card|Item)|(button|toggle|text|multiple_button)_item)$")
# calls whose text isn't shown: logs, errors for the log, commands, names of things
NOT_SHOWN = re.compile(r"^(print|debug|info|warning|error|exception|event|\w*(Error|Exception)|init_window|run|Popen|check_output|compile|match|sub|" +
                       r"texture|joinpath|join|get\w*|put\w*|remove|open|Thread|startswith|endswith|replace|split|strftime|float|new_message|" +
                       r"_run_operation|setdefault|add_argument|NamedTuple|TypeVar)$")
SAME_TEXT = ("format", "upper", "lower", "title", "strip", "elide_value")  # what they give is shown where they are
WORD = re.compile(r"[A-Za-z]{2,}")


def call_name(node: ast.Call) -> str:
  return node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""


def bare_texts(source: str) -> Iterator[tuple[int, str]]:
  """(line, text) of English that is shown, or reads like it (words with spaces), and isn't in a tr()"""
  tree = ast.parse(source)
  docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
  # not run by the UI: a file's own demo
  demo = {id(node) for node in tree.body if (isinstance(node, ast.If) and "__main__" in ast.unparse(node.test)) or
          (isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "DEMO_TEXT")}

  def walk(node: ast.AST, shown: bool) -> Iterator[tuple[int, str]]:
    if id(node) in demo:
      return
    if isinstance(node, ast.Call):
      name = call_name(node)
      if name in TR or NOT_SHOWN.match(name):
        # what a call like that is called on, or with, can be shown all the same: tr("...").format("...")
        yield from walk(node.func, False)
        return
      shown = bool(SHOWS.match(name)) or (shown and name in SAME_TEXT)
    elif isinstance(node, ast.Subscript | ast.Compare | ast.Assert | ast.Raise | ast.Import | ast.ImportFrom):
      # a key, a value compared with
      children = [node.value] if isinstance(node, ast.Subscript) else []
      for child in children:
        yield from walk(child, False)
      return
    elif isinstance(node, ast.keyword) and node.arg not in (None, "text", "text1", "text2", "title", "label", "value", "description", "hint"):
      shown = False
    elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
      text = node.value.strip()
      if text in NOT_TEXTS or PARAM_NAME.fullmatch(text):
        return
      words = [w for w in re.split(r"[\s:,()/]+", text) if WORD.search(w) and w not in SAME_IN_CHINESE]
      reads_like_text = len(re.findall(r"[A-Za-z']+", text)) > 1 and " " in text and not re.search(r"[<>{}=_$;|\\]|^[./]|\.\w{2,4}$", text)
      if words and (reads_like_text or (shown and not re.search(r"[_<>]|^[a-z]+[A-Z]|\.\w{3}$", text))):
        yield node.lineno, node.value
      return
    for child in ast.iter_child_nodes(node):
      yield from walk(child, shown)

  yield from walk(tree, False)


def c4_files() -> list[str]:
  return [f for f in source_files() if f.startswith(C4_FILES) and not f.endswith(NOT_RUN)]


class TestChineseTranslations(OpenpilotTestCase):
  @parameterized.expand(CHINESE)
  def test_every_text_is_translated(self, language: str):
    # as the sources have them, not as the .po file does: update_translations.py not run fails too
    _, entries = parse_po(Path(str(TRANSLATIONS_DIR)) / f"app_{language}.po")
    done = {e.msgid for e in entries if (all(e.msgstr_plural.values()) and e.msgstr_plural if e.is_plural else e.msgstr)}
    missing = sorted((e.msgid, e.source_refs[0]) for e in source_entries(language) if e.msgid not in done)
    assert not missing, f"app_{language}.po, without a translation: {missing}"

  def test_no_text_without_tr_on_the_comma_four(self):
    files = c4_files()
    assert len(files) > 60 and any("mici/onroad" in f for f in files) and any("mici/layouts/settings/network" in f for f in files)
    bare = [f"{f}:{line}: {text!r}" for f in files for line, text in bare_texts((Path(BASEDIR) / f).read_text(encoding="utf-8"))]
    assert not bare, "shown in English in every language, to be in tr():\n" + "\n".join(bare)

  def test_bare_texts(self):
    # the check above finds what it's for, and only that
    found = [text for _, text in bare_texts("""
class A:
  '''A docstring with words'''
  def f(self, params, ok):
    gui_label(rect, 'Waiting for route', 26)
    statuses = (('GPS fix', ok), ("carState", ok))
    gui_label(rect, f'{name}: {"yes" if ok else tr("no")}', 22)
    self.label.set_text(tr("up to date") + params.get("Version status"))
    self.label.set_text("{} account".format(tr("prime lite")))
    BigParamControl(tr("experimental mode"), "ExperimentalMode")
    cloudlog.error("this is for the log")
    if state == "not a text shown":
      raise ValueError("nor is this one")
    draw_text_ex(font, "LIMIT", pos)
    set_value(f"{speed} km/h")
""")]
    assert found == ["Waiting for route", "GPS fix", "yes", "{} account", "LIMIT"]

  def test_alerts_with_values(self):
    # f"Drive above {speed} to engage" is no text of a .po file's: shown by its template's translation
    shown = [t for t in alert_templates() if re.search(r"[A-Za-z]{3,}", t)]
    assert len(shown) > 10 and set(shown) <= set(ALERT_TEMPLATES), "events.py's, to be in alert_renderer.py's ALERT_TEMPLATES"
    chinese = {t for t in chinese_alert_texts() if "{}" in t}
    assert chinese <= set(ALERT_TEMPLATES), "events.py's, to be in alert_renderer.py's ALERT_TEMPLATES"
    assert set(ALERT_TEMPLATES) <= set(alert_templates()) | chinese, "not in events.py any more"

  def test_tops_alerts_in_simplified_chinese(self):
    # events.py has TOP's own in Traditional Chinese: 88 of them were shown so with Simplified Chinese chosen
    texts = chinese_alert_texts()
    assert len(texts) > 90 and {"Openpilot 暫時失效", "路線校正", "請加速超過 {}"} <= set(texts)
    translations = load_translations(TRANSLATIONS_DIR.joinpath("app_zh-CHS.po"))[0]
    traditional = set("煞車轉啟動駕駛設備請點過開關鍵盤錯誤檔線記憶體") - set("体")
    left = {text: translations[text] for text in texts if traditional & set(translations[text])}
    assert not left, left
    for language in ("zh-CHT", "en"):  # as they are there
      assert not set(texts) & set(load_translations(TRANSLATIONS_DIR.joinpath(f"app_{language}.po"))[0])

  def test_other_processes_texts(self):
    # made elsewhere, translated where they're shown
    messages = {*lpa.BPP_ERROR_MESSAGES.values(), *lpa.ES9P_ERROR_MESSAGES.values()}
    assert messages <= set(ESIM_ERRORS)
    for path, texts in (("openpilot/system/athena/registration.py", spinner.SPINNER_TEXTS), ("openpilot/system/manager/build.py", text.TITLES[:1]),
                        ("openpilot/system/manager/manager.py", text.TITLES[1:])):
      source = (Path(BASEDIR) / path).read_text(encoding="utf-8")
      for template in texts:
        assert re.search(re.sub(r"\\\{\\\}", r"\\{\\w+\\}", re.escape(template)), source), (path, template)


class TestTrFilled(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    self.addCleanup(setattr, multilang, "_language", multilang.language)
    self.addCleanup(multilang.setup)
    self.addCleanup(setattr, multilang, "_language", multilang.language)

  def _language(self, language: str) -> None:
    multilang._language = language
    multilang.setup()

  def test_alerts(self):
    self._language("zh-CHT")
    for shown, expected in (("Drive above 40 km/h to engage", "車速超過 40 km/h 才能啟用"), ("Driving Personality: Aggressive", "駕駛風格：積極"),
                            ("Remount Device (Pitch: 1.2°, Yaw: -3.4°)", "請重新安裝裝置（俯仰：1.2°，偏擺：-3.4°）"), ("97% full", "已使用 97%"),
                            ("Controls Mismatch", tr("Controls Mismatch")), ("controlsd, plannerd", "controlsd, plannerd"), ("", ""),
                            ("路線校正 進行中: 12%", "路線校正 進行中: 12%")):
      assert tr_filled(shown, ALERT_TEMPLATES) == expected
    assert tr("Controls Mismatch") != "Controls Mismatch"
    self._language("zh-CHS")
    assert tr_filled("Drive above 40 km/h to engage", ALERT_TEMPLATES) == "车速超过 40 km/h 才能启用"  # not the last language's
    for shown, expected in (("路線校正 進行中: 12%", "路线校正 进行中: 12%"), ("調整至 60 km/h 速限", "调整至 60 km/h 限速"),
                            ("請加速超過 25 km/h", "请加速超过 25 km/h"),
                            ("操作 RES/+ 巡航控制按鈕以啟動", "操作 RES/+ 巡航控制按钮以启动"), ("Openpilot 暫時失效", "Openpilot 暂时失效")):
      assert tr_filled(shown, ALERT_TEMPLATES) == expected
    self._language("en")
    assert tr_filled("Drive above 40 km/h to engage", ALERT_TEMPLATES) == "Drive above 40 km/h to engage"

  def test_dates(self):
    self._language("zh-CHT")
    assert tr_date("Dec 23") == "12 月 23 日" and tr_date("Jan 05") == "1 月 5 日"
    assert tr_date("") == "" and tr_date("Foo 12") == "Foo 12"
    assert tr_description("0.11.3 / map / 1619a96 / Dec 23") == "0.11.3 / map / 1619a96 / 12 月 23 日" and tr_description("") == ""
    self._language("en")
    assert tr_date("Dec 23") == "Dec 23"


class TestC4Language(OpenpilotTestCase):
  def test_only_with_the_car_off(self):
    # the UI restarts in the new language: the car may have been started while the list was open
    offroad = [True]
    with mock.patch.multiple(device_layout, LanguageDialog=mock.DEFAULT, gui_app=mock.DEFAULT, multilang=mock.DEFAULT,
                             ui_state=SimpleNamespace(is_offroad=lambda: offroad[0])) as mocks:
      mocks["multilang"].configure_mock(languages={"English": "en", "中文": "zh-CHT"}, codes={"en": "English"}, language="en")
      mocks["LanguageDialog"].return_value.get_selected_option.return_value = "中文"
      device_layout.DeviceLayoutMici._show_language_dialog(cast(Any, SimpleNamespace()))
      confirm = mocks["LanguageDialog"].call_args.kwargs["right_btn_callback"]
      offroad[0] = False
      confirm()
      assert not mocks["multilang"].change_language.called and not mocks["gui_app"].request_close.called
      offroad[0] = True
      confirm()
      mocks["multilang"].change_language.assert_called_once_with("zh-CHT")
      assert mocks["gui_app"].request_close.called


class TestC4AlertTitle(OpenpilotTestCase):
  def test_chinese_on_one_line(self):
    # "Openpilot 暫時失效", the title of every alert that says why openpilot can't engage: 失 and 效 were on two lines
    label = mock.Mock(rect=rl.Rectangle(0, 0, 0, 0), get_content_height=lambda width: 60)
    renderer = cast(Any, SimpleNamespace(_alpha_filter=SimpleNamespace(x=1), _alert_text1_label=label, _alert_text2_label=mock.Mock()))
    layout = mici_alerts.AlertLayout(rl.Rectangle(94, 0, 432, 240), None)

    def width(font, text, size, spacing=0):
      return SimpleNamespace(x=sum(1. if ord(c) >= 0x2E80 else 0.55 for c in text) * size)

    with mock.patch.object(mici_alerts, "measure_text_cached", width), mock.patch.object(mici_alerts.gui_app, "font", lambda weight: None):
      for title in ("Openpilot 暫時失效", "Openpilot 即將解除", "請立即解除"):
        mici_alerts.AlertRenderer._draw_text(renderer, Alert(text1=title), layout)
        size = label.set_font_size.call_args.args[0]
        assert width(None, title, size).x <= 432 and size >= 44, (title, size)
