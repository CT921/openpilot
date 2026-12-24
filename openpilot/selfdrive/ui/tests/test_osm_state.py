"""TOP: map download state as mapd writes it: anything malformed shows as nothing, it doesn't crash the panel or opview"""
import json
from unittest import mock

from openpilot.common.test import OpenpilotTestCase
from openpilot.selfdrive.ui.layouts.settings import osm_common
from openpilot.selfdrive.ui.layouts.settings.osm_common import OsmState


class FakeParams:
  def __init__(self, **values):
    self.values = values

  def get(self, key, block=False, return_default=False):
    return self.values.get(key)

  def get_bool(self, key, block=False):
    return bool(self.values.get(key))

  def put(self, key, value, block=False):
    self.values[key] = value

  def put_bool(self, key, value, block=False):
    self.values[key] = value

  def remove(self, key):
    self.values.pop(key, None)


def osm(**values) -> OsmState:
  state = object.__new__(OsmState)  # no Params, no threads
  vars(state).update(params=FakeParams(**values), mem_params=FakeParams(), download_start=None)
  return state


class TestOsmState(OpenpilotTestCase):
  def test_locations_from_mapds_menu(self):
    # TOP: the lists are mapd (v2)'s own download menu, shipped with it (they were fetched from mapd v1's repo: none
    # without the internet), every code in it, as mapd_manager sends them ("<menu>.<code>")
    with open(osm_common.DOWNLOAD_MENU, encoding="utf-8") as f:
      menu = json.load(f)
    with mock.patch("requests.get", side_effect=AssertionError("no network")):
      nations = osm_common.fetch_locations(osm_common.NATIONS_MENU, osm_common.NONE_LOCATION)
      states = osm_common.fetch_locations(osm_common.US_STATES_MENU, osm_common.ALL_STATES)
    for got, first, key in ((nations, osm_common.NONE_LOCATION, "nation"), (states, osm_common.ALL_STATES, "us_state")):
      assert got[0] == first and sorted(code for _, code in got[1:]) == sorted(menu[key]), key
      assert [name for name, _ in got[1:]] == sorted(name for name, _ in got[1:]), key
    assert ("Taiwan", "TW") in nations and ("California", "CA") in states

  def test_progress(self):
    assert osm(OSMDownloadProgress={"total_files": 4, "downloaded_files": 1}).progress() == (4, 1)
    assert osm(OSMDownloadProgress=json.dumps({"total_files": 4, "downloaded_files": 4})).progress() == (4, 4)
    for bad in ("[1, 2]", "7", "null", "{", [1], {"total_files": "x"}, {"total_files": float("inf")}, {"total_files": [1]}):
      assert osm(OSMDownloadProgress=bad).progress() == (0, 0), bad

  def test_state_cleared_with_another_country(self):
    # TOP (B-35): left until the panel's next refresh, a US state was downloaded with the new country if the download
    # was asked for first
    params = FakeParams(OsmLocationName="US", OsmStateName="CA", OsmStateTitle="California")
    state = osm()
    vars(state).update(params=params)
    state.set_country("United States", "US")
    assert params.values["OsmStateName"] == "CA"
    state.set_country("Taiwan", "TW")
    values = params.values
    assert values["OsmLocationName"] == "TW" and "OsmStateName" not in values and "OsmStateTitle" not in values

  def test_last_downloaded(self):
    assert osm(OsmDownloadedDate="1765500000.5").last_downloaded() == 1765500000.5
    for bad in ("inf", "nan", "1e20", "-5", "0", "x", None):
      assert osm(OsmDownloadedDate=bad).last_downloaded() is None, bad
      assert osm(OsmDownloadedDate=bad).status_text() == "", bad

  def test_delete_maps_forgets_the_date(self):
    # TOP (B-29): the date of the maps stayed after they were deleted, shown as downloaded
    state = osm(OsmDownloadedDate="1700000000.0", OsmLocationName="TW")
    with mock.patch.object(osm_common.shutil, "rmtree") as rmtree:
      state.delete_maps()
    rmtree.assert_called_once_with(osm_common.MAP_PATH, ignore_errors=True)
    values = vars(state)["params"].values
    assert "OsmDownloadedDate" not in values and values["OsmLocationName"] == "TW"

  def test_no_delete_while_downloading(self):
    # TOP (B-70): asked for before a download started (the confirmation open meanwhile), it removed what mapd was writing
    state = osm(OsmDownloadedDate="1700000000.0")
    vars(state)["mem_params"].values["OSMDownloadLocations"] = "TW"
    with mock.patch.object(osm_common.shutil, "rmtree") as rmtree:
      assert state.delete_maps() is False
    rmtree.assert_not_called()
    assert vars(state)["params"].values["OsmDownloadedDate"] == "1700000000.0"
    vars(state)["mem_params"].values.clear()
    with mock.patch.object(osm_common.shutil, "rmtree") as rmtree:
      assert state.delete_maps() is True
    rmtree.assert_called_once()

  def test_no_delete_with_the_car_on(self):
    # TOP: maps deleted while driving took the speed limits and curves from them for the rest of the drive
    state = osm(OsmDownloadedDate="1700000000.0", IsOffroad=False)
    with mock.patch.object(osm_common.shutil, "rmtree") as rmtree:
      assert state.delete_maps() is False
    rmtree.assert_not_called()
    assert vars(state)["params"].values["OsmDownloadedDate"] == "1700000000.0"
    for offroad in (True, None):  # off, or no manager (a PC)
      state = osm(IsOffroad=offroad)
      with mock.patch.object(osm_common.shutil, "rmtree") as rmtree:
        assert state.delete_maps() is True, offroad
      rmtree.assert_called_once()

  def test_status_until_the_first_file(self):
    # TOP (B-29): asked, then with mapd before its first file: starting, not the last download's date
    state = osm(OsmDbUpdatesCheck=True, OsmDownloadedDate="1700000000.0")
    assert state.status_text() == "Download starting..."
    state.params.put_bool("OsmDbUpdatesCheck", False)
    state.mem_params.put("OSMDownloadLocations", {"nations": ["TW"], "states": []})
    assert state.status_text() == "Download starting..."
    state.params.put("OSMDownloadProgress", {"total_files": 4, "downloaded_files": 1})
    assert state.status_text() == "1/4 (25%)"
    state.params.put("OSMDownloadProgress", {"total_files": 4, "downloaded_files": 4})
    assert state.status_text() == "Download complete!"
    state.mem_params.remove("OSMDownloadLocations")
    assert state.status_text().startswith("2023-")
