# MAPD implementation by pfeiferj
https://github.com/pfeiferj/openpilot-mapd/releases/

## TOP: which mapd this is

- `mapd` here is pfeiferj's release v1.12.0 (tag `v1.12.0`, commit `46cd71ade6f630f1564c83bf1763f9d949a9ff30`).
- sha256 `fdb3b49ee19956e6ce09fdc3373cbba557f1263b2180e9f344c1d4053852284b`, pinned in two places:
  `top/mapd/tests/mapd_hash` (checked by `top/mapd/tests/test_mapd_version.py`) and `MAPD_SHA256` in
  `top/mapd/mapd_installer.py`. The settings page shows the mapd version only while the binary has this hash.
- Nothing downloads mapd: it comes with the branch.

To update it, put the new release's binary here as `mapd`, then run
`python top/mapd/update_version.py --new_ver vX.Y.Z`: it writes the version and both hashes. Update the version and
commit above too.
