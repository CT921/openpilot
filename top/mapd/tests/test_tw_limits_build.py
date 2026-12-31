"""TOP: the government's files read into tw_limits' data, and refused when they aren't what they should be"""
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.top.mapd.freeway_traffic.roads import network
from openpilot.top.mapd.tw_limits import SHIPPED_PATH, build, camera_places, read_data
from openpilot.top.mapd.tw_limits.build import BOTH_WAYS, BOTH_WAYS_UNKNOWN, BuildError

SIGN_COLUMNS = ("公路編號", "坐標-E-WGS84", "坐標-N-WGS84", "起點樁號", "性質", "牌面內容", "現況", "備註", "牌面方向", "設置位置")
ANY_COUNT = mock.patch.dict(build.MIN_COUNTS, dict.fromkeys(build.MIN_COUNTS, 0))


def csv_file(columns, rows, encoding="cp950") -> bytes:
  return "\r\n".join(",".join(str(c) for c in row) for row in [columns, *rows]).encode(encoding)


def at(m: float) -> tuple[float, float]:
  """a straight road north, its kilometres from 23.0"""
  return 23. + m / build.M_PER_DEG, 120.5


def km(m: int) -> str:
  return f"{m // 1000}K+{m % 1000:03d}"


def post(m, route="台3", pos=None):
  lat, lon = pos or at(m)
  return route, f"{lon:.7f}", f"{lat:.7f}", km(m)


def sign(m, limit, way="順向", note="", route="台3", state="良好", kind="限5", place="右側"):
  return *post(m, route), kind, limit, state, note, way, place


def provincial(signs, posts=None, route="台3"):
  posts = [post(m, route) for m in range(0, 10001, 500)] if posts is None else posts
  with ANY_COUNT:
    data = build.provincial(csv_file(SIGN_COLUMNS, signs), csv_file(SIGN_COLUMNS[:4], posts))
  return data["routes"].get(route)


class TestText(OpenpilotTestCase):
  def test_kilometre(self):
    for text, m in (("12K+345", 12345), ("0K+000", 0), (" 3K + 050 ", 3050), ("155K+7", 155007)):
      assert build.kilometre(text) == m, text
    for text in ("", "12", "12K", "-1K+000", "abc"):
      assert build.kilometre(text) is None, text

  def test_routes(self):
    for text, route in (("台1", "台1"), ("臺61乙", "台61乙"), ("台9線", "台9"), ("台6２", "台62")):
      assert build.provincial_route(text) == route
    for text in ("台16臨29", "市道110", "", "台"):
      assert build.provincial_route(text) is None
    for text, route in (("國道1號", "國1"), ("國道3甲", "國3甲"), ("國道3號甲線", "國3甲"), ("國道10號", "國10"),
                        ("國道1號高架路段", None), ("快速公路", None)):
      assert build.freeway_route(text) == route

  def test_tables(self):
    for encoding in ("cp950", "utf-8", "utf-8-sig"):
      assert build.read_csv(csv_file(("路線", " 速限 "), [("國道1號", 100), ("", "")], encoding), ("速限",)) == [{"路線": "國道1號", "速限": "100"}]
    for raw in (b"", b"<html>error</html>", csv_file(("a", "b"), [(1, 2)]), b"\xff\xfe\x00\x80"):
      with self.assertRaises(BuildError):
        build.read_csv(raw, ("速限",))


