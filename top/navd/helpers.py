from __future__ import annotations

import json
import math

from openpilot.common.params import Params

EARTH_MEAN_RADIUS = 6371007.2


class Coordinate:
  def __init__(self, latitude: float, longitude: float) -> None:
    self.latitude = latitude
    self.longitude = longitude
    self.annotations: dict[str, float] = {}

  def as_dict(self) -> dict[str, float]:
    return {'latitude': self.latitude, 'longitude': self.longitude}

  def __str__(self) -> str:
    return f'Coordinate({self.latitude}, {self.longitude})'

  def __repr__(self) -> str:
    return self.__str__()

  def __eq__(self, other) -> bool:
    if not isinstance(other, Coordinate):
      return False
    return (self.latitude == other.latitude) and (self.longitude == other.longitude)

  def __sub__(self, other: Coordinate) -> Coordinate:
    return Coordinate(self.latitude - other.latitude, self.longitude - other.longitude)

  def __add__(self, other: Coordinate) -> Coordinate:
    return Coordinate(self.latitude + other.latitude, self.longitude + other.longitude)

  def __mul__(self, c: float) -> Coordinate:
    return Coordinate(self.latitude * c, self.longitude * c)

  def dot(self, other: Coordinate) -> float:
    return self.latitude * other.latitude + self.longitude * other.longitude

  def distance_to(self, other: Coordinate) -> float:
    # Haversine formula
    dlat = math.radians(other.latitude - self.latitude)
    dlon = math.radians(other.longitude - self.longitude)

    haversine_dlat = math.sin(dlat / 2.0)
    haversine_dlat *= haversine_dlat
    haversine_dlon = math.sin(dlon / 2.0)
    haversine_dlon *= haversine_dlon

    y = haversine_dlat \
        + math.cos(math.radians(self.latitude)) \
        * math.cos(math.radians(other.latitude)) \
        * haversine_dlon
    x = 2 * math.asin(math.sqrt(y))
    return x * EARTH_MEAN_RADIUS


def coordinate_from_param(param: str, params: Params | None = None) -> Coordinate | None:
  """TOP: the position a param holds ({"latitude": .., "longitude": ..} as JSON), None if it's missing or malformed:
  a corrupt one made json.loads raise and mapd_manager restart over and over"""
  if params is None:
    params = Params()

  value = params.get(param)
  try:
    pos = json.loads(value) if isinstance(value, (str, bytes)) else value
    lat, lon = float(pos["latitude"]), float(pos["longitude"])
  except (TypeError, ValueError, KeyError, OverflowError):  # TOP (B-33): a JSON integer too big for a float
    return None
  if not (math.isfinite(lat) and math.isfinite(lon) and -90. <= lat <= 90. and -180. <= lon <= 180.):
    return None
  return Coordinate(lat, lon)
