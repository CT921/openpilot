"""
Translations for the opview API: the strings are the UI's (selfdrive/ui/translations/app_<lang>.po), in the phone's
language when the app asks for one (?lang= or Accept-Language), otherwise in the device's language.
"""
from functools import lru_cache

from openpilot.common.params import Params
from openpilot.system.ui.lib.multilang import TRANSLATIONS_DIR, load_translations, multilang

# Accept-Language prefixes -> UI language codes (selfdrive/ui/translations/languages.json)
_ACCEPT_LANGUAGE = {
  "zh-tw": "zh-CHT", "zh-hk": "zh-CHT", "zh-mo": "zh-CHT", "zh-hant": "zh-CHT",
  "zh-cn": "zh-CHS", "zh-sg": "zh-CHS", "zh-hans": "zh-CHS", "zh": "zh-CHT",
  "pt-br": "pt-BR", "pt": "pt-BR",
}


# read of an Accept-Language header: a browser's is some tens of characters, and each start of a tag is looked up
MAX_HEADER = 256


@lru_cache(maxsize=16)
def _translations(lang: str) -> dict[str, str]:
  try:
    return load_translations(TRANSLATIONS_DIR.joinpath(f"app_{lang}.po"))[0]
  except FileNotFoundError:
    return {}


def _by_preference(header: str) -> list[str]:
  """its tags, the most wanted first: by their q (1 without one, 0 is not wanted), else as they come"""
  tags = []
  for part in header.split(","):
    tag, *params = (p.strip().lower() for p in part.split(";"))
    q = next((p[2:].strip() for p in params if p.startswith("q=")), "1")
    try:
      weight = min(max(float(q), 0.), 1.)
    except ValueError:
      weight = 0.
    if tag and weight > 0.:
      tags.append((-weight, tag))
  return [tag for _, tag in sorted(tags, key=lambda t: t[0])]


def resolve_language(query_lang: str | None, accept_language: str | None) -> str:
  codes = set(multilang.languages.values())
  if query_lang in codes:
    return str(query_lang)
  for tag in _by_preference((accept_language or "")[:MAX_HEADER]):
    # the longest prefix first: zh-Hans-CN is zh-hans (Simplified), not zh (Traditional)
    subtags = tag.split("-")
    for prefix in ("-".join(subtags[:n]) for n in range(len(subtags), 0, -1)):
      if prefix in _ACCEPT_LANGUAGE:
        return _ACCEPT_LANGUAGE[prefix]
    if subtags[0] in codes:
      return subtags[0]
  device = str(Params().get("LanguageSetting") or "en").removeprefix("main_")
  return device if device in codes else "en"


class Translator:
  def __init__(self, lang: str):
    self.lang = lang
    self._table = {} if lang == "en" else _translations(lang)

  def __call__(self, text: str) -> str:
    return self._table.get(text, text) or text
