"""TOP: Chinese wraps between characters (wrap_text), not only at spaces: a sentence was one long "word" that started
a line of its own and then broke wherever it ran out of room"""
from openpilot.common.test import OpenpilotTestCase
from openpilot.system.ui.lib.wrap_text import _join, _tokens


class TestWrapCjk(OpenpilotTestCase):
  def test_latin_words_unchanged(self):
    words = "plain english words here".split()
    assert _tokens(words) == [(w, True) for w in words]
    assert _join(_tokens(words)) == "plain english words here"

  def test_cjk_characters(self):
    text = "openpilot 透過觀察來學習開車。"
    tokens = _tokens(text.split())
    assert tokens[:3] == [("openpilot", True), ("透", True), ("過", False)]
    assert _join(tokens) == text

  def test_punctuation_stays_with_its_character(self):
    tokens = [t for t, _ in _tokens(["中文（繁體）。下一句，好"])]
    # no line starts with a closing mark or ends with an opening one
    assert tokens == ["中", "文", "（繁", "體）。", "下", "一", "句，", "好"]

  def test_mixed_without_spaces(self):
    tokens = _tokens(["USB-C充電器"])
    assert tokens == [("USB-C", True), ("充", False), ("電", False), ("器", False)]
    assert _join(tokens) == "USB-C充電器"

  def test_description_cards_by_sentence(self):
    # C4's setting descriptions: a card per sentence, Chinese ones too, a closing quote kept with its sentence
    from openpilot.selfdrive.ui.mici.widgets.dialog import _paragraphs
    assert _paragraphs("One sentence. Another one! Last?") == ["One sentence.", "Another one!", "Last?"]
    assert _paragraphs("第一句。第二句「引號。」第三句！") == ["第一句。", "第二句「引號。」", "第三句！"]
    assert _paragraphs("authored\ncards") == ["authored", "cards"]
