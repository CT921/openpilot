"""TOP: what else than the speed is fined for in Taiwan and where (top/mapd/tw_limits/enforcement.py), from the lists that the counties'
police publish, each in columns and words of its own, as they were in Dec 2026; and what it does with 警政署's speed cameras"""
import csv
import io
import math
import time
import zipfile
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tw_limits import build, camera_places, enforcement
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, BOTH_WAYS_UNKNOWN, BuildError
from openpilot.top.mapd.tw_limits.cameras import CameraWatch, Spot, ticket_distance
from openpilot.top.mapd.tw_limits.check import M_PER_DEG, MAX_ROWS, in_taiwan
from openpilot.top.mapd.tw_limits.enforcement import AREAS, KINDS, SPEED, kinds_in, limits_in, names_of, read, speed_cameras, ticket_kinds, way_in
from openpilot.top.mapd.tw_limits.limits import TwLimits, Way
from openpilot.top.mapd.tw_limits.sources import SOURCES

LAT, LON = 24.95, 121.25
HERE = [24950000, 121250000]


def names(text: str) -> list[str]:
  return names_of(kinds_in(text))


def csv_of(*rows, encoding="utf-8-sig") -> bytes:
  out = io.StringIO()
  csv.writer(out).writerows(rows)
  return out.getvalue().encode(encoding)


class TestWords(OpenpilotTestCase):
  def test_kinds(self):
    for text, kinds in (
      ("超速", ["speed"]), ("闖紅燈", ["redLight"]), ("測速、闖紅燈", ["speed", "redLight"]), ("超速兼闖紅燈", ["speed", "redLight"]),
      ("闖紅燈、不停讓行人、不依規定轉彎、不依標誌標線號誌指示行駛、違規停車", ["redLight", "pedestrian", "turn", "signs", "parking"]),
      ("超速、闖紅燈、違規（臨）停車、不依標誌、標線、號誌指示行駛、多車道右（左）轉彎，不先駛入外（內）側車道",
       ["speed", "redLight", "turn", "signs", "parking"]),
      ("未保持安全距離", ["distance"]), ("測速、未保安距", ["speed", "distance"]), ("未保持行車安全距離、跨越雙白線", ["distance", "laneChange"]),
      ("超速、未依規定行駛車道，偵測長度1,601.16公尺", ["speed", "signs"]), ("超速，偵測長度6,169.1公尺，速限90公里", ["speed"]), ("路口淨空", ["junction"]),
      ("大型車禁行車種", ["banned"]), ("闖紅燈、違規轉彎、砂石車禁行車種", ["redLight", "turn", "banned"]), ("未繫安全帶", ["seatbelt"]),
      ("最低速限", ["tooSlow"]), ("闖紅燈、車不讓人", ["redLight", "pedestrian"]), ("違規(臨時)停車、違規上、下客、違規攬客", ["parking"]),
      ("機車未依規定兩段左轉", ["turn"]), ("占用公車專用道", ["signs", "banned"]), ("變換車道未打方向燈", ["laneChange", "signs"]),
      # a name that isn't known here is told of all the same: nothing that ends in a fine is left out
      ("酒後駕車", ["other"]), ("闖紅燈、使用手持行動電話", ["redLight", "other"]), ("路口各項違規(不依標誌標線號誌行駛等)", ["signs"]), ("", []),
      ("-", ["other"])):
      assert names(text) == kinds, (text, names(text))
    assert len(set(KINDS.values())) == len(KINDS) and SPEED == 1

  def test_limits(self):
    for text, found in (("50", [(None, 50)]), ("50(往北)\n60(往南)", [(0, 50), (180, 60)]), ("快車道60 機慢車道40", [(None, 60)]), ("70公里", [(None, 70)]),
                        ("40(20噸以上大貨車)50(其他車種)", [(None, 50)]), ("60(小型車)", [(None, 60)]), ("-", []), ("", []), ("33", []), ("50 60", []),
                        ("南下50、北上60", [(180, 50), (0, 60)]), ("90/80", [(None, 90)]), ("60/40", [(None, 60)]), ("40/60", []),
                        # what a heavy one may, in a note on a car's limit: not the note of a heavy one's
                        ("50(大型車40)", [(None, 50)]), ("50(大型車除外)", [(None, 50)]), ("50公里(大貨車40公里)", [(None, 50)]), ("40(大型車)", []),
                        ("40(20噸以上大貨車)", []),
                        # nor a scooter's or a bus's; one that names a car too is a car's
                        ("40(機車)", []), ("60(公車)", []),
                        ("50(重車)", []), ("50(砂石車)", []), ("遊覽車、客運40", []), ("60(小客車)50(貨櫃車)", [(None, 60)]),
                        ("60(聯結車)", []), ("60(汽車)40(機車)", [(None, 60)]), ("機車40汽車60", [(None, 60)]),
                        ("70(小客車)60(聯結車)", [(None, 70)]), ("汽機車50", [(None, 50)]), ("50(機車、汽車)", [(None, 50)]), ("大型汽車40", []),
                        ("40(大型汽車)60(小型汽車)", [(None, 60)]), ("60(機車禁行)", [(None, 60)]), ("大車80/小車90", [(None, 90)])):
      assert limits_in(text) == found, (text, limits_in(text))

  def test_ways(self):
    for text, way in (("北往南", 180), ("東向西", 270), ("南北雙向", BOTH_WAYS), ("東西雙向", BOTH_WAYS + 90), ("雙向", -1), ("單向", None), ("多向", -1),
                      ("", None),
                      ("北往西", 180), ("東往北", 270), ("南、北往東", BOTH_WAYS), ("東、西往北", BOTH_WAYS + 90), ("東北往西南", 225), ("往北", 0),
                      ("北向南、東向北", -1), ("北向南、南向北", BOTH_WAYS), ("東往西、西往東", BOTH_WAYS + 90),
                      ("東行", 90), ("西行", 270), ("南下", 180), ("北上", 0), ("東行、西行", BOTH_WAYS + 90), ("南下及北上", BOTH_WAYS),
                      ("往北、往南", BOTH_WAYS), ("往北及往東", -1), ("往北、南", BOTH_WAYS), ("往東與西", BOTH_WAYS + 90), ("往南和路", None),
                      ("往北往南", BOTH_WAYS), ("往北往東", -1), ("(往東)(往西)", BOTH_WAYS + 90), ("東行、往西", BOTH_WAYS + 90), ("南下、往北", BOTH_WAYS),
                      ("東行路", None), ("北上、東行", -1)):
      assert way_in(text) == way, (text, way_in(text))


