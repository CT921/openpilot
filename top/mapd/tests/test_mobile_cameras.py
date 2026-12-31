"""TOP: the places of mobile speed cameras (top/mapd/tw_limits/mobile.py): the lists the police publish read into the data, what's shipped of
them, and warned of on the road it says, the way it says"""
import csv
import math
import os
import re
import tempfile
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd import tw_limits
from openpilot.top.mapd.tw_limits import MOBILE, SHIPPED_PATH, build, mobile, read_data
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, BOTH_WAYS_UNKNOWN
from openpilot.top.mapd.tw_limits.cameras import CameraWatch
from openpilot.top.mapd.tw_limits.check import M_PER_DEG
from openpilot.top.mapd.tw_limits.limits import TwLimits, Way, in_taipei, street_of
from openpilot.top.mapd.tw_limits.mobile import DOWN, HSINCHU_AREA, NTPC_AREA, TAICHUNG_AREA, UP

SPEED = 80 / 3.6
SHIPPED = read_data(SHIPPED_PATH) or {}
LINES = SHIPPED["provincial"]["routes"]


def shipped(**groups) -> TwLimits:
  found = TwLimits()
  found.load(SHIPPED | groups)
  return found


def at(road: str, m: float, up: bool) -> tuple[float, float, float]:
  """(lat, lon, the way the cars go) at a road's kilometre"""
  place = mobile.place_at(LINES[road]["line"], m)
  assert place is not None, (road, m)
  return *place[:2], place[2] if up else (place[2] + 180.) % 360.


def page(*rows: tuple[str, str]) -> bytes:
  """as 新北市's site has it: the table in the layout's, some rows with another one in their cell"""
  text = "".join(f'<tr>\n<td>{district}</td>\n<td>{f"<table><tbody><tr><td>{place}</td></tr></tbody></table>" if n % 3 == 2 else place}</td></tr>'
                 for n, (district, place) in enumerate(rows))
  return ("<!DOCTYPE html><html><body><table><tr><td><ul><li>關於我們</li></ul></td><td><h2>移動式科學儀器執法設備設置地點1141126</h2>" +
          f"<table><caption>移動式</caption><thead></thead><tbody><tr><th>地區別</th><th>地點</th></tr>{text}</tbody></table></td></tr></table></html>").encode()


def hsinchu_page(*rows: tuple[str, str, str, str, str]) -> bytes:
  """as 新竹市's site has it: a table for each kind, its title a row of its own"""
  def table(title: str, second: str, found) -> str:
    return (f"<table><tbody><tr><td colspan='5'><strong>新竹市警察局{title}取締地點一覽表</strong></td></tr>" +
            f"<tr><td>地 點</td><td>{second}</td><td>經度</td><td>緯度</td><td>備註</td></tr>" +
            "".join("<tr>\n" + "".join(f"<td><p>{cell}</p></td>\n" for cell in row) + "</tr>" for row in found) + "</tbody></table>")
  return ("<!DOCTYPE html><html><body><h1>新竹市警察局科學儀器及科技執法取締地點一覽表</h1>" +
          table("科技執法", "違規取締項目", [("新竹市北區經國路二段、中正路口", "闖紅燈、違規轉彎", "120.964470", "24.811973", "科技執法")]) +
          table("科學儀器(固定式)", "速限", [("新竹市北區經國路二段、磐石路口", "50", "120.958047", "24.807744", "固定式")]) +
          table("科學儀器(移動式)", "速限", rows) + "</body></html>").encode()


