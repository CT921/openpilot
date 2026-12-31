# Fleet Manager

Fleet Manger on openpilot allows viewing dashcam footage, screen recordings, and error logs by connecting to the comma device via the same network, with your mobile device or PC. Big thanks to [actuallylemoncurd](https://github.com/actuallylemoncurd), [AlexandreSato](https://github.com/alexandreSato), [ntegan1](https://github.com/ntegan1), and [royjr](https://github.com/royjr).

The network can be set up by Wi-Fi, mobile hotspot, or tethering on the comma device. Navigate to http://tici:8082/ OR http://ipAddress:8082 to access.

## TOP: pairing code

The pages need opview's 6-digit pairing code (`FleetManagerPairing`, "Pairing Code for the Local File Server" in TOP settings, on
by default): without it, anyone on the same network could watch and download every drive, and its rlogs with where the car was.

- Once for each browser, for all the pages, navigation included: it's kept in a cookie (`top_pairing`, a year). The QR code on
  the device (Device > Navigation & DashCam) brings it along, nothing to type. A new code (TOP settings) asks everyone again
- A program sends it as `X-Opview-Token` or `?token=`: `curl -OJ "http://<device IP>:8082/rlog/<segment>?token=<code>"`
- Too many wrong ones: 429, as on the opview server (`top/system/opview_api/pairing.py`), counted on its own
- A new page needs nothing more: `paired()` asks for every route but `PAIRING_OWN`'s

## TOP: while driving

Whole drives (`/footage/full/...`), the full resolution videos and rlogs answer 409 while driving, and no new thumbnail is made:
ffmpeg and big reads next to loggerd and the models, as the opview server doesn't either. The pages, the low resolution video
(qcamera) and the thumbnails that are there stay (`parked()`, `ONROAD_BLOCKED`).

## TOP: navigation

`/nav` is TOP's navigation page (`top/system/opview_api/nav.html`: the destination from a Google / Apple Maps link,
coordinates or a name, favorites and recent places, the Mapbox token, navigation on or off), with its API at `/api/nav`
and `/api/nav/<action>` (`NavAPI.actions()` in `top/system/opview_api/nav.py`, the same as on the opview server). Linked
from every page's menu and from the home page the device's QR code opens (Device > Navigation & DashCam; navigation & dashcam on the
comma four). It needs the pairing code with `FleetManagerPairing` off too, to read it (where the car goes: the destination,
recent and favorite places) and to change it (the destination, favorites, the token, navigation on or off), as opview's
`/nav` on port 5001: the page asks for it if the browser isn't paired yet. The code is under Navigation on the comma 3/3X
(Settings > OSM) and on the comma four's maps page (pairing code). Requests from other sites' pages are refused (F-27).

## TOP: device settings

`/settings` has the device's settings (its language, TOP, toggles, speed limit, maps), for a phone without topview (iPhone): the
page is `templates/settings.html`, with nothing from the internet, its API `/api/settings` and `/api/settings/params/<key>`, opview's
`SettingsAPI` (`top/system/opview_api/settings.py`, the format is in its README). A setting added there is on the page too.

- Needs the pairing code with `FleetManagerPairing` off too
- The pairing codes' toggles (`FleetManagerPairing`, `OpviewStreamPairing`) can be turned on here and in topview, and off on the
  device only
- The fleet manager's own toggle can't be changed here (it would close the page): change it on the device or in topview
- On an iPhone: Safari, Share, Add to Home Screen. It opens full screen from there, and asks for the pairing code once more
