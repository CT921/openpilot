#!/usr/bin/env python3
import ast
from itertools import chain
import json
import os
import re
import tempfile
from openpilot.common.basedir import BASEDIR
from openpilot.system.ui.lib.multilang import SYSTEM_UI_DIR, TRANSLATIONS_DIR, UI_DIR, multilang
from openpilot.selfdrive.ui.translations.potools import POEntry, extract_strings, generate_pot, merge_po, init_po

LANGUAGES_FILE = os.path.join(str(TRANSLATIONS_DIR), "languages.json")
POT_FILE = os.path.join(str(TRANSLATIONS_DIR), "app.pot")
# TOP: alert texts the UI shows with tr()
OFFROAD_ALERTS_FILE = os.path.join("openpilot", "selfdrive", "selfdrived", "alerts_offroad.json")
EVENTS_FILE = os.path.join("openpilot", "selfdrive", "selfdrived", "events.py")
# TOP: the fleet manager's pages, in the phone's language: tr() in its .py files and {{ tr("...") }} in its templates
FLEETMANAGER_DIR = os.path.join("openpilot", "system", "fleetmanager")
# what events.py's *_alert functions call the texts they make
SHOWN_NAMES = ("text", "title", "msg", "message", "angles", "vals", "alert_2_str")
# TOP's own alerts are written in Traditional Chinese in events.py, shown so in every language but this one
SIMPLIFIED = "zh-CHS"
TEMPLATE_TR_RE = re.compile(r'tr\("((?:[^"\\]|\\.)*)"\)')


def alert_texts() -> list[tuple[str, str]]:
  """(text, file) of the offroad alerts and of the onroad alerts' literal texts in events.py"""
  texts = []
  with open(os.path.join(BASEDIR, OFFROAD_ALERTS_FILE), encoding='utf-8') as f:
    texts += [(alert.get("text", ""), OFFROAD_ALERTS_FILE) for alert in json.load(f).values()]

  with open(os.path.join(BASEDIR, EVENTS_FILE), encoding='utf-8') as f:
    tree = ast.parse(f.read())
  texts += [(node.value, EVENTS_FILE) for node in shown_nodes(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str)]

  # already-Chinese TOP texts need no translation, but to Simplified Chinese (chinese_alert_texts)
  return [(text, file) for text, file in texts if text.strip() and text.isascii()]


def has_hanzi(text: str) -> bool:
  return any("\u4e00" <= c <= "\u9fff" for c in text)


def chinese_alert_texts() -> list[str]:
  """TOP: all of events.py's texts in Traditional Chinese, those with values in them (f"") as templates: 調整至 {} {} 速限"""
  with open(os.path.join(BASEDIR, EVENTS_FILE), encoding='utf-8') as f:
    tree = ast.parse(f.read())
  filled = [node for node in ast.walk(tree) if isinstance(node, ast.JoinedStr)]
  parts = {id(part) for node in filled for part in ast.walk(node)}
  docstrings = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Expr)}
  texts = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and isinstance(node.value, str) and
           id(node) not in parts | docstrings]
  texts += ["".join(str(part.value) if isinstance(part, ast.Constant) else "{}" for part in node.values) for node in filled]
  return list(dict.fromkeys(text for text in texts if has_hanzi(text)))


def alert_templates() -> list[str]:
  """events.py's texts with values in them, f"" there: "Drive above {} to engage" (alert_renderer.py's ALERT_TEMPLATES)"""
  with open(os.path.join(BASEDIR, EVENTS_FILE), encoding='utf-8') as f:
    tree = ast.parse(f.read())
  templates = []
  for node in shown_nodes(tree):
    if isinstance(node, ast.JoinedStr):
      text = "".join(str(part.value) if isinstance(part, ast.Constant) else "{}" for part in node.values)
      if not has_hanzi(text):  # chinese_alert_texts()
        templates.append(text)
  return templates