class TestSigns(OpenpilotTestCase):
  def test_both_ways(self):
    road = provincial([sign(1000, 60), sign(4000, 50), sign(4100, 70, "逆向"), sign(2000, 40, "雙向")])
    assert road["up"] == [[1000, 60, 0], [2000, 40, 0], [4000, 50, 0]]
    assert road["down"] == [[4100, 70, 0], [2000, 40, 0]]  # in the order they're passed

  def test_not_for_cars(self):
    for note in ("總重20噸以上大貨車", "急彎路段聯結車最高速限", "公車速限", "機慢車道", "慢車道", "南下外側車道", "側車道", "匝道限速", "叉路速限", "工區限速",
                 "為施工工地臨時裝設", "可變性標誌", "未使用", "無設施"):
      assert provincial([sign(1000, 60), sign(2000, 50, note=note)])["up"] == [[1000, 60, 0]], note
    for note in ("快車道", "快慢分隔島", "其他車種", "南下內側車道", "左側", "該路段拍照困難，於夜間施工一併拍攝", "人行道禁止停車"):
      assert provincial([sign(1000, 60), sign(2000, 50, note=note)])["up"][1:] == [[2000, 50, 0]], note

  def test_too_high(self):
    # a slip in one row (Dec 2026: 90 on one other road's sign, 100 on 快速公路) isn't the road's, nor the end of the update
    assert provincial([sign(1000, 60), sign(3000, 120), sign(5000, 70)])["up"] == [[1000, 60, 0], [5000, 70, 0]]
    assert provincial([sign(1000, 90, route="台61"), sign(3000, 120, route="台61"), sign(5000, 110, route="台61")], route="台61")["up"] == \
      [[1000, 90, 0], [5000, 110, 0]]

  def test_checked(self):
    # what's made is what a device takes from the tw-limits branch (its workflow makes it with this)
    with mock.patch.object(build.check, "routes_problem", return_value="台3: no"), self.assertRaisesRegex(BuildError, "台3: no"):
      provincial([sign(1000, 60)])

  def test_not_signs(self):
    for bad in (sign(2000, 0), sign(2000, 1), sign(2000, 15), sign(2000, 20), sign(2000, "X"),
                sign(2000, 200), sign(2000, 50, way=""), sign(2000, 50, state="已拆除"),
                sign(2000, 50, kind="限3"), sign(2000, 50, route="台3臨1")):
      assert provincial([sign(1000, 60), bad])["up"] == [[1000, 60, 0]], bad

  def test_one_place(self):
    # a road's two signs at a place: the higher is a car's, the other one the slow lane's
    assert provincial([sign(1000, 50), sign(1010, 70)])["up"] == [[1000, 70, 50]]
    # an expressway's: trucks'
    assert provincial([sign(1000, 80, route="台61"), sign(1010, 90, route="台61")], route="台61")["up"] == [[1000, 90, 0]]

  def test_expressway_ramps(self):
    signs = [sign(m, limit, route="台64") for m, limit in ((500, 40), (1000, 80), (3000, 40), (4000, 80), (5000, 50), (5500, 50), (7000, 60))]
    # before the first one of the expressway: not known. Between: the expressway's, or the sign's if OSM has that
    assert provincial(signs, route="台64")["up"] == [[1000, 80, 0], [3000, 80, 40], [4000, 80, 0], [5000, 80, 50], [5500, 80, 50], [7000, 60, 0]]

  def test_expressway_steps(self):
    # it never goes down more than 20 at once (公路局's table says so): 台84's 60 between 90 and 90 is a ramp's
    signs = [sign(m, limit, route="台84") for m, limit in ((1000, 90), (3000, 60), (8000, 90), (9000, 70), (9500, 50))]
    assert provincial(signs, route="台84")["up"] == [[1000, 90, 0], [3000, 90, 60], [8000, 90, 0], [9000, 70, 0], [9500, 70, 50]]

  def test_low_between_high(self):
    def up(*signs):
      return provincial([sign(m, limit, place=place) for m, limit, place in signs])["up"]
    middle, side = "中央", "右側"
    # a divided road's signs in its middle, the slow lane's at its side (台1 at 橋頭): the road's limit
    assert up((1000, 60, middle), (1500, 30, side), (1700, 30, side), (2000, 60, side)) == [[1000, 60, 0], [1500, 60, 30], [1700, 60, 30], [2000, 60, 0]]
    assert up((1000, 60, side), (1500, 40, side), (2000, 70, middle)) == [[1000, 60, 0], [1500, 60, 40], [2000, 70, 0]]
    assert up((1000, 60, side), (1500, 40, middle), (2000, 60, side)) == [[1000, 60, 0], [1500, 60, 40], [2000, 60, 0]]
    # the road's of two at one place is the one in the middle
    assert up((1000, 40, side), (1010, 60, middle), (1500, 30, side), (2000, 60, side)) == [[1000, 60, 40], [1500, 60, 30], [2000, 60, 0]]
    # a mountain road, without one in the middle: the bend's own
    assert up((1000, 50, side), (1500, 30, side), (2000, 50, side)) == [[1000, 50, 0], [1500, 30, 50], [2000, 50, 0]]
    # 50 in the middle between 70s is the road's own stretch; at the side it's the slow lane's
    assert up((1000, 70, middle), (1500, 50, middle), (2000, 70, middle)) == [[1000, 70, 0], [1500, 50, 70], [2000, 70, 0]]
    assert up((1000, 70, middle), (1500, 50, side), (2000, 70, middle)) == [[1000, 70, 0], [1500, 70, 50], [2000, 70, 0]]
    # lower for good, a long way, or by 10 only: the road's
    for signs in (((1000, 60, middle), (1500, 40, side), (2000, 40, side)), ((1000, 60, middle), (1500, 40, side), (4600, 60, middle)),
                  ((1000, 60, middle), (1500, 50, side), (2000, 60, middle)), ((1500, 30, side), (2000, 60, middle))):
      assert up(*signs) == [[m, limit, 0] for m, limit, _ in signs], signs
    # 40 lower: a side road's on any road, when the road's comes again; when it doesn't, OSM may tell
    assert up((1000, 70, side), (1500, 30, side), (2000, 70, side)) == [[1000, 70, 0], [1500, 70, 30], [2000, 70, 0]]
    assert up((1000, 70, side), (1500, 30, side), (5000, 70, side)) == [[1000, 70, 0], [1500, 30, 70], [5000, 70, 0]]
    # the other way it's passed in the other order
    down = [sign(m, limit, "逆向", place=place) for m, limit, place in ((3000, 60, middle), (2500, 30, side), (2000, 60, middle))]
    assert provincial(down)["down"] == [[3000, 60, 0], [2500, 60, 30], [2000, 60, 0]]

  def test_line(self):
    # straight: its ends are enough. A post placed 5 km off, and one of another kilometre, are left out
    assert [len(p) for p in provincial([sign(1000, 60)])["line"]] == [2]
    posts = [post(m) for m in range(0, 10001, 500)]
    posts[4] = post(2000, pos=(23.1, 120.55))
    posts[9] = post(4500, pos=at(9000))
    line = provincial([sign(1000, 60)], posts)["line"]
    assert line == [[[0, 23000000, 120500000], [10000, round(at(10000)[0] * 1e6), 120500000]]]
    # a city's part without posts: a gap, and what's in it isn't the road's
    posts = [post(m) for m in (*range(0, 3001, 500), *range(6000, 9001, 500))]
    road = provincial([sign(1000, 60)], posts)
    assert [(p[0][0], p[-1][0]) for p in road["line"]] == [(0, 3000), (6000, 9000)]
    # nor a sign placed off it: it says nothing about the signs next to it
    far = (*post(4500, pos=(23.3, 120.6)), "限5", 80, "良好", "", "順向", "右側")
    assert provincial([sign(1000, 60), far], posts)["up"] == [[1000, 60, 0]]

  def test_line_through_both_sides(self):
    # signs on the road's two sides at one place: one point, not a line across it
    _, lon = at(1000)
    side = [(*post(m, pos=(at(m)[0], lon + dx)), "限5", 50, "良好", "", way, "右側") for m, dx, way in ((1000, 2e-4, "順向"), (1005, -2e-4, "逆向"))]
    points = [p for piece in provincial(side)["line"] for p in piece]
    assert all(abs(p[2] - 120500000) < 20 for p in points)

  def test_not_whole(self):
    signs, posts = csv_file(SIGN_COLUMNS, [sign(1000, 60)]), csv_file(SIGN_COLUMNS[:4], [post(m) for m in range(0, 5000, 500)])
    with self.assertRaises(BuildError):
      build.provincial(signs, posts)
    with ANY_COUNT, self.assertRaises(BuildError):  # another table of the same columns
      build.provincial(csv_file(SIGN_COLUMNS, [sign(1000, 60, kind="警4")]), posts)