class TestRead(OpenpilotTestCase):
  def setUp(self):
    super().setUp()
    patch = mock.patch.object(enforcement, "AREAS", {})  # HERE is in 桃園 for all of them
    patch.start()
    self.addCleanup(patch.stop)

  def _one(self, name: str, header, *rows, encoding="utf-8-sig"):
    return [[row[0], row[1], names_of(row[2]), *row[3:]] for row in read(csv_of(header, *rows, encoding=encoding), name)]

  def test_each_in_its_own_columns(self):
    lat, lon = "24.95", "121.25"
    for name, header, row, found in (
      ("keelung", '設備編號,縣市,行政區,科技執法種類,"取締項目(以""、""分隔)",設置地點(路口或路段),座標緯度,座標經度,拍攝方向,速限,轄區分局,備註',
       ["1", "基隆市", "仁愛區", "路口多功能執法", "闖紅燈、違規轉彎", "忠一路與孝二路口", lat, lon, "北往南", "-", "第一分局", ""],
       [["redLight", "turn"], 0, 180, "", 0, 0, "忠一路與孝二路口"]),
      ("taipei", "編號,功能,設置路段,設置地點,緯度,經度,轄區,拍攝方向,速限-速度限制,縣市,縣市代碼",
       ["2", "測速、闖紅燈", "環河北路2段", "昌吉街口", lat, lon, "大同", "南北雙向", "50(往北)\n60(往南)", "臺北市", "63000"],
       [["speed", "redLight"], 50, 0, "", 0, 0, "環河北路2段昌吉街口"]),
      ("taipei_tech", "編號,縣市,縣市代碼,行政區,科技執法種類,取締項目,設置地點（路口或路段）,座標緯度,座標經度,啟用時間,備註",
       ["1", "臺北市", "63000", "大同區", "路口多功能執法", "闖紅燈、不停讓行人", "鄭州路與西寧北路口", lat, lon, "111年1月3日", ""],
       [["redLight", "pedestrian"], 0, -1, "", 0, 0, "鄭州路與西寧北路口"]),
      ("ntpc", "seqno,cityname,regionname,address,deptnm,branchnm,longitude,latitude,direct,limit",
       ["1", "新北市", "八里區", "八里區龍米路1段與龍形三街口（往臺北）", "新北市政府警察局", "交通大隊", lon, lat, "北向南", "50"],
       [["speed"], 50, 180, "", 0, 0, "八里區龍米路1段與龍形三街口(往台北)"]),
      ("taoyuan_tech", "設備編號,型式,縣市,行政區,科技執法種類,取締項目,設置區域描述,設置地點_路口或路段,座標緯度,座標經度,拍攝方向,速限,管轄單位,備註",
       ["1", "科技執法設備", "桃園市", "桃園區", "租賃式", "未保持安全距離", "", "三民路一段與自強路口", lat, lon, "雙向", "-", "桃園分局", ""],
       [["distance"], 0, -1, "", 0, 0, "三民路一段與自強路口"]),
      ("hsinchu_tech", "地點,違規取締項目,經度,緯度,備註", ["新竹市北區經國路二段、中正路口", "闖紅燈、砂石車禁行車種", lon, lat, "固定式"],
       [["redLight", "banned"], 0, -1, "", 0, 0, "北區經國路二段、中正路口"]),
      ("changhua_tech", "設備編號,縣市,行政區,設置地點,取締項目,座標緯度,座標經度,拍攝方向,速限,管轄分局,備註",
       ["1", "彰化縣", "彰化市", "中山路與中正路口(省道)", "闖紅燈", lat, lon, "南向北", "50", "彰化分局", ""],
       [["redLight"], 50, 0, "", 0, 0, "中山路與中正路口(省道)"]),
      # 雲林縣's has the columns' names in English, and in Chinese below them, and the two numbers in each other's place
      ("yunlin", "project,Address,direct,limit,ban,Longitude,Latitude,Remark",
       ["A01", "北港鎮文化路與民享路口", "北向南", "50", "闖紅燈", lat, lon, "北港分局"],
       [["redLight"], 50, 180, "", 0, 0, "北港鎮文化路與民享路口"]),
      ("kaohsiung", "編號,型式,地點,方向,速限,行政區,測照型式,緯度,經度,頁",
       ["1", "非線圈數位-雷射", "民族一路與十全一路口", "北向南", "60", "三民", "闖紅燈", lat, lon, "1"],
       [["redLight"], 60, 180, "", 0, 0, "民族一路與十全一路口"]),
      ("kaohsiung_transport", "項次,設置地點,拍攝方向,取締項目,座標", ["3", "大寮區鳳林二路口(西向)", "東向西", "違規停車", f"{lat}0728{lon}5140"],
       [["parking"], 0, 270, "", 0, 0, "大寮區鳳林二路口(西向)"]),
      ("taitung", "項次,設置地點,經緯度,取締項目", ["17", "台東縣台東市新生路與正氣路口", f"{lon}09 ,{lat}08", "闖紅燈、違規停車"],
       [["redLight", "parking"], 0, -1, "", 0, 0, "台東市新生路與正氣路口"]),
      ("kaohsiung_pedestrian", "編號,設置地點,緯度,經度", ["1", "左營區博愛二路與裕誠路口", lat, lon],
       [["pedestrian"], 0, -1, "", 0, 0, "左營區博愛二路與裕誠路口"]),
      ("nantou", "行政區,設置地點,取締項目,拍攝方向,限速（km／hr）,轄區分局,經度,緯度",
       ["南投市", "南崗三路及成功三路口", "超速、闖紅燈", "南北雙向", "60", "南投分局", lon, lat],
       [["speed", "redLight"], 60, BOTH_WAYS, "", 0, 0, "南崗三路及成功三路口"]),
      ("pingtung_tech", "CityName,RegionName,Address,DeptNm,BranchNm,Longitude,Latitude,direct,limit",  # doesn't say what for: 科技執法
       ["屏東縣", "屏東市", "屏東市逢甲路與復興路口", "屏東縣政府縣警察局", "屏東分局", lon, lat, "單向", "50"],
       [["other"], 50, -1, "", 0, 0, "屏東市逢甲路與復興路口"])):
      columns = next(csv.reader([header]))
      if name == "taipei":  # a row for each limit
        assert self._one(name, columns, row) == [[*HERE, *found], [*HERE, found[0], 60, 180, *found[3:]]], name
      else:
        rows = self._one(name, columns, row)
        assert len(rows) == 1 and rows[0][2:] == found and math.dist(rows[0][:2], HERE) < 6000, (name, rows)
      rows = self._one(name, ["基隆市政府警察局設置地點一覽表"], [], columns, row)  # a title above them
      assert len(rows) == (2 if name == "taipei" else 1), name
    assert self._one("yunlin", ["project", "Address", "direct", "limit", "ban", "Longitude", "Latitude"],
                     ["A00", "設置地點", "拍攝方向", "速限", "取締項目", "經緯度", "經緯度"],
                     ["A01", "中正路口", "雙向", "50", "闖紅燈", lat, lon], encoding="big5") == [[*HERE, ["redLight"], 50, -1, "", 0, 0, "中正路口"]]

  def test_a_street_alone(self):
    # 臺北市's 設置地點 is empty for some: its 設置路段 has it all. A row of nothing isn't one
    header = ["編號", "功能", "設置路段", "設置地點", "緯度", "經度", "拍攝方向", "速限-速度限制"]
    rows = self._one("taipei", header, ["1", "測速", "建國南路2段179號前", "", LAT, LON, "南向北", "50"], ["2", *[""] * 7])
    assert rows == [[*HERE, ["speed"], 50, 0, "", 0, 0, "建國南路2段179號前"]]

  def test_numbered_roads(self):
    # a road's kilometre does without a position; a crossing on it has both
    header = ["設置地點", "取締項目", "拍攝方向", "速限", "緯度", "經度"]
    for address, items, way, limit, pos, found in (
      ("台1線255.5K", "超速、未保持安全距離", "雙向", "70", ("", ""), [0, 0, ["speed", "distance"], 70, -1, "台1", 255500, 255500, "台1線255.5K"]),
      ("台九線106公里+500公尺處", "闖紅燈", "北向南", "", ("", ""), [0, 0, ["redLight"], 0, 180, "台9", 106500, 106500, "台九線106公里+500公尺處"]),
      ("台61線北向122.6公里至115.6公里", "測速，速限90公里（大車速限80公里）", "", "", ("", ""),
       [0, 0, ["speed"], 90, 0, "台61", 115600, 122600, "台61線北向122.6公里至115.6公里(區間測速)"]),
      ("台61桃園段41.5K至46.8K北向", "", "", "90", ("", ""), [0, 0, ["speed"], 90, 0, "台61", 41500, 46800, "台61線桃園段41.5K至46.8K北向(區間測速)"]),
      ("台64線快速公路匝道", "違規變換車道", "", "", (str(LAT), str(LON)), [*HERE, ["laneChange"], 0, -1, "", 0, 0, "台64線快速公路匝道"]),
      ("台一線與中正路口", "闖紅燈", "", "", (str(LAT), str(LON)), [*HERE, ["redLight"], 0, -1, "台1", 0, 0, "台一線與中正路口"])):
      assert self._one("miaoli_sections" if "區間" in str(found) else "miaoli_tech", header, [address, items, way, limit, *pos]) == [found], address

  def test_two_places_in_one(self):
    header = ["設置地點", "取締項目", "緯度", "經度"]
    rows = self._one("taichung_tech", header, ["西區臺灣大道與忠明南路口西區臺灣大道與忠明路口", "闖紅燈", str(LAT), str(LON)])
    assert sorted(row[-1] for row in rows) == ["西區台灣大道與忠明南路口", "西區台灣大道與忠明路口"]

  def test_glued(self):
    # the latitude once more behind the longitude; any other number isn't one
    header = ["設置地點", "取締項目", "緯度", "經度"]
    for lon, found in ((f"{LON}{LAT}", [HERE]), (f"{LON}25.1", []), (str(LAT), [])):
      assert [row[:2] for row in self._one("miaoli_tech", header, ["中正路口", "超速", str(LAT), lon])] == found, lon

  def test_two_positions(self):
    # a stretch's two ends, or two crossings, in one row: both, but not two corners of one, nor the end of a 區間測速
    header, address = ["設置地點", "經緯度", "取締項目"], "正氣路與傳廣路口至正氣路與南京路口"
    for text, items, places in (("121.143973,22.757187至121.146473,22.756804", "闖紅燈", {(22757187, 121143973), (22756804, 121146473)}),
                                ("121.133435, 22.766135 /121.133769,22.766248", "闖紅燈", {(22766135, 121133435)}),
                                ("121.143973,22.757187", "闖紅燈", {(22757187, 121143973)}),
                                ("22.757187,121.143973至22.756804,121.146473", "闖紅燈", {(22757187, 121143973), (22756804, 121146473)}),
                                ("22.757187, 121.143973 / 121.146473, 22.756804", "闖紅燈", {(22757187, 121143973), (22756804, 121146473)}),
                                ("22.757187121.143973", "闖紅燈", {(22757187, 121143973)}),
                                ("(22.757187,121.143973)、(22.756804,121.146473)", "闖紅燈", {(22757187, 121143973), (22756804, 121146473)}),
                                ("121.143973,22.757187至121.146473,22.756804", "測速(區間平均速率)", {(22757187, 121143973)})):
      rows = self._one("taitung_tech", header, [address, text, items])
      assert len(rows) == len(places) and {tuple(row[:2]) for row in rows} == places, (text, rows)
    # one of them in another county, a slip: the other one is there all the same
    with mock.patch.object(enforcement, "AREAS", AREAS):
      for text, places in (("25.034,121.564至22.756804,121.146473", [[22756804, 121146473]]), ("22.757187,121.143973至25.034,121.564", [[22757187, 121143973]]),
                           ("25.034,121.564至25.035,121.565", [])):
        assert [row[:2] for row in self._one("taitung_tech", header, [address, text, "闖紅燈"])] == places, text

  def test_freeway(self):
    # at its kilometre, whatever its position says, going the way the cars go there: 國道一號北向 is to the east at 林口
    header = ["設置地點", "取締項目", "座標緯度", "座標經度", "拍攝方向", "速限"]
    lat, lon = build.network().sides["1", False].place(41600)
    rows = self._one("freeway", header, ["國道一號北向41.6公里", "超速、未保持安全距離", f"{lat + 0.0005:.6f}", f"{lon:.6f}", "北往南", "100"])
    assert len(rows) == 1 and rows[0][2:6] == [["speed", "distance"], 100, 88, "國1"] and math.dist(rows[0][:2], (lat * 1e6, lon * 1e6)) < 1500
    # a limit no 國道 has: its ramp's. And 交流道's own, without a kilometre
    rows = self._one("freeway", header, ["國道三號北向122.5公里", "超速", str(LAT), str(LON), "", "40"])
    assert len(rows) == 1 and (rows[0][3], rows[0][5]) == (40, "")
    rows = self._one("freeway_ramps", ["項次", "道路編號", "設置地點", "WGS84_東_經度", "WGS84_北_緯度", "備註"],
                     ["9", "國道3號", "大溪交流道南下出口匝道", str(LON), str(LAT), "國道3號大溪交流道南下出口匝道"])
    assert rows == [[*HERE, ["redLight"], 0, -1, "", 0, 0, "國道3號大溪交流道南下出口匝道"]]

  def test_in_a_zip(self):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
      archive.writestr("manifest.csv", "name,encoding\na.csv,UTF-8\n")
      archive.writestr("a.csv", csv_of(["地點", "取締項目", "緯度", "經度"], *[["中正路口", "闖紅燈", LAT, LON]] * 9))
    assert read(out.getvalue(), "keelung") == [[*HERE, KINDS["redLight"], 0, -1, "", 0, 0, "中正路口"]]
    with zipfile.ZipFile(out := io.BytesIO(), "w") as archive:  # the largest one isn't the list
      archive.writestr("schema.csv", csv_of(["name", "says"], *[["地點", "哪裡"]] * 99))
      archive.writestr("a.csv", csv_of(["地點", "取締項目", "緯度", "經度"], ["中正路口", "闖紅燈", LAT, LON]))
    assert len(read(out.getvalue(), "keelung")) == 1
    with zipfile.ZipFile(out := io.BytesIO(), "w") as archive:
      archive.writestr("a.txt", "x")
    for raw in (out.getvalue(), b"PK", b"", b"<html>", csv_of(["a", "b"], ["1", "2"])):
      with self.assertRaises((BuildError, zipfile.BadZipFile)):
        read(raw, "keelung")

  def test_without_a_position(self):
    # where the list doesn't say, known_places() does: by its name, however it's joined. Nothing where nobody knows
    header = ["編號", "設置地點", "取締項目", "緯度", "經度"]
    where = {name for name, _ in enforcement.known_places()[0]}
    assert {"chiayi_tech", "tainan_tech"} <= where
    (lat, lon), written = enforcement.known_places()[0]["chiayi_tech", enforcement.place_key("中山路與中正路口")]
    assert written is None
    for name in ("中山路與中正路口", "中山路、中正路口", "嘉義市中山路及中正路口", "中山路與中正路"):
      assert self._one("chiayi_tech", header, ["1", name, "闖紅燈", "", ""])[0][:2] == [round(lat * 1e6), round(lon * 1e6)], name
    assert self._one("chiayi_tech", header, ["1", "中山路與中正路口", "闖紅燈", str(LAT), str(LON)])[0][:2] == HERE  # what the list says goes first
    assert self._one("chiayi_tech", header, ["1", "不知道在哪裡路口", "闖紅燈", "", ""], ["2", "", "", "", ""]) == []

  def test_in_its_county(self):
    # a position in another county isn't meant: as if there were none, by the road's kilometre if it has one
    header = ["設置地點", "取締項目", "緯度", "經度"]
    with mock.patch.object(enforcement, "AREAS", AREAS):
      for name, there in (("taoyuan_tech", True), ("taichung_tech", False), ("yilan", False), ("freeway_ramps", True)):
        for pos in ((LAT, LON), (LON, LAT)):
          rows = self._one(name, header, ["中正路與民生路口", "闖紅燈", *map(str, pos)])
          assert [row[:2] for row in rows] == ([HERE] if there else []), (name, pos)
      assert [row[:2] + row[5:8] for row in self._one("yilan", header, ["台9線106.5K", "闖紅燈", str(LAT), str(LON)])] == [[0, 0, "台9", 106500, 106500]]
      # and where the list has it is no place for one that's known
      (lat, lon), _ = enforcement.known_places()[0]["chiayi_tech", enforcement.place_key("中山路與中正路口")]
      rows = self._one("chiayi_tech", header, ["中山路與中正路口", "闖紅燈", str(LAT), str(LON)])
      assert rows[0][:2] == [round(lat * 1e6), round(lon * 1e6)]
    assert {listing.county for listing in enforcement.LISTS.values()} - {""} <= set(AREAS)

  def test_written_elsewhere(self):
    # a place that a list has where it isn't: where it is, till the list has another position for it
    header = ["設置地點", "取締項目", "緯度", "經度"]
    fixed = [(name, key, place, written) for (name, key), (place, written) in enforcement.known_places()[0].items() if written is not None]
    assert len(fixed) > 10
    for name, key, place, written in fixed:
      assert 60. < build.metres(place, written) < (20_000. if name == "freeway_ramps" else 6500.), (name, key)
    with open(enforcement.PLACES_PATH, encoding="utf-8") as f:
      row = next(row for row in csv.reader(f) if row[0] == "taichung_tech" and row[7])
    lat, lon, was_lat, was_lon = map(float, row[5:9])
    assert self._one("taichung_tech", header, [row[1], "闖紅燈", str(was_lat), str(was_lon)])[0][:2] == [round(lat * 1e6), round(lon * 1e6)]
    assert self._one("taichung_tech", header, [row[1], "闖紅燈", f"{was_lat + 0.001:.6f}", str(was_lon)])[0][:2] == [round((was_lat + 0.001) * 1e6),
                                                                                                                     round(was_lon * 1e6)]

  def test_crossing_elsewhere(self):
    # the city's own list has a crossing where 警政署's file has it, which isn't where it is, in its own words for it
    header = ["設置地點", "取締項目", "緯度", "經度"]
    (lat, lon), place = camera_places.CROSSINGS["清水區臨港路5段與北堤路與漁港路口"]
    for address in ("清水區臨港路五段與北堤路與漁港路口", "清水區北堤路、臨港路五段、漁港路口"):
      assert self._one("taichung", header, [address, "闖紅燈", str(lat), str(lon)])[0][:2] == [round(v * 1e6) for v in place], address
    for address, at in (("清水區臨港路五段與北堤路與漁港路口", (lat + 0.001, lon)), ("清水區臨港路五段與北堤路口", (lat, lon))):  # put right since; another one
      assert self._one("taichung", header, [address, "闖紅燈", *map(str, at)])[0][:2] == [round(v * 1e6) for v in at], address

  def test_both_ways_said(self):
    # 宜蘭縣's say 北向南、南向北 for both, whatever the address says of the side it's on; and one way in one column, the other in the other
    header = ["設置地點", "取締項目", "拍攝方向", "緯度", "經度"]
    for address, way, heading in (("台9線94k+450m冬山段南下", "北向南、南向北", BOTH_WAYS), ("台7丙線18k+342m大隱段東向", "東向西、西向東", BOTH_WAYS + 90),
                                  ("台9線130k+492m觀音隧道南下", "北向南", 180), ("中山路一段560號前北上", "北向南", BOTH_WAYS),
                                  ("中山路一段560號前北上", "南向北", 0), ("中山路一段560號前南下", "北向南", 180),
                                  ("196線11k大洲段東行", "東向西", BOTH_WAYS + 90)):
      assert self._one("yilan", header, [address, "測速", way, str(LAT), str(LON)])[0][4] == heading, (address, way)

  def test_the_ways_in_an_address(self):
    # all that it says, not the first alone
    for address, heading in (("中正路口往北", 0), ("中正路口往北及往南", BOTH_WAYS), ("中正路口(往北、往南)", BOTH_WAYS),
                             ("中正路口北往南、南往北", BOTH_WAYS),
                             ("中正路口往東與往西", BOTH_WAYS + 90), ("中正路口往北及往東", -1), ("往南投市中正路口", -1),
                             ("中正路口(往北)(往南)", BOTH_WAYS), ("中正路口(往北)、(往南)", BOTH_WAYS),
                             ("中正路口(往北)(往東)", -1), ("台21線10K(北向)、12K(南向)", -1), ("中正路口(雙向)(往北)", 0), ("中正路口", -1)):
      assert self._one("kaohsiung", ["設置地點", "取締項目", "緯度", "經度"], [address, "闖紅燈", str(LAT), str(LON)])[0][4] == heading, address

  def test_said_to_be_a_section(self):
    # in its own words, in whichever column; and not one that says it isn't
    header = ["設置地點", "取締項目", "緯度", "經度", "備註"]
    for address, items, note, section in (
      ("中正路", "超速", "", False), ("中正路", "超速", "區間測速", True), ("中正路", "超速", "平均速率", True), ("中正路", "超速(平均速率)", "", True),
      ("中正路", "超速", "區間車速執法", True), ("中正路", "超速", "平均車速", True), ("中正路區間", "超速", "", True),
      ("中正路", "超速", "區間執法", True), ("中正路", "未保持安全車距", "區間執法", False), ("中正路", "", "區間科技執法", True),
      ("雪山隧道區間", "未保持安全車距", "", False), ("雪山隧道區間", "未保持安全車距", "平均速率", True), ("雪山隧道區間", "", "", True),
      ("中正路", "超速", "區段測速", True), ("中正路區段", "超速", "", False), ("中正路", "超速", "非區段測速", False),
      ("中正路", "超速", "非區間測速", False), ("中正路", "超速(非區間)", "", False),
      ("中正路", "超速", "平均每日三件", False)):
      row = self._one("kaohsiung", header, [address, items, str(LAT), str(LON), note])[0]
      assert row[8].endswith(build.SECTION_MARK) == section and ("speed" in row[2]) == (section or items != "未保持安全車距"), (address, items, note, row)

  def test_from_one_place_to_another(self):
    # along a road: 區間測速 if it's for the speed, and doesn't say that it isn't. Not where the distance between the cars is looked at
    header = ["設置地點", "取締項目", "緯度", "經度", "速限", "備註"]
    for address, items, limit, note, section, metres_ in (
      ("台3線389.5公里至392.5公里", "超速", "60", "", True, (389500, 392500)),
      ("台3線389公里500公尺處至392公里500公尺處", "超速", "60", "", True, (389500, 392500)),
      ("台3線389公里500公尺至392公里500公尺", "超速", "60", "", True, (389500, 392500)), ("台3線389公里500公尺處", "超速", "60", "", False, (389500, 389500)),
      ("台3線389.5公里至392.5公里", "超速", "60", "非區間測速", False, (389500, 389500)), ("台3線389.5公里至392.5公里", "未保持安全車距", "", "", False, None),
      ("台3線389.5公里至392.5公里", "", "", "", True, (389500, 392500)), ("台3線389.5公里至392.5公里", "未保持安全車距", "70", "", False, None),
      ("台3線389.5公里至392.5公里", "未保持安全車距", "70", "區間測速", True, (389500, 392500)),
      ("市道182線28公里至30公里", "", "50", "", True, (0, 2000)), ("市道182線28公里至30公里", "", "", "", False, None),
      ("市道182線28公里至30公里", "超速", "50", "", True, (0, 2000)), ("市道182線28公里至30公里", "違規停車", "", "", False, None)):
      row = self._one("kaohsiung", header, [address, items, str(LAT), str(LON), limit, note])[0]
      assert row[8].endswith(build.SECTION_MARK) == section and ("speed" in row[2]) == (section or items == "超速"), (address, items, note, row)
      assert metres_ is None or tuple(row[6:8]) == metres_, (address, row)

  def test_sections(self):
    # 區間測速 lists whose rows don't say so, or in words of their own
    header = ["設置地點", "拍攝方向", "速限", "緯度", "經度"]
    at = (str(LAT), str(LON))
    for name, address, way, found in (
      ("kaohsiung_sections", "內門區台3線389公里500公尺至392公里500公尺往南", "", [["speed"], 60, 180, "台3", 389500, 392500]),
      ("kaohsiung_sections", "內門區市道182號28.9公里至31.8公里往東內門市區方向", "", [["speed"], 60, 90, "", 0, 2900]),
      ("kaohsiung_sections", "旗津區過港隧道往西港區方向", "", [["speed"], 60, -1, "", 0, 0]),  # 西港, not west
      ("taitung_sections", "成功鎮台11線126.13~129.61K(小馬段)-北往南為126.13K~129.61K、南往北為129.61K~126.13K", "",
       [["speed"], 60, BOTH_WAYS, "台11", 126130, 129610])):
      rows = self._one(name, header, [address, way, "60", *at])
      assert [row[2:8] for row in rows] == [found] and rows[0][8].endswith(build.SECTION_MARK), (address, rows)
    assert rows[0][8] == "成功鎮台11線126.13~129.61K(小馬段)(區間測速)"

  def test_written_wrong(self):
    # 五褔路 is 五福路, as the car's map has it
    rows = self._one("kaohsiung", ["設置地點", "取締項目", "緯度", "經度"], ["五褔三路與中華四路口", "闖紅燈", str(LAT), str(LON)],
                     ["沿海三路\\中利街口", "闖紅燈", str(LAT), str(LON)])
    assert {row[-1] for row in rows} == {"五福三路與中華四路口", "沿海三路/中利街口"}


