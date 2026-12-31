# mapd by pfeiferj

https://github.com/pfeiferj/mapd (MIT, `LICENSE`)

## TOP: which mapd this is

- `mapd` here is pfeiferj's v2.5.0 with TOP's three patches (below), `v2.5.0-top3` on the settings page (tag `v2.5.0`, commit `427675e50cf69574bd6ed5697a2cc1d03c1496a9`), built from that
  source for linux-arm64 (static, its Makefile's `build`) by TOP's `mapd build` workflow, on the `mapd-build` branch of
  tto1979/openpilot (`.github/workflows/mapd_build.yml` there): pfeiferj publishes no v2 binaries. Before the binary
  is committed there, its `smoke_test.py` runs it on the arm64 runner as TOP does: over msgq at TOP's commit, a map
  download (`nation.TW`), and a road's limit and name from `mapdOut`. That branch's `manifest.json` has the version,
  source commit, Go version and sha256.
- sha256 `2f3bd4ad63366be613332863bda157047a1889aeabac6d68ce9578b75ba5865d`, pinned in two places: `top/mapd/tests/mapd_hash` (checked by
  `top/mapd/tests/test_mapd_version.py`) and `MAPD_SHA256` in `top/mapd/mapd_installer.py`. The settings page shows
  the mapd version only while the binary has this hash.
- Nothing downloads mapd: it comes with the branch.

## TOP: what TOP changed in it

`patches/0001-way-selector.patch` on the `mapd-build` branch (its README): which road the car is on. mapd kept a road by
the distance to it alone and took the next by its rank (English names, US refs), so the old road's limit stayed after a
turn off a wide road, on a ramp and on a road alongside. Now a road is left by the heading, at its end, or once the car
moved over to one alongside (how far it went sideways by its heading, and where the GPS has it).

- Starting, or after 5 s without GPS, `mapdOut` has no road (`waySelectionType` fail, no limit) while roads with other
  limits fit too: next to a road alongside with a poor GPS this can take half a minute or more.
- Not told apart: a viaduct and the road under it (the driver tells, below). Roads 10 m apart with a poor GPS are taken late.
- The build compares it with mapd's own on random drives over Taiwan's maps (made-up GPS errors) and fails if it's worse.
  1093 km: a wrong limit 0.9 % of the time (mapd's 1.5 %) with a good GPS, 1.0 % (2.1 %) with a poor one.

`patches/0002-road-level.patch`: where there's a viaduct over the road, or an expressway beside its side road, mapd says so and
which of the two it took (`mapdOut.roadLevel`), and takes the driver's choice (`mapdIn` type `setRoadLevel`, `elevated` or
`surface`), kept until the car leaves that road. `custom.capnp` is mapd's with these added (`RoadLevel`, `setRoadLevel @47`,
`MapdOut`'s `@28` and `@29`): a mapd without the patch reads and sends the rest as before. In TOP: `top/mapd/road_level.py`.

- Which one is the higher: `高架` in the name, then motorways, trunks and names with 快速道路, 快速公路 or 高速公路 (and 中投公路), then the
  others. By OSM's layers that's right on 1210 km, wrong on 17, and says nothing on 470 of Taiwan's 1700 km of such roads.
- `surface` goes one level down: from a viaduct over a motorway to the motorway, chosen again to the street under it.
- On random drives over Taiwan's maps with the wrong one taken at first, and a driver who presses the button after 2 s, it
  was wrong 2 to 3 % of the time (23 to 29 % without) where there are two; 8 of 578 presses didn't last (three of them on 國1
  at 大科路 in 汐止, back to a ramp).

`patches/0003-ways-near.patch`: the same answers for less CPU. For each road within 500 m ahead mapd went over all roads of the tile
(17,000 in Taipei) to find the ones it leads to, 10 times a second: 35 to 60 % of a core of a comma 3 in the city. Now it looks them
up in an index by their end points, made when the tile is loaded, and TOP's road selector keeps the ones near the car. On the 7,849
fixes of two recorded drives what it sends is the same, to the byte, in a fortieth of the time.

## TOP: how TOP talks to it (v2)

v1 used params (`/dev/shm/params`); v2 uses msgq:

- `mapdOut` (20 Hz): speed limits, the next one and how far, road name. `top/mapd/live_map_data/osm_map_data.py`
  publishes them as `liveMapDataTOP`. And `mapCurveSpeed`, the curve speed ahead measured along the road, which M-TSC
  takes (`top/selfdrive/controls/lib/smart_cruise_control/map_controller.py`).
- `mapdExtendedOut` (1 Hz): download progress (and the path ahead with its curve speeds).
- `mapdIn`: downloads, `<menu>.<key>` of its download menu (`download_menu.json` here: `nation.TW`, `us_state.CA`),
  sent by `top/mapd/mapd_manager.py`, which mirrors the progress to the params the settings show.
- mapd reads the GPS (`gpsLocation`/`gpsLocationExternal`), `carState`, `modelV2` and `selfdriveState` itself.
- Its settings (`MapdSettings` in `/data/params/d`, JSON over its `settings/defaults.json`) are written by
  `top/mapd/mapd_manager.py` (`MAPD_SETTINGS`): the curves' lateral acceleration 2.0 m/s² for every personality, as v1.12.0
  had it (v2: 1.9/2.2/2.4). mapd's own controls (its speed limit control, curve speeds, suggested speed) stay off: TOP's
  SLA, V-TSC and M-TSC do that.

The messages are mapd's own: `openpilot/cereal/custom.capnp` has them as in `cereal/custom.capnp` here (mapd's
`cereal/custom/custom.capnp`), at `log.capnp`'s `mapdExtendedOut`/`mapdIn`/`mapdOut` (@143–145, where mapd has them).
The queues are opened at the sizes mapd uses (`openpilot/cereal/services.py`), and manager runs it with
`USE_MSGQ_PREFIX=true` and msgq's reader slots (`top/mapd/__init__.py`, `mapd_command`): two sizes or two headers for
one queue break it. `top/mapd/tests/test_mapd_cereal.py` checks all of it.

## TOP: updating it

1. Change `MAPD_VERSION` on the `mapd-build` branch (and `MSGQ_COMMIT` if TOP's msgq moved); its workflow applies TOP's
   patches (it stops if one doesn't apply: make it again on the new source), builds, tests and commits `mapd`.
2. Put that `mapd` here, then run `python top/mapd/update_version.py --new_ver vX.Y.Z-topN`: it writes the version and both
   hashes. Update the version, commit and hash above too.
3. Copy the new release's `cereal/custom/custom.capnp`, `cereal/offline/offline.capnp` and
   `settings/download_menu.json` here (`cereal/`, `download_menu.json`). If `custom.capnp` changed, change
   `openpilot/cereal/custom.capnp` the same way (`test_mapd_cereal.py` fails until then), and check mapd's
   `log.capnp` still has its messages at @143–145 and `settings/const.go`'s queue sizes.

Navigation reads mapd's offline maps itself (`top/selfdrive/navigation/mapd_offline.py`, by the field layout of
`cereal/offline.capnp`, the list's own element size): when updating, check that the fields it reads (`maxSpeed`, the
bounds, `nodes`, `lanes`, `ref`) and the file names (`GenerateBoundsFileName`) didn't move, else update
`mapd_offline.py` and its test.
