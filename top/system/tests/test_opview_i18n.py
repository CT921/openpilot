"""TOP: the opview API's and the fleet manager's language from the phone's Accept-Language (i18n.resolve_language)"""
import time
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.system.opview_api import i18n


class TestResolveLanguage(OpenpilotTestCase):
  def resolve(self, accept, query=None, device="en"):
    with mock.patch.object(i18n, "Params") as params:
      params.return_value.get.return_value = device
      return i18n.resolve_language(query, accept)

  def test_chinese_scripts_and_regions(self):
    for accept, lang in (("zh-TW,zh;q=0.9", "zh-CHT"), ("zh-Hant-TW", "zh-CHT"), ("zh-HK", "zh-CHT"), ("zh", "zh-CHT"),
                         ("zh-CN,zh;q=0.9", "zh-CHS"), ("zh-Hans-CN", "zh-CHS"), ("zh-Hans", "zh-CHS"), ("zh-SG", "zh-CHS")):
      assert self.resolve(accept) == lang, accept

  def test_other_languages(self):
    assert self.resolve("pt-BR,pt;q=0.9") == "pt-BR"
    assert self.resolve("de-DE,de;q=0.9") == "de"
    assert self.resolve("ja-JP") == "ja"
    assert self.resolve("en-US,en;q=0.9") == "en"

  def test_by_preference(self):
    for accept, lang in (("en;q=0.5,zh-TW;q=0.9", "zh-CHT"), ("en;q=0,ja", "ja"), ("ko;q=0.8,ja;q=0.8", "ko"), ("de; q=0.7, fr", "fr"),
                         ("ja;q=x,ko;q=0.1", "ko"), ("ja;q=nan,ko;q=0.1", "ko"), ("th;v=1,ja", "th"), (";q=1,,ja", "ja")):
      assert self.resolve(accept) == lang, accept
    assert self.resolve("ja;q=0", device="ko") == "ko"

  def test_a_header_made_to_be_slow(self):
    # webrtcd's limit for a header is 64 kB: every start of a tag of 30,000 parts was made and looked up
    tag = "-".join(["x"] * 30_000)
    t0 = time.perf_counter()
    assert self.resolve(tag, device="zh-CHT") == "zh-CHT" and self.resolve("a," * 30_000, device="ja") == "ja"
    assert time.perf_counter() - t0 < 0.05
    assert self.resolve("zh-Hans-CN-x-private") == "zh-CHS"

  def test_query_then_device(self):
    assert self.resolve("en-US", query="zh-CHT") == "zh-CHT"
    assert self.resolve("xx-YY", device="zh-CHT") == "zh-CHT"
    assert self.resolve("", device="main_ko") == "ko"
    assert self.resolve(None, device="nope") == "en"
