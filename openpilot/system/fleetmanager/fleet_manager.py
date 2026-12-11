#!/usr/bin/env python3
# otisserv - Copyright (c) 2019-, Rick Lan, dragonpilot community, and a number of other of contributors.
# Fleet Manager - [actuallylemoncurd](https://github.com/actuallylemoncurd), [AlexandreSato](https://github.com/alexandreSato), [ntegan1](https://github.com/ntegan1), [royjr](https://github.com/royjr), and [sunnyhaibin] (https://github.com/sunnypilot)
# Almost everything else - ChatGPT
# dirty PR pusher - mike8643
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN
# THE SOFTWARE.
import os
import secrets
from flask import Flask, render_template, Response, request
from openpilot.common.realtime import set_core_affinity
import openpilot.system.fleetmanager.helpers as fleet
from openpilot.common.hardware.hw import Paths
from openpilot.common.swaglog import cloudlog
import traceback

app = Flask(__name__)

@app.route("/")
def home_page():
  return render_template("index.html")

@app.errorhandler(500)
def internal_error(exception):
  print('500 error caught')
  tberror = traceback.format_exc()
  return render_template("error.html", error=tberror)

@app.route("/footage/full/<cameratype>/<route>")
def full(cameratype, route):
  chunk_size = 1024 * 512  # 512KiB
  file_name = cameratype + (".ts" if cameratype == "qcamera" else ".hevc")
  vidlist = [os.path.join(Paths.log_root(), segment, file_name) for segment in fleet.segments_in_route(route)]
  vidlist = [fn for fn in vidlist if os.path.isfile(fn)]
  if not vidlist:
    return render_template("error.html", error="no " + cameratype + " footage in route: " + route)

  def generate_buffered_stream():
    process = fleet.ffmpeg_mp4_concat_wrap_process_builder(vidlist, cameratype, chunk_size)
    try:
      for chunk in iter(lambda: process.stdout.read(chunk_size), b""):
        yield bytes(chunk)
    finally:  # also runs when the client disconnects mid-download
      process.kill()
      process.wait()
  return Response(generate_buffered_stream(), status=200, mimetype='video/mp4')


@app.route("/footage/<cameratype>/<segment>")
def fcamera(cameratype, segment):
  if not fleet.is_valid_segment(segment):
    return render_template("error.html", error="invalid segment")
  file_name = Paths.log_root() + "/" + segment + "/" + cameratype + (".ts" if cameratype == "qcamera" else ".hevc")
  return Response(fleet.ffmpeg_mp4_wrap_process_builder(file_name).stdout.read(), status=200, mimetype='video/mp4')


@app.route("/footage/<route>")
def route(route):
  if len(route) != 20:
    return render_template("error.html", error="route not found")

  if str(request.query_string) == "b''":
    query_segment = "0"
    query_type = "qcamera"
  else:
    query_segment = (str(request.query_string).split(","))[0][2:]
    query_type = (str(request.query_string).split(","))[1][:-1]

  links = ""
  segments = ""
  route_segments = fleet.segments_in_route(route)
  for segment in route_segments:
    links += "<a href='"+route+"?"+segment.split("--")[2]+","+query_type+"'>"+segment+"</a>"
    if fleet.rlog_path(segment) is not None:
      links += " - <a href='/rlog/"+segment+"'>rlog</a>"
    links += "<br>"
    segments += "'"+segment+"',"
  start = fleet.route_start_time(route_segments)
  return render_template("route.html", route=route, query_type=query_type, links=links, segments=segments, query_segment=query_segment,
                         start=start, start_text=fleet.route_time_utc(start))


def attachment(body, filename, mimetype, length=None):
  # set headers by hand: works on any Flask version (no send_file download_name needed)
  headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
  if length is not None:
    headers["Content-Length"] = str(length)
  return Response(body, status=200, mimetype=mimetype, headers=headers)


@app.route("/rlog/<segment>")
def rlog_segment(segment):
  fn = fleet.rlog_path(segment)
  if fn is None:
    return render_template("error.html", error="rlog not found (or still recording): " + segment)
  # flat name the nnlc tools recognize: <dongle>_<route>--<seg>--rlog.zst
  filename = fleet.dongle_prefix() + segment + "--" + os.path.basename(fn)
  return attachment(fleet.file_stream(fn), filename, "application/octet-stream", os.path.getsize(fn))


@app.route("/rlog/full/<route>")
def rlog_route(route):
  if len(route) != 20:
    return render_template("error.html", error="route not found")
  files = fleet.rlogs_in_route(route)
  if not files:
    return render_template("error.html", error="no finished rlogs in route: " + route)
  return attachment(fleet.zip_stream(files), fleet.dongle_prefix() + route + "--rlog.zip", "application/zip")


@app.route("/footage/")
@app.route("/footage")
def footage():
  # thumbnails are made lazily by /thumbnail/<route>, so the list renders right away
  routes = [{"route": route, "start": start, "start_text": fleet.route_time_utc(start)} for route, start in fleet.routes_by_time()]
  return render_template("footage.html", routes=routes)


@app.route("/thumbnail/<route>")
def thumbnail(route):
  fn = fleet.route_thumbnail(route)
  if fn is None:
    return Response(status=404)
  with open(fn, "rb") as f:
    data = f.read()
  mimetype = "image/gif" if fn.endswith(".gif") else "image/jpeg"
  return Response(data, status=200, mimetype=mimetype, headers={"Cache-Control": "max-age=86400"})

@app.route("/about")
def about():
  return render_template("about.html")


@app.route("/error_logs")
def error_logs():
  rows = fleet.list_file(fleet.ERROR_LOGS_PATH)
  if not rows:
    return render_template("error.html", error="no error logs found at:<br><br>" + fleet.ERROR_LOGS_PATH)
  return render_template("error_logs.html", rows=rows)


@app.route("/error_logs/<file_name>")
def open_error_log(file_name):
  f = open(fleet.ERROR_LOGS_PATH + file_name)
  error = f.read()
  return render_template("error_log.html", file_name=file_name, file_content=error)

def main():
  try:
    set_core_affinity([0, 1, 2, 3])
  except Exception:
    cloudlog.exception("fleet_manager: failed to set core affinity")
  app.secret_key = secrets.token_hex(32)
  app.run(host="0.0.0.0", port=8082)


if __name__ == '__main__':
  main()