class TestLists(OpenpilotTestCase):
  FILE = csv_of(["設置地點", "取締項目", "緯度", "經度"], *[[f"中正路與民生{n}街口", "闖紅燈", 25.13, 121.74] for n in range(10)])

  def setUp(self):
    super().setUp()
    self.shipped: dict = {}
    patch = mock.patch.object(enforcement, "read_data", lambda path: {"enforcement": {"lists": self.shipped}})
    patch.start()
    self.addCleanup(patch.stop)

  def test_newest_of_each(self):
    group, failed = enforcement.lists({"keelung": self.FILE, "taipei": b"<html>"}, {}, "2026-12-26")
    whole = set(enforcement.known_places()[1])
    assert whole == {"ntpc_tech", "hualien", "yilan_tech", "sections"} and set(group["lists"]) == {"keelung", *whole} and set(failed) == {"taipei"}
    one = group["lists"]["keelung"]
    assert len(one["list"]) == 10 and (one["date"], one["form"]) == ("2026-12-26", enforcement.ENFORCEMENT_FORM)
    assert group["count"] == sum(len(one["list"]) for one in group["lists"].values()) and group["date"] == "2026-12-26"
    # another day: the ones that didn't come, or not whole, stay with their date; one that's no list any more goes
    current = group | {"lists": group["lists"] | {"yilan": {"list": [[1]], "date": "2026-12-01", "form": 1}, "gone": {"list": [[1]], "date": "2026-12-01"}}}
    lines = self.FILE.splitlines()
    for rows, new in ((6, False), (7, True), (0, False)):
      later, failed = enforcement.lists({"keelung": b"\n".join(lines[:rows + 1])}, current, "2027-01-05")
      assert (later["lists"]["keelung"]["date"] == "2027-01-05") == new == (not failed), rows
      assert len(later["lists"]["keelung"]["list"]) == (rows if new else 10)
      assert later["lists"]["yilan"]["date"] == "2026-12-01" and "gone" not in later["lists"]

  def test_not_less_and_less(self):
    # 70% of the last one is enough only down to half of what comes with this branch; also for a list that isn't in the data
    lines = self.FILE.splitlines()
    self.shipped = {"keelung": {"list": [[*HERE, KINDS["redLight"], n] for n in range(14)]}}
    for had, rows, enough in ((14, 10, True), (10, 7, True), (9, 6, False), (0, 6, False), (0, 7, True)):
      current = {"lists": {"keelung": {"list": self.shipped["keelung"]["list"][:had], "date": "2026-12-01"}} if had else {}}
      group, failed = enforcement.lists({"keelung": b"\n".join(lines[:rows + 1])}, current, "2027-01-05")
      assert (not failed) == enough and len(group["lists"].get("keelung", {}).get("list", [])) == (rows if enough else had), (had, rows)

  def test_another_list(self):
    # 宜蘭縣's file had as many as what its police had published, but none of what the tunnels are for: not taken for it
    rows = [[*HERE, KINDS["redLight"] | KINDS["distance"] * (n < 4), 0, -1, "", 0, 0, str(n)] for n in range(10)]
    for few, taken in ((4, False), (3, True)):
      had = {"lists": {"keelung": {"list": rows[4 - few:], "date": "2026-12-01"}}}
      group, failed = enforcement.lists({"keelung": self.FILE}, had, "2027-01-05")
      assert (not failed) == taken and (group["lists"]["keelung"]["date"] == "2027-01-05") == taken, few
      assert taken or "distance" in str(failed["keelung"])
    with_gone = enforcement.with_kinds_gone
    had = [[n, n, KINDS["redLight"], 0, -1, "", 0, 0, f"{n}路口"] for n in range(10)] + [[n, 0, KINDS["distance"], 0, -1, "", 0, 0, f"{n}K"] for n in range(5)]
    for rows, old in ((had[:7], had), (had[:0], had[10:]), ([[*row[:8], f"他{row[8]}"] for row in had[:10]], had)):
      with self.assertRaisesRegex(build.BuildError, "none for distance: another list"):
        with_gone(rows, old)
    # a kind that isn't known here may be known by its name later; and few of them may be gone
    speed, other = ([0, 0, kind, 0, -1, "", 0, 0, "中正路口"] for kind in (SPEED, KINDS["other"]))
    assert with_gone([speed], [other] * 9) == ([speed], []) and with_gone(had[:10], had[:13]) == (had[:10], []) and with_gone(had, []) == (had, [])
    with self.assertRaises(build.BuildError):
      with_gone([], [speed] * 4)

  def test_a_kind_that_is_gone(self):
    # all the others are still there: the list is taken, and what it no longer has any for is told of all the same, each time
    red, close = KINDS["redLight"], KINDS["distance"]
    had = [[n, n, red, 0, -1, "", 0, 0, f"{n}路口"] for n in range(10)] + [[n, 0, close, 0, -1, "", 0, 0, f"{n}K"] for n in range(5)]
    had[0][2] = had[9][2] = red | close
    new = [[*row[:2], red, *row[3:]] for row in had[:9]] + [[70, 70, SPEED, 50, 0, "", 0, 0, "新的"]]  # 9路口 is gone, for red lights
    rows, gone = enforcement.with_kinds_gone(new, had)
    assert gone == ["distance"] and rows == [had[0], *new[1:], [*had[9][:2], close, *had[9][3:]], *had[10:]]
    assert enforcement.with_kinds_gone(new, rows) == (rows, gone) and new[0][2] == red
    assert enforcement.with_kinds_gone([*new, had[10]], rows) == ([*new, had[10]], [])  # till it has one again
    # the limit goes with the speed
    fast = [[n, n, SPEED | red, 50, 90, "台3", n, n, f"{n}K"] for n in range(5)]
    slow = [[*row[:2], red, 0, *row[4:]] for row in fast]
    assert enforcement.with_kinds_gone(slow, fast) == (fast, ["speed"])
    only = [[*row[:2], SPEED, *row[3:]] for row in fast]
    assert enforcement.with_kinds_gone(only[:4], fast) == ([*fast[:4], [*slow[4]]], ["redLight"])
    # in the data: 基隆市's red lights stay, whatever file its site gives
    known = enforcement.lists({"keelung": self.FILE}, {}, "2026-12-10")[0]
    rows = known["lists"]["keelung"]["list"]
    extra = [[*HERE, KINDS["distance"], 0, -1, "", 0, 0, f"{n}號前"] for n in range(6)]
    current = known | {"lists": known["lists"] | {"keelung": known["lists"]["keelung"] | {"list": rows + extra}}}
    for day in ("2027-01-05", "2027-02-05"):  # 10 of 16 are fewer than MIN_SHARE: but none of them is gone
      current, failed = enforcement.lists({"keelung": self.FILE}, current, day)
      assert not failed and current["lists"]["keelung"] == {"list": rows + extra, "date": day, "form": enforcement.ENFORCEMENT_FORM}

  def test_a_kind_that_has_ended(self):
    # as somebody looked up: gone from a device's own newer list too, also when its file doesn't come. Not what the file has again
    known = enforcement.lists({"keelung": self.FILE}, {}, "2026-12-10")[0]
    rows = known["lists"]["keelung"]["list"]
    close = KINDS["distance"]
    extra = [[*HERE, close, 0, -1, "", 0, 0, f"{n}號前"] for n in range(6)]
    kept = [[*rows[0][:2], rows[0][2] | close, *rows[0][3:]], *rows[1:], *extra]
    current = known | {"lists": known["lists"] | {"keelung": known["lists"]["keelung"] | {"list": kept, "date": "2027-03-01"}}}
    for files in ({"keelung": self.FILE}, {"taipei": b"<html>"}):
      assert enforcement.lists(files, current, "2027-03-05")[0]["lists"]["keelung"]["list"] == kept
      with mock.patch.dict(enforcement.KINDS_ENDED, {"keelung": ("distance",)}):
        assert enforcement.lists(files, current, "2027-03-05")[0]["lists"]["keelung"]["list"] == rows, files
    with mock.patch.dict(enforcement.KINDS_ENDED, {"keelung": ("redLight", "distance")}):
      assert enforcement.lists({"keelung": self.FILE}, current, "2027-03-05")[0]["lists"]["keelung"]["list"] == rows

  def test_until(self):
    # what isn't read by then stays as it is, and what is read is taken
    known = enforcement.lists({"keelung": self.FILE}, {}, "2026-12-10")[0]
    for left, taken in ((-1., False), (60., True)):
      group, failed = enforcement.lists({"keelung": self.FILE}, known, "2027-01-05", time.monotonic() + left)
      assert group["lists"]["keelung"]["date"] == ("2027-01-05" if taken else "2026-12-10")
      assert ("no time left" in str(failed)) != taken

  def test_one_never_had(self):
    # a part of it is more than none, and doesn't keep the whole one out
    lines, group = self.FILE.splitlines(), {}
    for rows in (1, 3, 10):
      group, failed = enforcement.lists({"kinmen_tech": b"\n".join(lines[:rows + 1]).replace(b"25.13,121.74", b"24.44,118.33")}, group, "2027-01-05")
      assert not failed and len(group["lists"]["kinmen_tech"]["list"]) == rows

  def test_too_much(self):
    # what the car couldn't use: the list there is stays
    known = enforcement.lists({"keelung": self.FILE}, {}, "2026-12-10")[0]
    header = ["設置地點", "取締項目", "緯度", "經度"]
    every = [[f"中正路與民生{n}街口", "闖紅燈", 25.13, 121.74] for n in range(MAX_ROWS["enforcement"] + 1)]
    for rows, why in (([*every[:9], ["中正路與民生街口" + "旁" * 1000, *every[0][1:]]], "too long"), (every, "too much")):
      group, failed = enforcement.lists({"keelung": csv_of(header, *rows)}, known, "2026-12-20")
      assert why in str(failed["keelung"]) and group["lists"]["keelung"] == known["lists"]["keelung"], why

  def test_a_copy(self):
    # anybody's repo: only one that's newer, and mostly what's known. With the day it's of, not today's
    def copy(rows, date="2026-12-20", other=0):
      places = [(f"中正路與民生{n}街口", 25.13) for n in range(rows - other)] + [(f"中正路與民生{n}街口", 25.09) for n in range(other)]
      return enforcement.Copy(csv_of(["設置地點", "取締項目", "緯度", "經度"], *[[name, "闖紅燈", lat, 121.74] for name, lat in places]), date)
    known = enforcement.lists({"keelung": self.FILE}, {}, "2026-12-10")[0]
    for raw, why in ((copy(10), None), (copy(9), None), (copy(11), None), (copy(8), None), (copy(12), None), (copy(7), "7 of its 7"),
                     (copy(13), "10 of its 13"),
                     (copy(10, other=2), None), (copy(10, other=3), "7 of its 10"), (copy(10, "2026-12-10"), "no newer"), (copy(10, "2026-11-01"), "no newer")):
      group, failed = enforcement.lists({"keelung": raw}, known, "2027-01-05")
      one = group["lists"]["keelung"]
      if why is None:
        assert not failed and one["date"] == "2026-12-20" and len(one["list"]) == len(read(raw, "keelung"))
      else:
        assert why in str(failed["keelung"]) and one == known["lists"]["keelung"], (why, failed)
    assert "nothing to tell it by" in str(enforcement.lists({"keelung": copy(10)}, {}, "2027-01-05")[1]["keelung"])
    # nor one after another, 2 others each time: a few in all, since it last came from its own site
    group = known
    for day, other, enough in ((20, 1, True), (21, 2, True), (22, 2, True), (23, 3, False), (24, 0, False)):
      group, failed = enforcement.lists({"keelung": copy(10, f"2026-12-{day}", other)}, group, "2027-01-05")
      assert (not failed) == enough, (day, failed)
    assert group["lists"]["keelung"]["copied"] == 2 and group["lists"]["keelung"]["date"] == "2026-12-22"
    group, failed = enforcement.lists({"keelung": bytes(copy(10, other=3))}, group, "2027-01-05")
    assert not failed and "copied" not in group["lists"]["keelung"]
    group, failed = enforcement.lists({"keelung": copy(10, "2027-01-06", 4)}, group, "2027-01-06")
    assert not failed and group["lists"]["keelung"]["copied"] == 1
    # the list's own site isn't asked for as much: a whole new list of the year
    assert not enforcement.lists({"keelung": bytes(copy(10, other=10))}, known, "2027-01-05")[1]

  def test_shipped(self):
    # the data that comes with this branch has every kind, all of Taiwan's counties that publish them, nothing out of Taiwan
    shipped = tw_limits.read_data(tw_limits.SHIPPED_PATH) or {}
    group = shipped["enforcement"]
    rows = enforcement.rows_in(shipped)
    assert group["count"] == len(rows) > 2700 and set(enforcement.LISTS) == set(group["lists"])
    for name, whole in enforcement.known_places()[1].items():  # what PLACES_PATH has now
      assert group["lists"][name]["list"] == whole, name
    count = {name: sum(bool(row[2] & bit) for row in rows) for name, bit in KINDS.items()}
    assert all(n for name, n in count.items() if name != "tooSlow") and count["redLight"] > 700 and count["pedestrian"] > 200, count
    for lat, lon, kinds, limit, heading, route, first, last, address in rows:
      assert (lat, lon) == (0, 0) or in_taiwan(lat * 1e-6, lon * 1e-6), address
      assert (lat or (route and last)) and kinds > 0 and (limit == 0 or limit in build.LIMITS) and 0 <= first <= last, address
      assert heading in (BOTH_WAYS_UNKNOWN, *range(360), *range(BOTH_WAYS, BOTH_WAYS + 180)), address
    found = TwLimits()
    found.load(shipped)
    placed = sum(len(cell) for cell in found.tickets.values()) + sum(bool(spot.kinds) for r in found.roads.values() for up in (True, False) for _,
                                                                     spot in r.spots[up])
    assert placed > 1400
    # its files: every list but the ones that aren't a file has its address
    assert {f"enforcement.{name}" for name in group["lists"]} - set(SOURCES) == {f"enforcement.{name}" for name in enforcement.known_places()[1]}