POST_COLUMNS = ("國道編號", "隸屬縣市", "坐標X-WGS84", "坐標Y-WGS84", "公告樁號", "性質", "牌面內容", "方向與備註")


def freeway_posts(roads: dict[str, tuple[int, int]], signs=()) -> bytes:
  """高公局's signs file: straight roads north, a post every 100 m on each carriageway, and other signs"""
  rows: list[tuple] = []
  for i, (road, (first, last)) in enumerate(roads.items()):
    for m in range(first, last + 1, 100):
      for way, aside in (("南下", 0.), ("北上", 3e-4)):
        rows.append((road, "", f"{120.5 + i * 0.1 + aside:.7f}", f"{at(m)[0]:.7f}", m, "指45", f"{m // 1000:03d}K+{m % 1000:03d}", way))
    rows.append((road, "", "120.9", "23.5", "", "限5", "100", "南下"))
    # neither a post nor a speed limit: kilometres on another kind of sign, past its end, and a height or a distance
    rows += [(road, "", f"{120.5 + i * 0.1:.7f}", f"{at(m)[0]:.7f}", "", "指37", f"{m // 1000:03d}K+{m % 1000:03d}", "南下")
             for m in range(last + 500, last + 1001, 100)]
    rows += [(road, "", f"{120.5 + i * 0.1:.7f}", f"{at(last - 1700)[0]:.7f}", "", "限2", "70", way) for way in ("南下", "東行")]
    rows += [(road, "", f"{120.5 + i * 0.1 + aside:.7f}", f"{at(m)[0]:.7f}", "", "限5", limit, way) for r, m, aside, limit, way in signs if r == road]
  return csv_file(POST_COLUMNS, rows)


FREEWAY_ROWS = [("國道1號", "大安溪橋(北向15K處、南向15K+600處)以北", 100), ("國道1號", "大安溪橋(北向15K處、南向15K+600處)至楠梓交流道(35K)", 110),
                ("國道1號", "楠梓交流道(35K)以南", 100), ("國道1號", "五甲交流道(37K)以南", 80), ("國道1號", "漁港路(38K)以南", 60),
                ("國道3甲", "全線(西向4K+200~3K+800最高速限降為70公里/小時)", 80), ("國道8號", "南133區道(4K)以西", 80), ("國道8號", "南133區道(4K)以東", 100),
                ("註1：施工區等特殊路段與一般路段不同", "", "")]