class TestRead(OpenpilotTestCase):
  def _placed(self, *rows, area=NTPC_AREA):
    """{what's in the data of a row's place: (road, m, UP | DOWN) or (lat, lon, heading, street)}"""
    found = mobile.placed([(*row, "", 0, None) if len(row) == 2 else row for row in rows], LINES, area)
    assert found["count"] == len(found["list"]) and found["form"] == mobile.MOBILE_FORM
    return [(row[0], row[1], row[2]) if row[0] else tuple(row[4:8]) for row in found["list"]]

  def test_kilometres(self):
    # as they're written there
    for district, place, road, m, ways in (
        ("板橋區", "板橋區臺64線快速公路20.1K(往八里)", "台64", 20100, DOWN), ("八里區", "臺64線2.65公里(往板橋)", "台64", 2650, UP),
        ("五股區", "五股區臺64線快速公路6.5K(往東)", "台64", 6500, UP), ("林口區", "臺61線11.9K+40m往八里", "台61", 11940, DOWN),
        ("林口區", "林口區臺61線12.4K+70M往桃園方向", "台61", 12470, UP), ("林口區", "林口區臺61線16K+450(往桃園)", "台61", 16450, UP),
        ("林口區", "林口區臺15線13.5K旁汕頭32號前(往八里)", "台15", 13500, DOWN), ("土城區", "土城區臺65線北向9.4公里", "台65", 9400, DOWN),
        ("淡水區", "淡水區民權路臺2線0.1K(往北市)", "台2", 100, DOWN), ("三芝區", "三芝區臺2線14.85K(往臺北)", "台2", 14850, DOWN),
        ("瑞芳區", "瑞芳區臺2丁線7K+50(往瑞芳)", "台2丁", 7050, UP), ("瑞芳區", "瑞芳區臺2線75.52K往宜蘭", "台2", 75520, UP),
        ("瑞芳區", "瑞芳區臺62線快速公路14K(往東)", "台62", 14000, UP), ("三峽區", "臺7乙線5.7K(往南)", "台7乙", 5700, UP),
        ("三峽區", "臺3線26.2K(往北)", "台3", 26200, DOWN), ("三峽區", "臺3線28.2K(往桃園)", "台3", 28200, UP),
        ("坪林區", "臺9線48.2K雙向", "台9", 48200, UP | DOWN), ("坪林區", "臺9線31.7公里雙向", "台9", 31700, UP | DOWN),
        ("坪林區", "臺9線53.4K(往宜蘭)", "台9", 53400, UP), ("雙溪區", "雙溪區臺2丙線12.1K(平雙隧道內避車彎)", "台2丙", 12100, UP | DOWN),
        ("雙溪區", "雙溪區臺2丙線15K(往雙溪)", "台2丙", 15000, UP), ("雙溪區", "雙溪區臺2丙線23.4K(往雙溪)", "台2丙", 23400, DOWN),
        ("金山區", "金山區臺2甲線1.7K往臺北方向", "台2甲", 1700, UP), ("萬里區", "臺2線49.8K(往金山)", "台2", 49800, DOWN),
        ("石碇區", "石碇區臺9線24.3K+50M(往新店)", "台9", 24350, DOWN), ("坪林區", "坪林區台九線33.2K雙向", "台9", 33200, UP | DOWN),
        ("坪林區", "臺九線48.1K往宜蘭", "台9", 48100, UP), ("板橋區", "臺六十四線20.1K(往八里)", "台64", 20100, DOWN),
        ("三峽區", "臺七乙線5.7K(往南)", "台7乙", 5700, UP)):
      assert self._placed((district, place)) == [(road, m, ways)], place
    # another way there, or the same row again: one place
    rows = ("石碇區", "石碇區臺9線21.2K(往新店)"), ("石碇區", "臺9線21.2K(往坪林)"), ("石碇區", "石碇區臺9線21.2K(往新店)")
    assert self._placed(*rows) == [("台9", 21200, UP | DOWN)] and self._placed(rows[0], rows[2]) == [("台9", 21200, DOWN)]
    # a place nobody knows the way to, or that the road is next to: either way
    for place in ("臺9線21.2K(往某處)", "臺9線21.2K", "臺2線41.5K(往金山)"):
      assert self._placed(("石碇區", place))[0][2] == UP | DOWN, place

  def test_not_placed(self):
    for place in ("中正路455-1號(往板橋)", "環漢路5段226031燈桿(往板橋)", "106線51.5K(往平溪)", "環河西路5段7K+500M(往中和)", "臺2線乾華派出所前(往金山)",
                  "臺9線999K(往宜蘭)", "臺99線3K", "臺1線165.5K", ""):  # a road there isn't, past its end, and one in 臺中
      assert self._placed(("板橋區", place)) == [], place
    with self.assertRaises(build.BuildError):
      mobile.placed([], {}, NTPC_AREA)

  def test_streets(self):
    bridge = self._placed(("板橋區", "板橋區浮洲橋(往樹林)"))
    assert len(bridge) == 1 and bridge[0][3] == "浮洲橋" and bridge == self._placed(("板橋區", "浮洲橋(板橋往樹林)"), ("板橋區", "板橋區 浮洲橋（往樹林）"))
    assert self._placed(("板橋區", "板橋區浮洲橋(往板橋)")) != bridge
    # written another way, and the same words in another district
    corner = self._placed(("土城區", "土城區明德路1段與青隆街(往清水路)"))
    assert corner[0][3] == "明德路一段" and corner == self._placed(("土城區", "明德路一段與青隆街(往清水路)。"))
    assert self._placed(("板橋區", "明德路1段與青隆街(往清水路)")) == []

  def test_ntpc(self):
    rows = [("板橋區", "板橋區臺64線快速公路20.1K(往八里)"), ("坪林區", "臺9線48.2K雙向"), ("板橋區", "板橋區浮洲橋(往板橋)"),
            ("樹林區", "中正路455-1號(往板橋)"), ("雙溪區", "雙溪區臺2丙線21公里(往基隆)"), ("雙溪區", "雙溪區臺2丙線21公里(往福隆)")]
    with mock.patch.dict(build.MIN_COUNTS, ntpc_mobile=4):
      found = mobile.ntpc(page(*rows), LINES)
      assert [row[:3] for row in found["list"]] == [["", 0, 0], ["台2丙", 21000, UP | DOWN], ["台64", 20100, DOWN], ["台9", 48200, UP | DOWN]]
      assert found["list"][2][3:] == [0, 0, 0, 0, "", "板橋區台64線快速公路20.1K(往八里)"]
      # not another table's
      other = page(*rows).replace(b"</body>", b"").replace(b"</html>", "<table><tr><td>路況</td><td>臺9線30.2K(往宜蘭)</td></tr></table>".encode())
      assert mobile.ntpc(other, LINES) == found != mobile.ntpc(other.replace("路況".encode(), "坪林區".encode()), LINES)
      # its end tags left out
      short = page(*rows).replace(b"</td>", b"").replace(b"</tr>", b"")
      assert mobile.ntpc(short, LINES) == found
      for bad in (b"", b"<html>", page(), page(*rows)[:-600], "<html>請勾選我是真實訪客".encode(), b"\xff\xfe\xfd"):
        with self.assertRaises(build.BuildError):
          mobile.ntpc(bad, LINES)
    with self.assertRaises(build.BuildError):  # the list as it is has more
      mobile.ntpc(page(*rows), LINES)

  def test_taichung(self):
    def raw(*rows, columns="\ufeff編號,轄區分局,行政區,取締地點,取締行向,速限Speed,經度,緯度"):
      return ("\ufeff" + "\n".join((columns, *(f"{n},和平分局,{row}" for n, row in enumerate(rows))))).encode()

    def read(*rows, **kw):
      with mock.patch.dict(build.MIN_COUNTS, taichung_mobile=0):
        return mobile.taichung(raw(*rows, **kw), LINES)["list"]

    assert read("和平區,東關路(臺8線)25.92公里處,北往南,50,,", "清水區,中華路(台1線165.5K處),北往南,70,,") == \
      [["台1", 165500, UP, 70, 0, 0, 0, "", "清水區中華路(台1線165.5K處)"], ["台8", 25920, DOWN, 50, 0, 0, 0, "", "和平區東關路(台8線)25.92公里處"]]
    # 臺7甲線's kilometres in 宜蘭
    assert read("和平區,東崎路(臺7甲線)12.5公里處,南往北,40,,") == [] != read("和平區,中興路(臺7甲線)46.347公里處,南往北,30,,")
    assert [read(f"和平區,東關路(臺8線)25.92公里處,{way},40,,")[0][2] for way in ("東西向", "東往西", "西往東", "下坡處")] == [UP | DOWN, DOWN, UP, UP | DOWN]
    # a street by the file's position, if it's filled in and there; by the street of the row only
    row = "西區,向上路一段30號近大進街口,{},60/40,{},{}"
    assert read(row.format("南往北", "120.6613", "24.14674")) == [["", 0, 0, 60, 24146740, 120661300, 0, "向上路一段30號", "西區向上路一段30號近大進街口"]]
    for way in ("雙向", "往市區"):
      assert read(row.format(way, "120.6613", "24.14674"))[0][6] == BOTH_WAYS_UNKNOWN
    for lon, lat in (("", ""), ("121.5", "25.05"), ("24.14674", "120.6613"), ("x", "y")):
      assert read(row.format("南往北", lon, lat)) == [], (lon, lat)
    # else where its two streets meet; the slow lane's limit isn't the cars'
    known = read("西區,臺灣大道二段近中興街口(機/慢車道限速40公里),西往東,60/40,,")
    assert len(known) == 1 and known[0][3] == 60 and known[0][7] == "台灣大道二段"
    assert [row[3] for row in read("和平區,東關路(臺8線)17.5公里處(慢車道),雙向,40,,", "和平區,東關路(臺8線)19公里處,雙向,40,,")] == [0, 40]
    slow = [row for row in SHIPPED["mobile_taichung"]["list"] if "慢車道)" in row[-1] and "限速" not in row[-1]]
    assert slow and all(row[3] == 0 for row in slow)
    for bad in (raw(columns="a,b"), b"<html>", raw()):
      with self.assertRaises(build.BuildError):
        mobile.taichung(bad, LINES)

  def test_hsinchu(self):
    def read(*rows, at=("120.954317", "24.808516")):
      with mock.patch.dict(build.MIN_COUNTS, hsinchu_mobile=0):
        return mobile.hsinchu(hsinchu_page(*((place, limit, at[0], at[1], "移動式") for place, limit in rows)), LINES)["list"]

    # as they're written there, and only the rows of these
    assert read(("新竹市北區竹光路竹光國中（往北）", "50")) == [["", 0, 0, 50, 24808516, 120954317, 0, "竹光路竹光國中", "北區竹光路竹光國中(往北)"]]
    for place, heading in (("新竹市北區竹光路184巷口(往南)", 180), ("新竹市東區公道五路二段160號往西(快車道)", 270),
                           ("新竹市北區西濱路1段興濱路口 (南下)", 180), ("新竹市香山區竹香北路往東（延平路一段357巷）", 90),
                           ("新竹市北區西濱路一段61巷口(北上)", 0),
                           # not a way: streets' names, and none said
                           ("新竹市東區食品路53號對面(往東山街方向)", BOTH_WAYS_UNKNOWN), ("新竹市東區中華路一段1巷40號(往東仰德路)", BOTH_WAYS_UNKNOWN),
                           ("新竹市東區自由路三民國小前", BOTH_WAYS_UNKNOWN), ("新竹市東區寶山路277號(往市區)", BOTH_WAYS_UNKNOWN)):
      assert [row[6] for row in read((place, "50"))] == [heading], place
    # a 省道's kilometre is on its line, whatever its position there
    on_roads = read(("新竹市香山區台1線88.2公里（往南）", "60"), ("新竹市北區台15線75.5K南下", "60"), ("新竹市香山區台61線西濱公路80.4K（北上快車道）", "80"))
    assert [row[:4] for row in on_roads] == [["台1", 88200, UP, 60], ["台15", 75500, UP, 60], ["台61", 80400, DOWN, 80]]
    # its side road's: on that street, and not with the side road's limit, that the cars beside it may take for theirs
    side, = read(("新竹市香山區台61線西濱公路84.3K(南下側車道)", "50"))
    assert side[:4] == ["", 0, 0, 0] and side[6:8] == [235, "西濱路六段"]
    assert read(("新竹市香山區台61線西濱公路12.3K(南下側車道)", "50"))[0][3] == 0
    for lon, lat in (("", ""), ("121.5", "25.05"), ("24.808516", "120.954317")):  # not in the city
      assert read(("新竹市北區竹光路184巷口(往南)", "50"), at=(lon, lat)) == [], (lon, lat)
    whole = hsinchu_page(*((f"新竹市北區竹光路{n}號(往南)", "50", f"120.95{n:04}", "24.808516", "移動式") for n in range(build.MIN_COUNTS["hsinchu_mobile"])))
    assert mobile.hsinchu(whole, LINES)["count"] == build.MIN_COUNTS["hsinchu_mobile"]
    for bad in (b"", b"<html>", hsinchu_page(), whole[:-900], whole.replace("移動式".encode(), "固定式".encode()), page(("板橋區", "臺64線20.1K(往八里)"))):
      with self.assertRaises(build.BuildError):
        mobile.hsinchu(bad, LINES)

  def test_taipei(self):
    with open(mobile.TAIPEI_PATH, newline="", encoding="utf-8") as f:
      rows = list(csv.DictReader(f))
    # the list's, whole: so that the next one can be compared with it. 北投區 has no 8
    counts = {"大同區": 20, "萬華區": 40, "中山區": 49, "大安區": 21, "中正區(一)": 34, "中正區(二)": 11, "松山區": 26, "信義區": 23,
              "士林區": 41, "北投區": 42, "文山區(一)": 18, "文山區(二)": 21, "南港區": 23, "內湖區": 54}
    numbers = {(row["district"], int(row["number"])) for row in rows}
    assert numbers == {(district, n) for district, count in counts.items() for n in range(1, count + 1)} - {("北投區", 8)}
    placed = [row for row in rows if row["street"]]
    for row in rows:
      assert row["place"] and all(bool(row[column]) == bool(row["street"]) for column in ("lat", "lon", "heading")), row
    for row in placed:
      lat, lon, heading, on = float(row["lat"]), float(row["lon"]), int(row["heading"]), row["street"]
      # the city, or the bridges' other ends: the polygon is a little inside it
      assert any(in_taipei(lat + dy, lon + dx) for dy in (-0.012, 0., 0.012) for dx in (0., 0.012, 0.024)), row
      assert -1 <= heading < 360, row
      words = row["place"]
      # what it's put on is what it says, and an elevated road never by the name of the one under it
      name = street_of(on, "", "secondary").name
      assert name[:2] in words.replace("環快", "環河快"), row
      assert ("高架" in on or "快速" in on) == any(said in words for said in ("高架", "快速", "環快")), row
      # the way it says: 往北, 南向北, 東往西. As the street goes there
      if (way := re.search(r"(?:[東西南北][往向]|往)([東西南北])(?![投安])", words)) is not None:
        assert heading >= 0 and abs((heading - build.HEADINGS[way[1]] + 180.) % 360. - 180.) < 90., row
    places = mobile.taipei()
    # with the groups', and with nothing when there's no data
    assert set(places) < set(mobile.mobile_places(SHIPPED)) and mobile.mobile_places({}) == []
    assert len(places) == len({(row["lat"], row["lon"], row["heading"], row["street"]) for row in placed}) >= 230
    assert all(place.limit == 0 and not place.road for place in places)