def shown_nodes(tree: ast.AST) -> list[ast.expr]:
  """what events.py's alerts show: text1 and text2 of its *Alert(...) and *_alert(...) calls, and what the *_alert functions
  assign first (text = "...", title = "...")"""
  nodes: list[ast.expr] = []
  for node in ast.walk(tree):
    if isinstance(node, ast.Call):
      name = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
      if name.lower().endswith("alert"):
        nodes += [*node.args[:2], *(k.value for k in node.keywords if k.arg in ("alert_text_1", "alert_text_2"))]
    elif isinstance(node, ast.FunctionDef) and node.name.endswith("_alert"):
      nodes += [n.value for n in ast.walk(node) if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in SHOWN_NAMES for t in n.targets)]
  return nodes


def template_texts() -> list[tuple[str, str]]:
  """(text, file) of {{ tr("...") }} in the fleet manager's templates"""
  texts = []
  templates = os.path.join(FLEETMANAGER_DIR, "templates")
  for name in sorted(os.listdir(os.path.join(BASEDIR, templates))):
    if name.endswith(".html"):
      with open(os.path.join(BASEDIR, templates, name), encoding="utf-8") as f:
        # the string literal's escapes, without turning UTF-8 text into Latin-1 (unicode_escape would)
        texts += [(ast.literal_eval(f'"{text}"'), os.path.join(templates, name)) for text in TEMPLATE_TR_RE.findall(f.read())]
  return texts


def add_alert_texts(entries: list[POEntry]) -> None:
  seen = {e.msgid: e for e in entries}
  for text, file in alert_texts() + template_texts():
    if text not in seen:
      seen[text] = POEntry(msgid=text)
      entries.append(seen[text])
    if f"{file}:1" not in seen[text].source_refs:
      seen[text].source_refs.append(f"{file}:1")


def source_files() -> list[str]:
  """the .py files whose tr(), trn() and tr_noop() texts go into the .po files"""
  files = []
  for root, _, filenames in chain(os.walk(SYSTEM_UI_DIR),
                                  os.walk(os.path.join(str(UI_DIR), "widgets")),
                                  os.walk(os.path.join(str(UI_DIR), "layouts")),
                                  os.walk(os.path.join(str(UI_DIR), "onroad")),
                                  os.walk(os.path.join(str(UI_DIR), "mici")),  # TOP: C4's UI
                                  os.walk(os.path.join(str(UI_DIR), "lib")), os.walk(os.path.join(str(UI_DIR), "body")),  # TOP
                                  os.walk(os.path.join(BASEDIR, "top", "system", "opview_api")),  # TOP: opview app API
                                  os.walk(os.path.join(BASEDIR, FLEETMANAGER_DIR))):  # TOP: the fleet manager
    if os.sep + "tests" in root:
      continue
    for filename in filenames:
      if filename.endswith(".py"):
        files.append(os.path.relpath(os.path.join(root, filename), BASEDIR))
  return files


def source_entries(language: str = "") -> list[POEntry]:
  """every text to translate, as the sources have them now"""
  entries = extract_strings(source_files(), BASEDIR)
  add_alert_texts(entries)
  if language == SIMPLIFIED:
    entries += [POEntry(msgid=text, source_refs=[f"{EVENTS_FILE}:1"]) for text in chinese_alert_texts()]
  return entries


def update_translations():
  # Extract translatable strings and generate .pot template
  generate_pot(source_entries(), POT_FILE)

  # Generate/update translation files for each language
  for name in multilang.languages.values():
    po_file = os.path.join(str(TRANSLATIONS_DIR), f"app_{name}.po")
    with tempfile.TemporaryDirectory() as folder:
      pot_file = POT_FILE
      if name == SIMPLIFIED:
        pot_file = os.path.join(folder, "app.pot")
        generate_pot(source_entries(name), pot_file)
      if os.path.exists(po_file):
        merge_po(po_file, pot_file)
      else:
        init_po(pot_file, po_file, name)


if __name__ == "__main__":
  update_translations()