class TestFreeway(OpenpilotTestCase):
  ROADS = {"國道1號": (0, 40000), "國道3甲": (0, 6000), "國道8號": (0, 15000), "國道1號高架路段": (14000, 30000), "國道9號": (0, 1000)}

  def _freeway(self, rows=None, signs=()):
    with ANY_COUNT:
      return build.freeway(csv_file(("路線", "路段", "速限"), rows or FREEWAY_ROWS), freeway_posts(self.ROADS, signs))["routes"]

  def test_ranges(self):
    routes = self._freeway()
    end = build.END_M
    assert set(routes) == {"國1", "國3甲", "國8"}
    assert routes["國1"]["up"] == [[0, 100, 0], [15600, 110, 0], [35000, 100, 0], [37000, 80, 0], [38000, 60, 0]]
    assert routes["國1"]["down"] == [[end, 60, 0], [38000, 80, 0], [37000, 100, 0], [35000, 110, 0], [15000, 100, 0]]
    assert routes["國3甲"]["up"] == [[0, 80, 0]]
    assert routes["國3甲"]["down"] == [[end, 80, 0], [4200, 70, 0], [3800, 80, 0]]  # its part, westbound only
    assert routes["國8"]["up"] == [[0, 80, 0], [4000, 100, 0]]
    # between the two carriageways, not from one to the other as a zigzag; no 國道1號高架路段's
    assert routes["國1"]["line"] == [[[0, 23000000, 120500150], [40000, round(at(40000)[0] * 1e6), 120500150]]]

  def test_ends(self):
    # 國8 to its east end at 15K: down by the signs, not the table's 100. Not trucks' 90, a ramp's, one off the road, the
    # other carriageway's, one further away than the end's, nor one higher again
    signs = [("國道8號", m, aside, limit, way) for m, aside, limit, way in (
      (12000, 0., 60, "東行"), (13500, 0., 90, "東行"), (13600, 0., 80, "東行、中央側"), (13700, 0., 40, "東行"), (13800, 1e-3, 60, "東行"),
      (13900, 0., 60, "西行"), (14000, 0., 60, "仁德系統交流道"), (14500, 0., 60, "東行"), (14700, 0., 70, "東行"),
      (1500, 0., 70, "西行"), (500, 0., 60, "西行"))]
    road = self._freeway(signs=signs)["國8"]
    assert road["up"] == [[0, 80, 0], [4000, 100, 0], [13600, 80, 100], [14500, 60, 100]]
    assert road["down"] == [[build.END_M, 100, 0], [4000, 80, 0], [1500, 70, 80], [500, 60, 80]]
    # the table's own where it's as low
    assert self._freeway(signs=[("國道1號", 39000, 0., 60, "南下"), ("國道1號", 38500, 0., 80, "南下")])["國1"]["up"][-1] == [38000, 60, 0]

  def test_part_of_a_range(self):
    # a part's own limit in the row of a range that isn't the whole road
    assert build.freeway_ranges("坪林(15K)以北(南向10K~12K+500最高速限降為70公里/小時)", 80) == \
      [(True, 0, 15000, 80), (False, 0, 15000, 80), (True, 10000, 12500, 70)]
    assert build.freeway_ranges("Ａ（１Ｋ）至Ｂ（３Ｋ＋５００）", 80) == [(True, 1000, 3500, 80), (False, 1000, 3500, 80)]

  def test_unknown_words(self):
    # a row it doesn't know isn't guessed at: the last data is kept
    for text in ("某交流道附近", "中和交流道以北", "夜間全天", "35K"):
      with self.assertRaises(BuildError):
        self._freeway([*FREEWAY_ROWS, ("國道3號", text, 90)])
    for row in (("國道3號", "全線", "一百"), ("快速公路", "全線", 90), ("國道3號", "全線", 30)):
      with self.assertRaises(BuildError):
        self._freeway([*FREEWAY_ROWS, row])

  def test_files_that_are_not_it(self):
    rows, posts = csv_file(("路線", "路段", "速限"), FREEWAY_ROWS), freeway_posts(self.ROADS)
    with ANY_COUNT:
      # a road without posts: OSM's limits there
      assert set(build.freeway(rows, freeway_posts({"國道1號": (0, 40000)}))["routes"]) == {"國1"}
      for bad in ((b"<html>", posts), (rows, b"<html>"), (rows, b""), (posts, rows)):
        with self.assertRaises(BuildError):
          build.freeway(*bad)
    with self.assertRaises(BuildError):  # not all of them
      build.freeway(rows, posts)

  def test_first_one(self):
    # a device's first 國道 and 臺北市 have no last ones to be compared with: as much of them as there has to be of the next
    real = {"roads": 95, "signs": 11622, "posts": 30089, "limits": 10545, "freeways": 10, "freeway_posts": 23975, "cameras": 1729,
            "freeway_cameras": 166, "streets": 35, "ntpc_mobile": 220, "taichung_mobile": 119, "hsinchu_mobile": 72}
    assert set(real) == set(build.MIN_COUNTS)
    for what, least in build.MIN_COUNTS.items():
      assert 0.6 * real[what] <= least <= 0.9 * real[what], what