class TestShipped(OpenpilotTestCase):
  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    cls.places, cls.tw = mobile.mobile_places(SHIPPED), shipped()

  def test_places(self):
    for group, area in zip(MOBILE, (NTPC_AREA, TAICHUNG_AREA, HSINCHU_AREA), strict=True):
      data = SHIPPED[group]
      assert data["count"] == len(data["list"]) >= build.MIN_COUNTS[f"{group.removeprefix('mobile_')}_mobile"]
      (south, west), (north, east) = area
      for road, m, ways, limit, lat, lon, heading, street, place in data["list"]:
        assert limit in (0, *range(20, 100, 10)) and place, place
        if road:
          there = mobile.place_at(LINES[road]["line"], m)
          assert there is not None and ways in (UP, DOWN, UP | DOWN) and not street, place
          lat, lon = there[0] * 1e6, there[1] * 1e6
        else:
          assert len(street) >= 2 and not ways and (heading == BOTH_WAYS_UNKNOWN or 0 <= heading % BOTH_WAYS < 360), place
        assert south * 1e6 <= lat <= north * 1e6 and west * 1e6 <= lon <= east * 1e6, place

  def test_known_streets(self):
    known = mobile.known_streets()
    with open(mobile.STREETS_PATH, newline="", encoding="utf-8") as f:
      assert len(list(csv.reader(f))) == len(known) + 1  # each once
    for name, (lat, lon, _, street) in known.items():
      district, place, way = name.split("|")
      assert mobile.key(district, place, way) == name, name  # as it's looked for
      south, west = min(NTPC_AREA[0], TAICHUNG_AREA[0]), min(NTPC_AREA[0][1], TAICHUNG_AREA[0][1])
      assert south[0] * 1e6 < lat and west * 1e6 < lon and street, name

  def test_all_on_the_roads(self):
    # each of them is warned of from where it's looked at
    put = sum(spot.mobile for road in self.tw.roads.values() for ways in road.spots.values() for _, spot in ways)
    assert put == sum(len(place.ways) for place in self.places)
    streets = [camera for cell in self.tw.cells.values() for camera in cell if camera.spot.mobile]
    assert len(streets) == sum(not place.road for place in self.places)
    for camera in streets:
      heading = 0. if camera.heading < 0 else camera.heading % BOTH_WAYS
      lat = camera.lat - 200. * math.cos(math.radians(heading)) / M_PER_DEG
      lon = camera.lon - 200. * math.sin(math.radians(heading)) / M_PER_DEG / math.cos(math.radians(camera.lat))
      found = {f.spot.id: f for f in self.tw.cameras(lat, lon, float(heading), Way("", "secondary", camera.address))}
      assert camera.spot.id in found and abs(found[camera.spot.id].distance - 200.) < 2., camera
    ids = [spot.id for road in self.tw.roads.values() for ways in road.spots.values() for _, spot in ways if spot.mobile]
    assert len(set(ids)) == len(ids) and not set(ids) & {camera.spot.id for cell in self.tw.cells.values() for camera in cell}

  def test_no_limit_of_a_road(self):
    without = shipped(**{group: {} for group in MOBILE})
    for name, road in self.tw.roads.items():
      assert road.segments == without.roads[name].segments, name
    for camera in (c for cell in self.tw.cells.values() for c in cell if c.spot.mobile):
      assert camera.warn_only

  def test_data_from_before(self):
    # an update from a TOP without them: it stays in use, with the places that come with this one
    folder = self.enterContext(tempfile.TemporaryDirectory())
    path = os.path.join(folder, "tw_limits.json.gz")
    old = {group: SHIPPED[group] for group in tw_limits.GROUPS if group not in MOBILE} | {"version": tw_limits.VERSION, "built": "2099-01-01"}
    tw_limits.write_data(old | {"taipei": {"count": 1, "streets": {"某路": 40}, "date": "2099-01-01"}}, path)
    data = read_data(path)
    assert data is not None and all(data[group] == {} for group in MOBILE)
    with mock.patch.object(tw_limits, "installed_path", lambda: path):
      newest = tw_limits.newest_data() or {}
    assert newest["taipei"]["streets"] == {"某路": 40} and all(newest[group] == SHIPPED[group] for group in MOBILE)