def north(m: float) -> int:
  return round((LAT + m / M_PER_DEG) * 1e6)


def data(cameras=(), lists=(), more=(), red_light=(), **routes) -> dict:
  """cameras, lists: 7320's rows, and the counties': of KINDS' names"""
  rows = [[*row[:2], sum(KINDS[kind] for kind in row[2]), *row[3:]] for row in lists]
  return {"built": "", "provincial": {"routes": routes}, "cameras": {"list": [list(c) for c in cameras], "more": [list(c) for c in more],
                                                                     "red_light": list(red_light)},
          "enforcement": {"lists": {"keelung": {"list": rows, "date": "2026-12-26"}}}}


ROAD = {"line": [[[0, north(0), HERE[1]], [20000, north(20000), HERE[1]]]], "up": [[0, 60, 0]], "down": [[20000, 60, 0]]}


def no_road(road: str, m: float) -> None:
  return None


class TestSpeedCameras(OpenpilotTestCase):
  """the counties' speed cameras with 警政署's"""
  def _found(self, cameras, *rows, more=()):
    return speed_cameras(data(cameras, [[*row[:2], ["speed"], *row[2:]] for row in rows], more), lambda road,
                         m: (LAT + m / M_PER_DEG, LON) if road == "台3" else None)

  def test_missing(self):
    known = [north(0), HERE[1], 50, 0, "", 0, 0, "中正路1號"]
    for row, missing in (([north(100), HERE[1], 50, 0, "", 0, 0, "中正路3號"], False), ([north(150), HERE[1], 50, 0, "", 0, 0, "中正路99號"], True),
                         ([north(20), HERE[1], 50, 30, "", 0, 0, "中正路1號"], False), ([north(20), HERE[1], 50, 90, "", 0, 0, "民生路口"], True),
                         ([north(20), HERE[1], 50, 180, "", 0, 0, "中正路1號"], True), ([north(20), HERE[1], 0, -1, "", 0, 0, "中正路1號"], False)):
      found = self._found([known], row)
      assert found.missing == ([row] if missing else []) and not found.lower and not found.replaced, row
    # both ways, one of them known: the other. One known that doesn't say its way is both
    assert self._found([known], [north(20), HERE[1], 50, BOTH_WAYS, "", 0, 0, "中正路1號"]).missing == [[north(20), HERE[1], 50, 180, "", 0, 0, "中正路1號"]]
    both = [*known[:3], -1, *known[4:]]
    assert not self._found([both], [north(20), HERE[1], 50, BOTH_WAYS, "", 0, 0, "中正路1號"]).missing
    # two lists with the same one: once. By a road's kilometre: where that is, and the same one wherever it's written
    twice = self._found([], [north(0), HERE[1], 50, 0, "", 0, 0, "甲"], [north(9), HERE[1], 0, 0, "", 0, 0, "乙"]).missing
    assert twice == [[north(0), HERE[1], 50, 0, "", 0, 0, "甲"]]
    assert self._found([], [0, 0, 60, 0, "台3", 5000, 5000, "台3線5K"]).missing == [[north(5000), HERE[1], 60, 0, "台3", 5000, 5000, "台3線5K"]]
    assert self._found([], [0, 0, 60, 0, "台9", 5000, 5000, "台9線5K"]).missing == []  # nobody knows where
    far = [north(1500), HERE[1], 60, 0, "台3", 0, 0, "台3線5.2公里"]
    assert not self._found([far], [0, 0, 60, 0, "台3", 5000, 5000, "台3線5K"]).missing
    assert self._found([far], [0, 0, 60, 0, "台3", 5600, 5600, "台3線5.6K"]).missing
    # what isn't for the speed isn't one
    assert not speed_cameras(data([], [[*HERE, ["redLight"], 50, 0, "", 0, 0, "甲"]]), no_road).missing

  def test_lower_limit(self):
    known = [north(0), HERE[1], 60, 0, "", 0, 0, "中正路1號"]
    key = (*known[:4], known[7])
    for limits, lower in (((50,), 50), ((70,), None), ((60,), None), ((0,), None), ((50, 60), None), ((50, 40), 40)):
      found = self._found([known], *([north(10 + n), HERE[1], limit, 0, "", 0, 0, "中正路"] for n, limit in enumerate(limits)))
      assert found.lower == ({key: lower} if lower else {}) and not found.missing, limits
    assert not self._found([known], [north(10), HERE[1], 50, 180, "", 0, 0, "中正路"]).lower  # another way's
    # the lower one is warned of, and it's no road's limit then: which of the two is right isn't known
    for lists, limit, road_limit in (((), 60, 60), ([[north(10), HERE[1], ["speed"], 50, 0, "", 0, 0, "中正路"]], 50, 0)):
      tw = TwLimits()
      tw.load(data([known], lists))
      on = tw.update(0., LAT - 5 / M_PER_DEG, LON, 0., 4., Way(name="中正路", highway="primary"))
      warned = tw.cameras(LAT - 100 / M_PER_DEG, LON, 0., Way(name="中正路", highway="primary"))
      assert [f.spot.limit for f in warned] == [limit] and round(on.limit * 3.6) == road_limit, limit

  def test_sections(self):
    mark = "(區間測速)"
    long = [north(2000), HERE[1], 60, 0, "台3", 2000, 8000, f"台3線2K至8K{mark}"]
    # the same in several, each with its own average; one as long is the same one
    parts = [[0, 0, 60, 0, "台3", 2000, 4000, f"台3線2K至4K{mark}"], [0, 0, 60, 0, "台3", 4000, 8000, f"台3線4K至8K{mark}"]]
    found = self._found([long], *parts)
    assert found.replaced == {tuple(long)} and [row[5:7] for row in found.missing] == [[2000, 4000], [4000, 8000]]
    assert not self._found([long], [0, 0, 60, 0, "台3", 2100, 7900, f"台3線2.1K至7.9K{mark}"]).missing
    # its length, that 警政署's doesn't have
    short = [north(2000), HERE[1], 60, 0, "", 0, 0, f"自強隧道{mark}"]
    found = self._found([short], [north(2010), HERE[1], 60, 0, "", 0, 917, f"自強隧道{mark}"])
    assert found.replaced == {tuple(short)} and [row[5:7] for row in found.missing] == [[0, 917]]
    # nothing more than is known, and a new one
    assert not self._found([short], [north(2500), HERE[1], 60, 0, "", 0, 0, f"自強隧道南端{mark}"]).missing
    assert self._found([short], [north(9000), HERE[1], 60, 0, "", 0, 0, f"金門大橋{mark}"]).missing
    # replaced: told once, by its parts
    tw = TwLimits()
    tw.load(data([long], [[*row[:2], ["speed"], *row[2:]] for row in parts], 台3=ROAD))
    assert [(round(m), spot.length) for m, spot in tw.roads["台3"].spots[True] if spot.length] == [(2000, 2000), (4000, 4000)]