class TestCameras(OpenpilotTestCase):
  def test_headings(self):
    for text, heading in (("南向北", 0), ("北往南", 180), ("往東", 90), ("西向", 270), ("南下方向", 180), ("北上車道", 0), ("東南向西北", 315),
                          ("介壽路往北", 0), ("往南下方向", 180), ("往北上方向", 0), ("東往西(雙向)", BOTH_WAYS_UNKNOWN), ("往東(超速)", 90),
                          ("北向南車道", 180), ("北向南、南向北", BOTH_WAYS), ("西往東,東往西", BOTH_WAYS + 90), ("北向南、西向東", BOTH_WAYS_UNKNOWN),
                          # places' names, not ways
                          ("往南崁方向", None), ("往東勢", None), ("往西螺方向", None), ("往北投、石牌", None), ("由北往南投", None),
                          ("南北雙向", BOTH_WAYS), ("東西雙向(區間測速)", BOTH_WAYS + 90), ("東西向", BOTH_WAYS + 90), ("雙向", BOTH_WAYS_UNKNOWN),
                          ("往大溪方向", None), ("單向", None), ("南向50北向60", None), ("", None)):
      assert build.camera_heading(text) == heading, text

  def test_limits_by_heading(self):
    for text, limits in (("南向60北向70", [(180, 60), (0, 70)]), ("東向50西向40", [(90, 50), (270, 40)]), ("北向70", [(0, 70)]),
                         # not all of it is that, a limit no road has, or two for one way
                         ("南向60北向70(區間測速)", []), ("南向60北向", []), ("南向60北向71", []), ("南向60南向70", []), ("南北雙向", []), ("", [])):
      assert build.limits_by_heading(text) == limits, text

  def test_address_heading(self):
    for address, heading in (("金門大橋5K至0.5K(西向)", 270), ("金門大橋0.4K至5.1K(東向)", 90), ("中正路(往北)", 0), ("向上路(東向)(近中興路)", 90),
                             # two ways, no way, or not in brackets
                             ("台21線53.8K至51.1K(北向)/台21線51.1K至53.9K(南向)", None), ("自強路(往南崁方向)", None), ("西向路100號", None),
                             ("中正路(近東山路)", None), ("中正路", None),
                             # both, at one place
                             ("中正路口(往北)(往南)", BOTH_WAYS), ("中正路口(北向)、(南向)", BOTH_WAYS), ("中正路口(北向)及(南向)", BOTH_WAYS),
                             ("中正路口(往北)(往東)", BOTH_WAYS_UNKNOWN), ("中正路口(雙向)(往北)", None)):
      assert build.address_heading(address) == heading, address

  def test_from_dms(self):
    # 24°55'04.3", 121°10'03.1"; 60 minutes or seconds there are none
    for value, degrees in ((24.55043, 24 + 55 / 60 + 4.3 / 3600), (121.10031, 121 + 10 / 60 + 3.1 / 3600), (23., 23.),
                           (24.29, 24 + 29 / 60), (21.15, 21.25)):  # not 14'100"
      assert abs((build.from_dms(value) or 0.) - degrees) < 1e-9, value
    for value in (121.6, 25.106504):
      assert build.from_dms(value) is None, value

  def test_road_by_name(self):
    for address, route in (("西屯區中彰快速道路12.7K(往烏日方向)", "台74"), ("快速道路86線西向3.9K處", "台86"), ("台61線快速道路157.8K", "台61"),
                           ("水源快速道路同安街口", ""), ("快速路一段", ""), ("國道一號北向41公里", "國1")):
      assert build.road_in(address) == route, address

  def test_camera_place(self):
    address = "建國北路農安街口"
    (written, place) = camera_places.CROSSINGS[address]
    assert build.camera_place(address, written) == (place, True)
    # not one that has been put right in the file since, nor another's
    assert build.camera_place(address, (written[0] + 0.001, written[1])) == ((written[0] + 0.001, written[1]), True)
    assert build.camera_place("建國北路", written) == (written, True)
    address = "深澳坑路118號前"
    assert build.camera_place(address, camera_places.STREETS[address][0]) == (camera_places.STREETS[address][1], False)
    address = "新北環河快速道路7公里處(往三重)"
    assert build.camera_place(address, camera_places.CITY_LISTS[address][0]) == (camera_places.CITY_LISTS[address][1], True)
    # all are in the shipped data, at their places; the ones that aren't exact only warn
    cameras = (read_data(SHIPPED_PATH) or {})["cameras"]
    where = {group: {(row[-1], row[0], row[1]) for row in cameras[group]} for group in ("list", "more")}
    for places, group in ((camera_places.CROSSINGS, "list"), (camera_places.KILOMETRES, "list"), (camera_places.CITY_LISTS, "list"),
                          (camera_places.STREETS, "more")):
      for address, (written, place) in places.items():
        assert build.metres(written, place) > 100., address
        assert any((name, *(round(v * 1e6) for v in place)) in where[group] for name in (address, address + build.SECTION_MARK)), address

  def test_written_elsewhere(self):
    # put at their addresses' places; those that aren't exact only warn
    lines = ["Address,Longitude,Latitude,direct,limit"]
    exact, rough, on_a_road = "建國北路農安街口", "深澳坑路118號前", "台3線111.8公里處"
    all_places = camera_places.CROSSINGS | camera_places.STREETS | camera_places.KILOMETRES
    for address, direct in ((exact, "北向南"), (rough, "西向東"), (on_a_road, "北向南")):
      (lat, lon), _ = all_places[address]
      lines.append(f"{address},{lon},{lat},{direct},50")
    lat, lon = camera_places.STREETS["大山一路37號前"][0]
    lines.append(f"大山一路37號前,{lon},{lat},往大溪方向,50")
    with mock.patch.dict(build.MIN_COUNTS, {"cameras": 1, "freeway_cameras": 0}):
      found = build.cameras("\n".join(lines).encode())
    for group, addresses in (("list", {exact, on_a_road}), ("more", {rough, "大山一路37號前"})):
      assert {row[-1] for row in found[group]} == addresses
      for lat, lon, *_, address in found[group]:
        assert (lat, lon) == tuple(round(v * 1e6) for v in all_places[address][1]), address

  def test_by_place(self):
    row = [24900000, 121200000, 50, 0, "", 0, 0]
    found = {"list": [[*row, "甲路"], [*row, "乙路"]], "more": [[*row, "丙路"], [*row, "丁路"]]}
    checked = {"list": [[*row, "甲路"], [*row, "丙路"], [24900001, *row[1:], "丁路"]], "more": [[*row, "乙路"]], "by_place": ["乙路", "戊路"]}
    # those of the shipped data, and the ones it hasn't: new, or at another place
    assert build.by_place(found, checked) == ["丁路", "乙路"]
    assert build.by_place(found, {}) == ["丁路", "丙路", "乙路", "甲路"]
    cameras = (read_data(SHIPPED_PATH) or {})["cameras"]
    addresses = {row[-1] for group in ("list", "more") for row in cameras[group]}
    assert 50 < len(cameras["by_place"]) < 200 and set(cameras["by_place"]) <= addresses
    assert build.by_place(cameras, cameras) == cameras["by_place"]

  def test_freeway_place(self):
    def m_from(place, road, up, m):
      return build.metres(place, network().sides[road, up].place(m))

    for address, route, heading, pos, road, up, m, most in (
      # degrees, minutes and seconds
      ("國道一號南向68公里", "國1", 180, (24.55043, 121.10031), "1", True, 68000, 250),
      ("國道一號北向172.8公里", "國1", 0, (24.124218, 120.401024), "1", False, 172800, 150),
      ("國道三號南向218.9公里", "國3", 180, (23.59276, 120.39066), "3", True, 218900, 250),
      # another place's altogether; one that's more than FREEWAY_CAMERA_ALONG from its kilometre as degrees, minutes and seconds
      ("國道一號南向279公里", "國1", 180, (25.042383, 121.53301), "1", True, 279000, 1),
      ("國道一號北向66.6公里", "國1", 0, (24.55137, 121.10067), "1", False, 66600, 1),
      ("國道一號五楊高架北向50公里", "國1", 0, (25.5, 121.5), "1H", False, 50000, 1),
      ("國道三號高架橋南向30公里", "國3", 180, (25.5, 121.5), "3", True, 30000, 1),  # no elevated one of its own
      ("國道三甲西向2.3公里", "國3甲", 270, (25.5, 121.5), "3A", False, 2300, 1),
      ("國道10號東西向10公里", "國10", BOTH_WAYS + 90, (25.5, 121.5), "10", True, 10000, 1)):
      place = build.freeway_place(address, route, heading, pos)
      assert m_from(place, road, up, m) <= most, (address, place, m_from(place, road, up, m))
    # what it means, not the kilometre's place: that's only its address'. Unless it's off the road there
    assert build.freeway_place("國道一號南向68公里", "國1", 180, (24.55043, 121.10031)) == (build.from_dms(24.55043), build.from_dms(121.10031))
    lat, lon = there = network().sides["3", True].place(218900)
    beside = [int(v) + int(v % 1 * 60) / 100 + v * 60 % 1 * 60 / 10000 for v in (lat, lon + 0.004)]
    assert build.metres((build.from_dms(beside[0]) or 0., build.from_dms(beside[1]) or 0.), there) > 300.
    assert build.freeway_place("國道三號南向218.9公里", "國3", 180, (beside[0], beside[1])) == there
    # on its road: as it's written, whatever its kilometre says (two of 國道8號's say others)
    here = network().sides["8", True].place(6587.)
    assert build.freeway_place("國道八號東向4.2公里", "國8", 90, here) == here
    # nothing to go by: no kilometre, one past the road's end, a freeway there's no line of
    for address, route in (("國道一號南向", "國1"), ("國道一號南向400公里", "國1"), ("國道七號南向3公里", "國7")):
      assert build.freeway_place(address, route, 180, (25.5, 121.5)) == (25.5, 121.5), address

  def test_rows(self):
    columns = ("CityName", "RegionName", "Address", "DeptNm", "BranchNm", "Longitude", "Latitude", "direct", "limit")

    def row(address, direct, limit=50, lon=121.2, lat=24.9):
      return "桃園市", "大溪區", address, "", "", lon, lat, direct, limit

    rows = [("設置縣市", "設置市區鄉鎮", "設置地址", "管轄警局", "管轄分局", "經度", "緯度", "拍攝方向", "速限"), row("介壽路941號前", "往大溪方向"),
            row("臺７乙線5.3K至8.1K", "南北雙向(區間測速)", 40), row("台9線68k+600m至56k+600m", "北向南", 60), row("台61線8.6公里處", "往新店方向", 80),
            row("國道1號南向2公里", "北往南", 100),
            row("中環路2段台65線高架下", "南向北"), row("台62甲線孝東匝道口", "南向北", 40),
            row("中山路", "南向北", 0), row("中山路", "南向北", 50, 0, 0), row("中山路", "南向50北向60"),
            row("蘆興南路408號旁", "往南崁方向"), row("金門大橋5K至0.5K(西向)", "大金往烈嶼(區間測速)", 60)]
    with ANY_COUNT:
      found = build.cameras(csv_file(columns, rows, "utf-8-sig"))["list"]
    assert found == sorted([[24900000, 121200000, 50, BOTH_WAYS_UNKNOWN, "", 0, 0, "介壽路941號前"],
                            [24900000, 121200000, 40, BOTH_WAYS, "台7乙", 5300, 8100, "台7乙線5.3K至8.1K(區間測速)"],
                            [24900000, 121200000, 60, 180, "台9", 56600, 68600, "台9線68k+600m至56k+600m(區間測速)"],
                            # under the expressway, or on its ramp: a street's, not the expressway's
                            [24900000, 121200000, 50, 0, "", 0, 0, "中環路2段台65線高架下"],
                            [24900000, 121200000, 40, 0, "", 0, 0, "台62甲線孝東匝道口"],
                            # a limit for each way; a place's name for a way; the way only in the address
                            [24900000, 121200000, 50, 180, "", 0, 0, "中山路"], [24900000, 121200000, 60, 0, "", 0, 0, "中山路"],
                            [24900000, 121200000, 50, BOTH_WAYS_UNKNOWN, "", 0, 0, "蘆興南路408號旁"],
                            [24900000, 121200000, 60, 270, "", 0, 0, "金門大橋5K至0.5K(西向)(區間測速)"]])
    with self.assertRaises(BuildError):
      build.cameras(csv_file(columns, rows, "utf-8-sig"))

  def test_to_warn_of(self):
    # those whose limit isn't put on a road: 國道's, one that doesn't say which way it looks, an address' other stretches
    columns = ("Address", "Longitude", "Latitude", "direct", "limit")
    rows = [(address, 121.2, 24.9, direct, limit) for address, direct, limit in (
      ("國道一號北向41.6公里", "往北", 100), ("國道一號五楊高架南向50公里", "往南", 100), ("國道三甲西向2.3公里", "往西", 80),
      ("國道十號東向13公里", "往東", 100), ("國道三號北向122.5公里匝道", "往北", 40), ("國道8號東西向3公里", "往東西向", 90),
      ("台27線74.3K興安段", "往高雄", 70), ("台27線62.1K", "南向60北向70", 60), ("中正路1號", "往大溪(1090801啟用)", 50), ("中正路2號", "南北雙向兼闖紅燈", 50),
      ("台64線快速公路東向21.4K主線至23.2K", "東向(區間測速)", 70),
      ("台61線北向122.6公里至115.6公里及台61線122.2公里至130.2公里", "南向北(區間測速) 北向南(區間測速)", 90),
      ("台3線103.2公里至108公里及台3線114.3公里至123.6公里", "南北雙向(區間測速)", 60), ("自強隧道區間測速", "南北雙向", 50),
      ("濱海路廣興段845號前", "台15線南北雙向", 70), ("快速路一段與986巷口(台66線快速道路24k+160下方)", "往大溪方向", 50))]
    with ANY_COUNT:
      found = build.cameras(csv_file(columns, rows, "utf-8-sig"))
    assert found["form"] == build.CAMERAS_FORM and found["count"] == len(found["list"])
    assert found["red_light"] == ["中正路2號"]
    here = [24900000, 121200000]
    two = "台61線北向122.6公里至115.6公里及台61線122.2公里至130.2公里(區間測速)"
    both = "台3線103.2公里至108公里及台3線114.3公里至123.6公里(區間測速)"
    assert found["list"] == sorted([
      [*here, 70, 90, "台64", 21400, 23200, "台64線快速公路東向21.4K主線至23.2K(區間測速)"], [*here, 90, 0, "台61", 115600, 122600, two],
      [*here, 60, BOTH_WAYS, "台3", 103200, 108000, both], [*here, 50, BOTH_WAYS, "", 0, 0, "自強隧道區間測速"],
      [*here, 60, 180, "台27", 0, 0, "台27線62.1K"], [*here, 70, 0, "台27", 0, 0, "台27線62.1K"],
      [*here, 70, BOTH_WAYS, "", 0, 0, "濱海路廣興段845號前"], [*here, 50, BOTH_WAYS, "", 0, 0, "中正路2號"],
      [*here, 50, BOTH_WAYS_UNKNOWN, "", 0, 0, "快速路一段與986巷口(台66線快速道路24k+160下方)"]])

    def at(road, up, m):  # none of 國道's is at 24.9, 121.2: at their kilometres
      return [round(degrees * 1e6) for degrees in network().sides[road, up].place(m)]

    # which way the cars really go there: 北向 is to the east at 林口
    assert found["more"] == sorted([
      [*at("1", False, 41600), 100, 88, "國1", 0, 0, "國道一號北向41.6公里"],
      [*at("1H", True, 50000), 100, 231, "國1", 0, 0, "國道一號五楊高架南向50公里"],
      [*at("3A", False, 2300), 80, 285, "國3甲", 0, 0, "國道三甲西向2.3公里"], [*at("10", True, 13000), 100, 65, "國10", 0, 0, "國道十號東向13公里"],
      [*at("8", True, 3000), 90, BOTH_WAYS + 42, "國8", 0, 0, "國道8號東西向3公里"],
      [*here, 70, BOTH_WAYS_UNKNOWN, "台27", 0, 0, "台27線74.3K興安段"], [*here, 50, BOTH_WAYS_UNKNOWN, "", 0, 0, "中正路1號"],
      [*here, 90, 180, "台61", 122200, 130200, two], [*here, 60, BOTH_WAYS, "台3", 114300, 123600, both]])

  def test_not_whole(self):
    # all the others, and none of 國道's: the count was the others'
    columns = ("Address", "Longitude", "Latitude", "direct", "limit")
    rows = [("中正路1號", 121.2, 24.9, "南北雙向", 50)] * build.MIN_COUNTS["cameras"]
    freeway = [("國道一號北向41.6公里", 121.2, 24.9, "往北", 100)] * build.MIN_COUNTS["freeway_cameras"]
    found = build.cameras(csv_file(columns, rows + freeway, "utf-8-sig"))
    assert (found["count"], build.freeway_cameras(found)) == (len(rows), len(freeway))
    for some in (rows, rows + freeway[1:], rows[1:] + freeway):
      with self.assertRaisesRegex(BuildError, "not whole"):
        build.cameras(csv_file(columns, some, "utf-8-sig"))

  def test_shipped(self):
    # made anew when what cameras() makes of its file changes, with none of 國道's away from its road
    data = read_data(SHIPPED_PATH)
    assert data is not None and data["cameras"]["form"] == build.CAMERAS_FORM
    freeway = [c for c in data["cameras"]["more"] if c[4].startswith("國")]
    assert len(freeway) == build.freeway_cameras(data["cameras"]) > 150
    for lat, lon, _, _, route, _, _, address in freeway:
      name = route[1:].replace("甲", "A")
      off = min(side.locate(lat * 1e-6, lon * 1e-6)[1] for (road, _), side in network().sides.items() if road in (name, name + "H"))
      assert off <= build.FREEWAY_CAMERA_OFFSET, (address, off)

  def test_stretches(self):
    for address, found in (("台64線快速公路25.2k至28.2k(雙向)", [(25200, 28200)]), ("台9線129k+404m至136k+883m(觀音隧道)", [(129404, 136883)]),
                           ("南澳鄉台9線110k+960m至蘇澳鎮台9線108k+224m(東澳隧道)", [(110960, 108224)]), ("台1線戰備道429.5-433K", [(429500, 433000)]),
                           ("台61線177至168.1公里(快速道路)", [(177000, 168100)]), ("台11線126.13K至129.61(小馬)", [(126130, 129610)]),
                           ("台13甲線8.3公里至9.5公里及9.8公里至11公里", [(8300, 9500), (9800, 11000)]),
                           ("台61線快速道路157.8K至151.6K(南向北)/148.1K至156.4K(北向南)", [(157800, 151600), (148100, 156400)]),
                           # one place, or other numbers
                           ("台9線79k+550m環市東路與192甲線路口", []), ("台1線297.3公里與174線路口", []), ("中正路1-3號", []), ("台3線5K+100", []),
                           ("萬壽路一段(東萬壽路309巷-萬壽路一段1275巷)", []), ("台2線8.1公里與埤島里(往台北)", [])):
      assert build.stretches(address) == found, address

  def test_road_in(self):
    for address, road in (("台64線快速公路10.4公里", "台64"), ("台三線50.8K處", "台3"), ("台七乙線8.3K", "台7乙"), ("台二十一線", "台21"), ("台9丁線", "台9丁"),
                          ("國道一號汐五高架南向", "國1"), ("國道三甲西向", "國3甲"), ("國道10號", "國10"), ("中正路", ""), ("長榮路與台一線路口", "台1")):
      assert build.road_in(address) == road, address


