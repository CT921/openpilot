#!/usr/bin/env python3
"""
省道's speed limits (公路局) for TOP's devices, kept on this branch: 公路局's site doesn't always give programs its files.
Run by .github/workflows/tw_limits_data.yaml with TOP's map branch on PYTHONPATH (its top/mapd/tw_limits reads the files).

The two files come from manual/ (put there by hand, whatever their names; told by their columns), what isn't there from
公路局's site: asked once, never around its refusal. tw_limits.json.gz is written only if both were read and are whole.
Exit code: 1 if a file in manual/ can't be used, or if the data is older than STALE_DAYS.
"""
import csv
import datetime
import io
import os
import pathlib
import re
import sys
import zoneinfo

import requests

from openpilot.top.mapd.tw_limits import GROUPS, SHIPPED_PATH, VERSION, build, read_data, write_data
from openpilot.top.mapd.tw_limits.sources import SOURCES, DownloadError, download
from openpilot.top.mapd.tw_limits.update import MIN_SHARE

HERE = pathlib.Path(__file__).resolve().parent
DATA = HERE / "tw_limits.json.gz"
MANUAL = HERE / "manual"
README = HERE / "README.md"
KEEP = {"README.md"}  # in manual/, not data
KEYS = ("signs", "posts")
NAMES = {"signs": "省道速限圖資", "posts": "省道里程坐標"}
STALE_DAYS = 75  # 公路局's are monthly


def which(raw: bytes) -> str | None:
  """signs or posts, by the columns; None if it's neither"""
  try:
    columns = {c.strip() for c in next(csv.reader(io.StringIO(build.decode(raw))), [])}
  except (build.BuildError, csv.Error):
    return None
  if not {"公路編號", "起點樁號", "坐標-N-WGS84", "坐標-E-WGS84"} <= columns:
    return None
  return "signs" if "牌面內容" in columns else "posts"


def manual_files() -> tuple[dict[str, pathlib.Path], list[str]]:
  """({signs/posts: file}, what's wrong with the others)"""
  found: dict[str, pathlib.Path] = {}
  wrong = []
  for path in sorted(p for p in MANUAL.rglob("*") if p.is_file() and p.name not in KEEP):
    key = which(path.read_bytes())
    if key is None:
      wrong.append(f"`{path.name}`：看不出是省道速限圖資還是里程坐標（要原始的 CSV），已移除")
      path.unlink()
    elif key in found:
      wrong.append(f"`{path.name}`：{NAMES[key]}有兩份，用的是 `{found[key].name}`，這份已移除")
      path.unlink()
    else:
      found[key] = path
  return found, wrong


def table(data: dict, how: str) -> None:
  """the README's lines on the data there is"""
  group = data["provincial"]
  lines = f"| 資料日期 | 速限牌 | 路線 | 來源 |\n|---|---|---|---|\n| {group['date']} | {group['count']:,} | {len(group['routes'])} | {how} |"
  text = README.read_text(encoding="utf-8")
  README.write_text(re.sub(r"(?s)(<!-- data -->\n).*?(\n<!-- /data -->)", lambda m: m[1] + lines + m[2], text), encoding="utf-8")


def main() -> int:
  today = datetime.datetime.now(zoneinfo.ZoneInfo("Asia/Taipei")).date()
  mine, wrong = manual_files()
  current = max((d["provincial"] for d in (read_data(str(DATA)), read_data(SHIPPED_PATH)) if d is not None and d["provincial"].get("date")),
                key=lambda g: g["date"], default={"count": 0})
  says, failed = [], ""
  try:
    with requests.Session() as session:
      files = [mine[key].read_bytes() if key in mine else download(session, SOURCES[key]) for key in KEYS]
    new = build.provincial(*files)
    if new["count"] < MIN_SHARE * current["count"]:
      raise build.BuildError(f"只有 {new['count']} 面速限牌，上次有 {current['count']} 面")
    data = {g: {"count": 0} for g in GROUPS} | {"provincial": new | {"date": today.isoformat()}, "version": VERSION, "built": today.isoformat()}
    write_data(data, str(DATA))
    how = {0: "自動下載", 1: "手動和自動各一", 2: "手動上傳"}[len(mine)]
    table(data, how)
    says.append(f"省道資料更新到 {today}：{new['count']:,} 面速限牌（{how}）。")
    current = data["provincial"]
    for path in mine.values():
      path.unlink()
  except DownloadError as e:
    missing = "、".join(NAMES[key] for key in KEYS if key not in mine)
    failed = f"公路局網站這次沒有給檔案（{e}），資料不變。可以用瀏覽器下載{missing}，放進 `manual/`。"
    if mine:
      failed += f"已經有的{NAMES[next(iter(mine))]}會留著等另一個。"
  except (build.BuildError, KeyError, IndexError, TypeError, ValueError) as e:  # not whole, or cut within a row
    failed = f"檔案內容不對，資料不變：{type(e).__name__} {e}"
    for path in mine.values():
      wrong.append(f"`{path.name}`：已移除，請重新下載")
      path.unlink()
  if failed:
    says.append(failed)
  old = (today - datetime.date.fromisoformat(current["date"])).days if current.get("date") else STALE_DAYS + 1
  if old > STALE_DAYS:
    says.append(f"資料已經 {old} 天沒更新。" if current.get("date") else "還沒有資料。")
  report = "\n".join(f"- {line}" for line in (*says, *wrong))
  print(report)
  if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
    with open(summary, "a", encoding="utf-8") as f:
      f.write(report + "\n")
  return 1 if wrong or old > STALE_DAYS else 0


if __name__ == "__main__":
  sys.exit(main())
