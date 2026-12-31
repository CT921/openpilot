"""Whether the police' lists are read as before: the public copies of their files (sources.LISTS_COPY), read by the version it's run in,
row by row into a JSON file, to be compared with another version's. Run after enforcement.py or build.py changes: ENFORCEMENT_FORM is to
be raised, and the lists shipped are to be made anew, if a row is another one. In each version's root, with the same folder:

  python top/mapd/tw_limits/compare_lists.py <folder of the files, those not in it are downloaded> <output.json>

For a version before this file: run this file by its path, in that version's root."""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.getcwd())
from openpilot.top.mapd.tw_limits import SHIPPED_PATH, enforcement, read_data, sources


def main(folder: str, output: str) -> None:
  os.makedirs(folder, exist_ok=True)
  found = {}
  for key, source in sources.SOURCES.items():
    if not key.startswith("enforcement.") or not source.copy:
      continue
    path = os.path.join(folder, os.path.basename(source.copy))
    if not os.path.isfile(path):
      with urllib.request.urlopen(sources.LISTS_COPY + source.copy, timeout=60) as answer, open(path, "wb") as f:
        f.write(answer.read())
    name = key.removeprefix("enforcement.")
    with open(path, "rb") as f:
      found[name] = enforcement.read(f.read(), name)
  with open(output, "w", encoding="utf-8") as f:
    json.dump(found, f, ensure_ascii=False, sort_keys=True, indent=0)
  print(f"ENFORCEMENT_FORM {enforcement.ENFORCEMENT_FORM}: {len(found)} lists, {sum(map(len, found.values()))} rows in {output}")
  shipped = (read_data(SHIPPED_PATH) or {}).get("enforcement", {}).get("lists", {})
  for name, rows in found.items():
    new, had = {tuple(row) for row in rows}, {tuple(row) for row in shipped.get(name, {}).get("list", ())}
    if new != had:
      print(f"  {name}: {len(new - had)} rows aren't in the shipped list, {len(had - new)} of its aren't here (the files may be of other days)")


if __name__ == "__main__":
  main(*sys.argv[1:3])