class TestWhere(OpenpilotTestCase):
  """which cars are told"""
  def _near(self, tw: TwLimits, m: float, way: Way, heading: float = 0., aside: float = 0.):
    lat, lon = LAT + m / M_PER_DEG, LON + aside / (M_PER_DEG * math.cos(math.radians(LAT)))
    tw.update(0., lat, lon, heading, 4., way)
    return {name for f in tw.tickets_near(lat, lon, heading, way) if f.distance > 0 for name in names_of(f.spot.kinds)}

  def _at_a_crossing(self, heading: int = -1, address: str = "中正路與民生路口", kinds=("redLight",), route: str = "") -> TwLimits:
    tw = TwLimits()
    tw.load(data([], [[north(1000), HERE[1], list(kinds), 0, heading, route, 0, 0, address]]))
    return tw

  def test_a_crossing(self):
    # the cars on both its streets, from both sides, and from closer on a road through it that it doesn't name
    tw, own, other = self._at_a_crossing(), Way(name="中正路", highway="primary"), Way(name="中山路", highway="primary")
    assert self._near(tw, 400., own) == self._near(tw, 810., other) == {"redLight"}
    assert not self._near(tw, 250., own) and not self._near(tw, 700., other) and not self._near(tw, 400., own, aside=130.) and not self._near(tw, 850., other,
                                                                                                                                              aside=40.)
    assert self._near(tw, 1300., own, heading=180.) == {"redLight"} and not self._near(tw, 1300., own)  # passed
    assert self._near(tw, 990., Way(name="民生路", highway="secondary"), heading=270., aside=300.) == {"redLight"}
    # not above it, nor on a motorway beside it
    for way in (Way(name="市民大道高架道路", highway="trunk"), Way(name="", highway="motorway"), Way(name="", highway="trunk_link")):
      assert not self._near(tw, 850., way), way
    for heading, told in ((0, True), (45, True), (90, False), (180, False), (BOTH_WAYS, True), (BOTH_WAYS + 90, False)):
      assert bool(self._near(self._at_a_crossing(heading), 700., own)) == told, heading

  def test_a_street(self):
    # the only one its address names, and across the way it says: whichever way the cars go there. Not on another road, nor at a crossing
    way, other = Way(name="三豐路二段", highway="primary"), Way(name="中山路", highway="primary")
    for address, heading, told, back in (("豐原區三豐路二段510號前", 90, True, True), ("豐原區三豐路二段510號前", 60, True, False),
                                         ("三豐路二段與三豐路二段12巷口", 90, True, True), ("豐原區三豐路二段與豐洲路口", 90, False, False)):
      tw = self._at_a_crossing(heading, address)
      assert (bool(self._near(tw, 700., way)), bool(self._near(tw, 1300., way, heading=180.))) == (told, back), (address, heading)
      assert bool(self._near(tw, 900., other)) == (heading == 60), address

  def test_no_street(self):
    # 高鐵站8號出口: any road beside it, as far aside as a street that's named may be
    way = Way(name="高鐵北路一段", highway="tertiary")
    for address, aside, told in (("桃園高鐵站8號出口", 40., True), ("桃園高鐵站8號出口", 60., False), ("站前西路8號", 40., False), ("站前西路8號", 15., True)):
      assert bool(self._near(self._at_a_crossing(address=address), 990., way, aside=aside)) == told, (address, aside)

  def test_a_numbered_road(self):
    # on its line, at its kilometre: every kind. At a crossing, by its number too
    tw = TwLimits()
    tw.load(data([], [[0, 0, ["distance", "laneChange"], 0, 0, "台3", 5000, 5000, "台3線5K"],
                      [north(9000), HERE[1], ["signs"], 0, -1, "台3", 0, 0, "台3線與中正路口"]],
                 台3=ROAD))
    way = Way(ref="3", name="中豐路", highway="primary")
    tw.update(0., LAT + 4000. / M_PER_DEG, LON, 0., 4., way)
    assert not tw.cameras(LAT + 4000. / M_PER_DEG, LON, 0., way)  # nor taken for a speed camera
    assert self._near(tw, 4000., way) == {"distance", "laneChange"} and not self._near(tw, 6000., way, heading=180.)
    assert self._near(tw, 8500., way) == {"signs"} and not self._near(tw, 8500., Way(name="中豐路", highway="primary"))

  def test_a_ramp(self):
    tw = self._at_a_crossing(address="國道1號桃園交流道南下入口匝道")
    assert self._near(tw, 700., Way(highway="motorway_link")) == {"redLight"}
    assert not self._near(tw, 700., Way(ref="1", highway="motorway")) and not self._near(tw, 850., Way(name="中正路", highway="primary"))

  def test_with_a_speed_camera(self):
    # 警政署's that is for more: 雙向兼闖紅燈, and 雪山隧道's
    address = "宜蘭縣頭城鎮國道五號南向15.2公里雪山隧道科技執法"
    assert names_of(ticket_kinds("中正路口雙向兼闖紅燈")) == names_of(ticket_kinds("中正路口", {"中正路口"})) == ["redLight"] and ticket_kinds("中正路口") == 0
    assert names_of(ticket_kinds(address)) == ["distance", "laneChange", "tooSlow"]
    tw = TwLimits()
    tw.load(data([[north(1000), HERE[1], 50, 0, "", 0, 0, "中正路與民生路口"]], red_light=["中正路與民生路口"]))
    way = Way(name="中正路", highway="primary")
    assert self._near(tw, 700., way) == {"redLight"}
    assert [(f.spot.kinds, f.spot.limit) for f in tw.cameras(LAT + 700 / M_PER_DEG, LON, 0., way)] == [(0, 50)]  # each by itself

  def test_shipped_places(self):
    # 雪山隧道 all through, both ways; 蘇花改's tunnels; 國道一號北向 at 林口, that goes east there
    tw = TwLimits()
    tw.load(tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})
    for up in (True, False):
      xueshan = [abs(m) for m, spot in tw.roads["國5"].spots[up] if spot.kinds & KINDS["distance"]]
      assert len(xueshan) >= 6 and min(xueshan) > 14_000 and max(xueshan) < 29_000, xueshan
      tunnels = [spot for _, spot in tw.roads["台9"].spots[up] if spot.kinds & KINDS["distance"] and spot.length]
      assert len(tunnels) >= 4
    # 臺中's, where 警政署's file or the city's list has them on other streets
    at = {row[8]: (row[0] * 1e-6, row[1] * 1e-6) for row in enforcement.rows_in(tw_limits.read_data(tw_limits.SHIPPED_PATH) or {})}
    for address, place in (("大里區大峰路與中山路口", (24.080652, 120.688654)), ("西屯區西屯路三段與遠東街口", (24.191566, 120.597422)),
                           ("豐原區圓環北路一段與豐洲路口", (24.256177, 120.715226))):
      assert build.metres(at[address], place) < 20., address

  def test_shipped_sections(self):
    # 縣道140's and 市道182's, that the counties give by their kilometres alone: each its own way, for 警政署's one that says neither
    shipped = tw_limits.read_data(tw_limits.SHIPPED_PATH) or {}
    tw = TwLimits()
    tw.load(shipped)
    found = speed_cameras(shipped, lambda road, m: tw.roads[road].place(m) if road in tw.roads else None)
    for name, ways in (("縣道140線", {(90, 700), (270, 700), (90, 2000), (270, 2000)}), ("市道182線2", {(180, 1133), (0, 1147)})):
      assert {(row[3], row[6]) for row in found.missing if name in row[7]} == ways, name
      assert sum(name in key[7] for key in found.replaced) == 1, name
    # 國道's list has its cameras looking the way 警政署's has them: 國道一號南向223.5公里 not to the north
    ways = {row[7]: row[3] for row in shipped["cameras"]["more"] if row[4].startswith("國")}
    both = [(row[4], ways[row[8]], row[8]) for row in shipped["enforcement"]["lists"]["freeway"]["list"] if row[8] in ways]
    assert len(both) > 100 and all(abs((way - other + 180) % 360 - 180) < 30 for way, other, _ in both), both

  def test_one_crossing(self):
    # the same one in two lists, or for each of its corners: told of once, for all it's for. The next crossing isn't it
    keys = {name: enforcement.crossing_key(name) for name in ("中華路與六合路口", "馬公市六合路、中華路口(兼闖紅燈)", "六合路2段/中華路三段路口",
                                                              "中華路與民生路口",
                                                              "中華路6號", "縣道204線與新店路岔路口", "新店路及縣道204線口(往北)")}
    assert enforcement.crossing_key("水管路三段義大二路") == enforcement.crossing_key("大樹區義大二路與水管路口") == {"水管路", "義大二路"}  # not joined
    first, *same, other, number, road, road_too = keys.values()
    assert first == {"中華路", "六合路"} and all(key == first for key in same) and other != first != number and road == road_too == {"縣道204線", "新店路"}
    lat, step = LAT, 1 / M_PER_DEG
    places = [(lat, LON, "甲路與乙路口"), (lat + 100 * step, LON, "乙路、甲路口"), (lat + 200 * step, LON, "甲路/乙路口"),
              (lat + 420 * step, LON, "甲路與乙路口"),
              (lat, LON, "甲路與丙路口"), (lat, LON, "丁路")]
    assert enforcement.crossings(places) == [1, 1, 1, 0, 0, 0]
    way = Way(name="中正路", highway="primary")
    for second, once in (("民生路、中正路口", True), ("中正路與民權路口", False)):
      tw = TwLimits()
      tw.load(data([], [[north(1000), HERE[1], ["redLight"], 0, -1, "", 0, 0, "中正路與民生路口"], [north(1110), HERE[1], ["signs"], 0, -1, "", 0, 0, second]]))
      watch, ids, kinds = CameraWatch(ticket_distance), set(), set()
      for m in range(500, 1300, 3):
        watch.update(0.2, 15., tw.tickets_near(LAT + m / M_PER_DEG, LON, 0., way))
        if watch.ahead is not None:
          ids.add(watch.ahead.spot.place or watch.ahead.spot.id)
          kinds.add((m > 1000, *names_of(watch.kinds)))
      assert len(ids) == (1 if once else 2) and kinds == ({(False, "redLight", "signs")} if once else {(False, "redLight"), (False, "signs"),
                                                                                                       (True, "signs")}), kinds

  def test_go_on(self):
    # without a position: along the road from where the car was, both the cameras and the rest; not on the other one of 國道一號's two
    tw = TwLimits()
    tw.load(data([[north(5000), HERE[1], 60, 0, "台3", 0, 0, "台3線5K"]], [[0, 0, ["distance"], 0, 0, "台3", 5000, 5000, "台3線5K"]], 台3=ROAD))
    assert tw.go_on(0.) is None
    tw.update(0., LAT + 1000 / M_PER_DEG, LON, 0., 4., Way(ref="3", highway="primary"))
    found = tw.go_on(3000.) or []
    assert sorted((f.spot.kinds, round(f.distance)) for f in found) == [(0, 1000), (KINDS["distance"], 1000)]
    assert tw.go_on(20_000.) is None
    road = tw.roads["台3"]
    road.spots[True] = [(5000., Spot(1, 100, elevated=True)), (5000., Spot(3, 90, elevated=False))]
    for elevated, limit in ((True, 100), (False, 90)):
      assert tw.here is not None
      tw.here = tw.here._replace(way=Way("1", "motorway", "五楊高架道路") if elevated else Way("3", "primary", ""))
      assert [f.spot.limit for f in tw.go_on(3000.) or []] == [limit]
    tw.update(1., LAT, LON + 0.1, 0., 4., Way(name="中正路", highway="primary"))
    assert tw.go_on(0.) is None
