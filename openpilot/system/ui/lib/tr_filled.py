"""
TOP: translations of text that isn't written out where it's shown: it comes with its values already in it, from another
process (the driving alerts of events.py, the boot screens) or from a param (the updater's date).
"""
import re
from functools import cache, lru_cache

from openpilot.system.ui.lib.multilang import multilang, tr, tr_noop

MONTHS = (tr_noop("Jan"), tr_noop("Feb"), tr_noop("Mar"), tr_noop("Apr"), tr_noop("May"), tr_noop("Jun"),
          tr_noop("Jul"), tr_noop("Aug"), tr_noop("Sep"), tr_noop("Oct"), tr_noop("Nov"), tr_noop("Dec"))
DATE_RE = re.compile(r"([A-Z][a-z]{2}) 0?(\d{1,2})")


@cache
def _pattern(template: str) -> re.Pattern[str]:
  return re.compile("(.+?)".join(re.escape(part) for part in template.split("{}")), re.DOTALL)


@lru_cache(maxsize=128)
def _filled(text: str, templates: tuple[str, ...], _language: str) -> str:
  translated = tr(text)
  if translated != text:
    return translated
  for template in templates:
    match = _pattern(template).fullmatch(text)
    if match is not None:
      return tr(template).format(*(tr(value) for value in match.groups()))
  return text


def tr_filled(text: str, templates: tuple[str, ...]) -> str:
  """"Drive above 40 km/h to engage" by its template's translation, "Drive above {} to engage", tr_noop() in `templates`.
  The text itself if it has a translation, or as it is with neither"""
  return _filled(text, templates, multilang.language) if text else text


def tr_date(date: str) -> str:
  """"Dec 23" (strftime's %b %d, of the version's date)"""
  match = DATE_RE.fullmatch(date)
  if match is None or match[1] not in MONTHS:
    return date
  return tr("{month} {day}").format(month=tr(match[1]), day=match[2])


def tr_description(description: str) -> str:
  """"0.11.3 / map / 1619a96 / Dec 23": the updater's UpdaterCurrentDescription, UpdaterNewDescription"""
  rest, separator, date = description.rpartition(" / ")
  return rest + separator + tr_date(date)