class TestTaipei(OpenpilotTestCase):
  def test_streets(self):
    for text, streets in (("含仰德大道、格致路、陽明路一段、竹子湖路(以上路名統稱陽金公路)", ["仰德大道", "格致路", "陽明路一段", "竹子湖路"]),
                          ("承德路五、六、七段", ["承德路五段", "承德路六段", "承德路七段"]),
                          ("市民大道平面道路一段至三段", ["市民大道一段", "市民大道二段", "市民大道三段"]), ("建國高架道路", ["建國高架道路"]),
                          # part of a street: not the whole one's limit
                          ("大業路（大度路至中央北路）", []), ("堤頂大道（快速道路段）", []), ("信義快速道路（匝道）", []), ("淡水河右岸", []),
                          ("象山隧道", []), ("仰德大道、大業路（大度路至中央北路）", [])):
      assert build.taipei_streets(text) == streets, text

  def test_limits(self):
    columns = ("縣市別代碼", "類別", "路段", "速限", "備註")
    rows = [("63", "山區道路", "仰德大道、格致路", "40(公里/小時)", ""), ("63", "", "建國高架道路", "70(公里/小時)", ""),
            ("63", "", "環東大道(高架段)", "直線段80、曲線段60", "")]
    with ANY_COUNT:
      assert build.taipei(csv_file(columns, rows))["streets"] == {"仰德大道": 40, "格致路": 40, "建國高架道路": 70}
