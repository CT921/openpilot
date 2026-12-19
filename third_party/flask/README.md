# Flask for the fleet manager

TOP: AGNOS has no Flask, so `openpilot/system/fleetmanager/fleet_manager.py` puts this folder first on `sys.path` and
uses these copies. Nothing is installed on the device, at boot or later.

All of them are pure Python. MarkupSafe's optional C speedups (`_speedups.c`) are left out; it falls back to its
Python version. Werkzeug's debugger icons (`debug/shared/*.png`) are left out too: the fleet manager never runs the
debugger.

Each `<name>-<version>.dist-info/METADATA` holds just the name and version an install would record: Werkzeug's server
reads its own version from it for every response's `Server:` header (`importlib.metadata.version("werkzeug")`), and
Flask's test client does too.

| package | version | source (tag, commit) | license |
|---|---|---|---|
| flask | 3.1.3 | github.com/pallets/flask 3.1.3, 22d924701a6a | BSD-3-Clause, `LICENSES/flask.txt` |
| werkzeug | 3.1.9 | github.com/pallets/werkzeug 3.1.9, 6604c3b8784e | BSD-3-Clause, `LICENSES/werkzeug.txt` |
| jinja2 | 3.1.6 | github.com/pallets/jinja 3.1.6, 15206881c006 | BSD-3-Clause, `LICENSES/jinja2.txt` |
| markupsafe | 3.0.4 | github.com/pallets/markupsafe 3.0.4, ece26078ec16 | BSD-3-Clause, `LICENSES/markupsafe.txt` |
| itsdangerous | 2.2.0 | github.com/pallets/itsdangerous 2.2.0, 096c8d42545d | BSD-3-Clause, `LICENSES/itsdangerous.txt` |
| click | 8.5.1 | github.com/pallets/click 8.5.1, cf19179e8e2f | BSD-3-Clause, `LICENSES/click.txt` |
| blinker | 1.9.0 | github.com/pallets-eco/blinker 1.9.0, 669f3a027828 | MIT, `LICENSES/blinker.txt` |

Each folder is the package's `src/<name>` at that tag, unchanged apart from the files left out above.

To update one: copy `src/<name>` from the new tag over its folder, leave out the same files, rename its `.dist-info`
folder and set the version in its `METADATA`, update this table, and run
`openpilot/system/fleetmanager/tests/test_fleet_manager.py`.
