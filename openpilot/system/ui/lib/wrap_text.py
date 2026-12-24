import re
from collections.abc import Sequence
import raylib_nb as rl
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.lib.application import font_fallback


def _break_long_word(font: rl.Font, word: str, font_size: int, max_width: float, spacing: float = 0) -> list[str]:
  if not word:
    return []

  parts = []
  remaining = word

  while remaining:
    if measure_text_cached(font, remaining, font_size, spacing).x <= max_width:
      parts.append(remaining)
      break

    # Binary search for the longest substring that fits
    left, right = 1, len(remaining)
    best_fit = 1

    while left <= right:
      mid = (left + right) // 2
      substring = remaining[:mid]
      width = measure_text_cached(font, substring, font_size, spacing).x

      if width <= max_width:
        best_fit = mid
        left = mid + 1
      else:
        right = mid - 1

    # Add the part that fits
    parts.append(remaining[:best_fit])
    remaining = remaining[best_fit:]

  return parts


# TOP: Chinese, Japanese and Korean text breaks between any two characters, but not before closing punctuation
# (full-width comma, period, parenthesis) or after opening punctuation
_CJK = "\u2e80-\u9fff\uac00-\ud7af\uf900-\ufaff\ufe30-\ufe4f\uff00-\uffef"
_CJK_TOKEN_RE = re.compile(f"[（「『《〈]*[{_CJK}][，。、！？：；）」』》〉]*|[^{_CJK}]+")
_CJK_RE = re.compile(f"[{_CJK}]")


def _tokens(words: Sequence[str]) -> list[tuple[str, bool]]:
  """(token, space before it): the words, with CJK text split where a line can break"""
  tokens = []
  for word in words:
    parts = _CJK_TOKEN_RE.findall(word) if _CJK_RE.search(word) else [word]
    tokens += [(part, i == 0) for i, part in enumerate(parts)]
  return tokens


def _join(tokens: list[tuple[str, bool]]) -> str:
  return "".join((" " if space and i else "") + token for i, (token, space) in enumerate(tokens))


_cache: dict[int, list[str]] = {}


def wrap_text(font: rl.Font, text: str, font_size: int, max_width: float, spacing: float = 0) -> list[str]:
  font = font_fallback(font, text)
  spacing = round(spacing, 4)
  key = hash((font.texture.id, text, font_size, max_width, spacing))
  if key in _cache:
    return _cache[key]

  if not text or max_width <= 0:
    return []

  # Split text by newlines first to preserve explicit line breaks
  paragraphs = text.split('\n')
  all_lines: list[str] = []

  for paragraph in paragraphs:
    # Handle empty paragraphs (preserve empty lines)
    if not paragraph.strip():
      all_lines.append("")
      continue

    # Process each paragraph separately
    words = paragraph.split()
    if not words:
      all_lines.append("")
      continue

    lines: list[str] = []
    current_line: list[tuple[str, bool]] = []

    for word, space in _tokens(words):
      word_width = measure_text_cached(font, word, font_size, spacing).x

      # Check if word alone exceeds max width (need to break the word)
      if word_width > max_width:
        # Finish current line if it has content
        if current_line:
          lines.append(_join(current_line))
          current_line = []

        # Break the long word into parts
        lines.extend(_break_long_word(font, word, font_size, max_width, spacing))
        continue

      # Measure the actual joined string to get accurate width (accounts for kerning, etc.)
      test_line = _join(current_line + [(word, space)])
      test_width = measure_text_cached(font, test_line, font_size, spacing).x

      # Check if word fits on current line
      if test_width <= max_width:
        current_line.append((word, space))
      else:
        # Start new line with this word
        if current_line:
          lines.append(_join(current_line))
        current_line = [(word, space)]

    # Add remaining words
    if current_line:
      lines.append(_join(current_line))

    # Add all lines from this paragraph
    all_lines.extend(lines)

  _cache[key] = all_lines
  return all_lines