class TestWarned(OpenpilotTestCase):
  @classmethod
  def setUpClass(cls):
    super().setUpClass()
    cls.tw = shipped()

  def _drive(self, name: str, highway: str, start: float, end: float, on: bool = True) -> list[tuple[float, float, int, bool]]:
    """along a road from one kilometre to another: [(where it was, m to it, its limit, mobile)] of each camera warned of"""
    self.tw.reset()
    watch, told, m, t, up = CameraWatch(), [], start, 0., end > start
    while (m < end) == up:
      place = at(name, m, up)
      way = Way(name[1:], highway)
      self.tw.update(t, *place, SPEED * 0.2, way)
      watch.update(0.2, SPEED, self.tw.cameras(*place, way, on))
      if watch.ahead is not None and (not told or told[-1][0] != watch.ahead.spot.id):
        told.append((watch.ahead.spot.id, m, watch.ahead.distance, watch.ahead.spot.limit, watch.ahead.spot.mobile))
      m += (SPEED if up else -SPEED) * 0.2
      t += 0.2
    return [(m, distance, limit, is_mobile) for _, m, distance, limit, is_mobile in told]

  def test_where_it_was_missed(self):
    # 台64 at 20.1 K to 八里, in 板橋: the police's list has it, 警政署's of the fixed ones doesn't
    to_bali = self._drive("台64", "trunk", 21900., 19900.)
    here = [(m - distance, limit) for m, distance, limit, is_mobile in to_bali if is_mobile]
    assert len(here) == 1 and abs(here[0][0] - 20100.) < 5. and here[0][1] == 60
    assert all(distance > 1000. for m, distance, *_ in to_bali if abs(m - distance - 20100.) < 5.)
    # not for the other way, nor turned off
    assert not any(is_mobile for *_, is_mobile in self._drive("台64", "trunk", 18300., 20400.))
    assert not any(is_mobile for *_, is_mobile in self._drive("台64", "trunk", 21900., 19900., on=False))

  def test_the_limit(self):
    # the list's, or the road's own there
    road = self.tw.roads["台64"]
    (s, spot), = [(s, spot) for s, spot in road.spots[False] if spot.mobile and s == -20100.]
    segment, _ = road.at(s, False)
    assert segment is not None and spot.limit == segment.limit
    assert {spot.limit for _, spot in self.tw.roads["台8"].spots[True] if spot.mobile} == {30, 40, 50, 60}

  def test_a_street(self):
    place = next(p for p in mobile.mobile_places(SHIPPED) if p.street == "溪城路")
    lat, lon = place.lat, place.lon
    k = math.cos(math.radians(lat)) * M_PER_DEG
    heading = float(place.heading)
    before = lat - 300. * math.cos(math.radians(heading)) / M_PER_DEG, lon - 300. * math.sin(math.radians(heading)) / k
    on = Way("", "secondary", "溪城路")
    found = [f for f in self.tw.cameras(*before, heading, on) if f.spot.mobile]
    assert [round(f.distance) for f in found] == [300] and found[0].spot.limit == 0
    after = lat + 300. * math.cos(math.radians(heading)) / M_PER_DEG, lon + 300. * math.sin(math.radians(heading)) / k
    for other in ((*before, heading, Way("", "secondary", "大觀路")), (*after, (heading + 180.) % 360., on)):
      assert not [f for f in self.tw.cameras(*other) if f.spot.mobile]
    assert not [f for f in self.tw.cameras(*before, heading, on, mobile=False) if f.spot.mobile]
    # and it doesn't correct the street's limit
    assert self.tw.update(1., *before, heading, 5., on).source != "camera"

  def _near(self, place: mobile.MobilePlace, heading: float, name: str, highway: str = "secondary", away: float = 200.) -> list[int]:
    """[m to it] from away m before it, going heading on a street of this name"""
    lat = place.lat - away * math.cos(math.radians(heading)) / M_PER_DEG
    lon = place.lon - away * math.sin(math.radians(heading)) / M_PER_DEG / math.cos(math.radians(place.lat))
    here = {(round(c.lat, 6), round(c.lon, 6), c.heading, c.address): c.spot.id for cell in self.tw.cells.values() for c in cell if c.spot.mobile}
    spot = here[round(place.lat, 6), round(place.lon, 6), place.heading, place.street]
    return [round(f.distance) for f in self.tw.cameras(lat, lon, heading, Way("", highway, name)) if f.spot.id == spot]

  def test_taipei(self):
    # an elevated road's isn't told of under it, nor the other way there; and the other way round
    over = next(p for p in mobile.taipei() if p.street == "市民高架道路" and p.heading == 102)
    for name in ("市民大道高架道路", "市民大道一段", "中山北路一段"):
      assert self._near(over, 102., name) == ([200] if "高架" in name else []), name
    assert self._near(over, 282., "市民大道高架道路") == []
    under = next(p for p in mobile.taipei() if p.street == "市民大道四段" and p.heading < 180)
    assert self._near(under, float(under.heading), "市民大道四段") == [200] and self._near(under, float(under.heading), "市民大道高架道路") == []
    # OSM's own name of it
    fast = next(p for p in mobile.taipei() if p.street == "環河快速道路" and p.heading < 90)
    assert self._near(fast, float(fast.heading), "環河南路快速道路") == [200] and self._near(fast, float(fast.heading), "環河南路三段") == []

  def test_across(self):
    # 往北 of a street to the west: as a fixed one's, more than STREET_ANGLE off. Not the other way of it
    place = next(p for p in mobile.mobile_places(SHIPPED) if p.street.startswith("牛埔東路"))
    assert place.heading == 0 and self._near(place, 70., "牛埔東路") == [200] and self._near(place, 250., "牛埔東路") == []
    # of one straight across it may be either
    place = next(p for p in mobile.mobile_places(SHIPPED) if p.street == "竹香北路竹香吊橋")
    assert place.heading == 270 and [self._near(place, h, "竹香北路") for h in (178., 358.)] == [[200], [200]]

  def test_side_road(self):
    # 台61's side road in 新竹: told of there, not on the expressway beside it
    place = next(p for p in mobile.mobile_places(SHIPPED) if p.street == "西濱路六段" and p.heading == 235)
    assert self._near(place, 235., "西濱路六段", "primary") == [200] and self._near(place, 235., "西部濱海快速公路", "trunk") == []

  def test_ways(self):
    # 往 is one way of the road: the file's up or down is the cars' that go there
    for road, m, up, to in (("台2", 34800., False, (25.168, 121.445)), ("台9", 23100., True, (24.757, 121.753)), ("台65", 7000., False, (25.036, 121.45)),
                            ("台61", 18100., True, (24.8, 121.0)), ("台62", 13300., True, (25.109, 121.806)), ("台2甲", 3400., True, (25.047, 121.517))):
      assert any(spot.mobile and abs(abs(s) - m) < 1. for s, spot in self.tw.roads[road].spots[up]), (road, m)
      here, further = at(road, m, up), at(road, m + (3000. if up else -3000.), up)
      away = [math.hypot(p[0] - to[0], (p[1] - to[1]) * 0.9) for p in (here, further)]
      assert away[1] < away[0], (road, m)
