using Cxx = import "/include/c++.capnp";
$Cxx.namespace("cereal");

@0xb526ba661d550a59;

# custom.capnp: a home for empty structs reserved for custom forks
# These structs are guaranteed to remain reserved and empty in mainline
# cereal, so use these if you want custom events in your fork.

# DO rename the structs
# DON'T change the identifier (e.g. @0x81c2f05a394cf4af)

struct TopControlsState @0x81c2f05a394cf4af {
  alkaActive @0 :Bool;
  laneCenteringCurvature @1 :Float32;  # lane centering: added to the model's desired curvature (1/m, right positive)
  laneCenteringOffset @2 :Float32;     # plan minus lane centre at the aim point (m, right positive)
  laneCenteringWeight @3 :Float32;
  laneCenteringHeld @4 :Bool;          # integral stopped: the car lagged the command (held wheel)
  laneCenteringRecovery @5 :Float32;   # share of the proportional part kept: the car is already heading back
  laneCenteringEdge @6 :Float32;       # share of the correction kept by the road edge limit
  pitch @7 :Float32;                   # the calibrated pitch without the learned offset (rad, downhill negative): TOP's downhill features
  pitchOffset @8 :Float32;             # the offset learned against locationd_llk (top/selfdrive/controls/lib/pitch_offset.py)
  laneCenteringAround @9 :Float32;     # share of the correction kept: less while the model goes round something
}

struct LongitudinalPlanTOP @0xaedffd8f31e7b55d {
  accelPersonality @0 :AccelerationPersonality;
  longitudinalPlanSource @1 :LongitudinalPlanSource;
  smartCruiseControl @2 :SmartCruiseControl;
  speedLimit @3 :SpeedLimit;
  vTarget @4 :Float32;
  aTarget @5 :Float32;
  # TOP: the long MPC's close-follow terms (long_mpc.py), for rlogs: leadEase 0..1 (LEAD_EASE_T), closeRelief the
  # a-change weight's factor (CLOSE_RELIEF, after the ease), leadDangerFactor where the danger zone starts
  leadEase @6 :Float32;
  closeRelief @7 :Float32;
  leadDangerFactor @8 :Float32;

  enum AccelerationPersonality {
    sport @0;
    normal @1;
    eco @2;
    stock @3;
  }

  struct SmartCruiseControl {
    vision @0 :Vision;
    map @1 :Map;
    nav @2 :Nav;  # TOP: N-TSC, the navigation route's next turn (nav_controller.py)

    struct Vision {
      state @0 :VisionState;
      vTarget @1 :Float32;
      aTarget @2 :Float32;
      currentLateralAccel @3 :Float32;
      maxPredictedLateralAccel @4 :Float32;
      enabled @5 :Bool;
      active @6 :Bool;
    }

    struct Map {
      state @0 :MapState;
      vTarget @1 :Float32;
      aTarget @2 :Float32;
      enabled @3 :Bool;
      active @4 :Bool;
    }

    struct Nav {
      state @0 :MapState;
      vTarget @1 :Float32;
      aTarget @2 :Float32;
      enabled @3 :Bool;
      active @4 :Bool;
    }

    enum VisionState {
      disabled @0; # System disabled or inactive.
      enabled @1; # No predicted substantial turn on vision range.
      entering @2; # A substantial turn is predicted ahead, adapting speed to turn comfort levels.
      turning @3; # Actively turning. Managing acceleration to provide a roll on turn feeling.
      leaving @4; # Road ahead straightens. Start to allow positive acceleration.
      overriding @5; # System overriding with manual control.
    }

    enum MapState {
      disabled @0; # System disabled or inactive.
      enabled @1; # No predicted substantial turn on map range.
      turning @2; # Actively turning. Managing acceleration to provide a roll on turn feeling.
      overriding @3; # System overriding with manual control.
    }
  }

  struct SpeedLimit {
    resolver @0 :Resolver;
    assist @1 :Assist;

    struct Resolver {
      speedLimit @0 :Float32;
      distToSpeedLimit @1 :Float32;
      source @2 :Source;
      speedLimitOffset @3 :Float32;
      speedLimitLast @4 :Float32;
      speedLimitFinal @5 :Float32;
      speedLimitFinalLast @6 :Float32;
      speedLimitValid @7 :Bool;
      speedLimitLastValid @8 :Bool;
    }

    struct Assist {
      state @0 :AssistState;
      enabled @1 :Bool;
      active @2 :Bool;
      vTarget @3 :Float32;
      aTarget @4 :Float32;
    }

    enum Source {
      none @0;
      car @1;
      map @2;
    }

    enum AssistState {
      disabled @0;
      inactive @1; # No speed limit set or not enabled by parameter.
      preActive @2;
      pending @3; # Awaiting new speed limit.
      adapting @4; # Reducing speed to match new speed limit.
      active @5; # Cruising at speed limit.
    }
  }

  enum LongitudinalPlanSource {
    cruise @0;
    sccVision @1;
    sccMap @2;
    speedLimitAssist @3;
    sccNav @4;  # TOP: N-TSC
  }
}

struct ModelExt @0xf35cc4560bbf6ec2 {
  leftEdgeDetected @0 :Bool;
  rightEdgeDetected @1 :Bool;
}

struct LiveMapDataTOP @0xda96579883444c35 {
  speedLimitValid @0 :Bool;
  speedLimit @1 :Float32;
  speedLimitAheadValid @2 :Bool;
  speedLimitAhead @3 :Float32;
  speedLimitAheadDistance @4 :Float32;
  roadName @5 :Text;
  roadKnown @6 :Bool;  # TOP: mapd has the car on a road (a tile loaded, a way chosen), whether or not it has a limit
  speedLimitSource @7 :SpeedLimitSource;  # TOP: whose speedLimit is
  roadLevel @8 :RoadLevel;  # TOP: mapd's: on a viaduct or the road under it, none without two of them here
  roadLevelChosen @9 :Bool;  # TOP: the driver's choice (MapRoadLevel)
  speedCamera @10 :SpeedCamera;  # TOP
  enforcement @11 :Enforcement;  # TOP
  goesOn @12 :Bool;  # TOP: no position (a tunnel): the limits and the name are of the numbered road the car was on, by the distance driven
  # TOP: and where on it the car is then, for the map (navmapd): on a freeway, an expressway or in a tunnel
  placeKnown @13 :Bool;
  placeLatitude @14 :Float64;
  placeLongitude @15 :Float64;
  placeBearing @16 :Float32;  # deg

  # TOP: the fixed speed camera to warn of (top/mapd/tw_limits/cameras.py), whatever the road's limit is
  struct SpeedCamera {
    known @0 :Bool;  # the data has this place's cameras: none ahead is none
    ahead @1 :Bool;  # from some way before it until it's passed. What follows is of it:
    id @2 :UInt32;
    average @3 :Bool;  # 區間測速: the start of a stretch whose average speed is measured
    limit @4 :Float32;  # m/s
    distance @5 :Float32;  # m
    passedId @6 :UInt32;  # the last one passed, 0 for none

    inStretch @7 :Bool;  # in such a stretch, from its start
    stretchLimit @8 :Float32;  # m/s
    stretchLeft @9 :Float32;  # m
    stretchAverage @10 :Float32;  # m/s since its start, 0 not known yet
    stretchLength @11 :Float32;  # m

    mobile @12 :Bool;  # the one ahead: only a place where the police often put a mobile one. limit: 0 if it isn't known
  }

  # TOP: the place ahead where cameras fine for something else than the speed (top/mapd/tw_limits/enforcement.py)
  struct Enforcement {
    ahead @0 :Bool;  # from some way before it until it's passed. What follows is of it:
    id @1 :UInt32;
    distance @2 :Float32;  # m
    kinds @3 :List(Kind);  # for what, the ones that matter most to a car first

    enum Kind {
      other @0;  # 科技執法: the police don't say for what, or it's something else
      redLight @1;  # 闖紅燈
      distance @2;  # 車距: too close to the car ahead
      laneChange @3;  # 變換車道, 跨越雙白線, 槽化線
      pedestrian @4;  # 未停讓行人
      turn @5;  # 違規轉彎, 迴轉
      signs @6;  # 未依標誌, 標線, 號誌指示行駛
      junction @7;  # 路口未淨空
      parking @8;  # 違規停車
      banned @9;  # 禁行車種
      seatbelt @10;  # 未繫安全帶
      tooSlow @11;  # below the lowest speed allowed
    }
  }

  enum SpeedLimitSource {
    none @0;
    osm @1;  # OpenStreetMap's, from mapd
    # Taiwan's open data (top/mapd/tw_limits)
    sign @2;  # a 省道's or 快速公路's speed limit signs
    freeway @3;  # 國道's table of limits
    camera @4;  # a fixed speed camera's
    taipei @5;  # 臺北市's table of streets
  }
}

struct CarStateTOP @0x80ae746ee2596b11 {
  speedLimit @0 :Float32;
  brakeholdGovernor @1 :Bool;
  accelProfile @2 :UInt8;
  steeringWheelCar @3 :Bool;  # Toyota: UI moves the experimental mode / personality buttons to the steering wheel
  brakeholdSlopeBlocked @4 :Bool;  # Toyota: stopped as the automatic brakehold needs, on a downhill too steep for it: not held
}

struct CarParamsTOP @0xa5cd762cd951a455 {
  experimentalModeViaWheel @0 :Bool = true;
  twilsoncoNNFF @1 :Bool;
  nnModelName @2 :Text;
  nnModelFuzzyMatch @3 :Bool;
  # longitudinal stopping/starting tune, dropped from upstream CarParams in 0.11.2
  vEgoStopping @4 :Float32;
  vEgoStarting @5 :Float32;
  stoppingDecelRate @6 :Float32;
}

struct DeviceStateTOP @0xf98d843bfd7004a3 {
  wifiIpAddress @0 :Text;
}

struct SelfdriveStateTOP @0xb86e6369214c01c8 {
  # cruise buttons for plannerd (Speed Limit Assist confirm), as sunnypilot's selfdriveStateSP
  buttonsPressed @0 :UInt16;  # bit per ButtonEvent.Type currently held
  buttonsReleaseToggle @1 :UInt16;  # bit flips on every release, so a 20 Hz reader never misses one
}

struct FreewayTrafficTOP @0xf416ec09499d9d19 {
  # what's ahead on the freeway in Taiwan the car is on (top/mapd/freeway_traffic), to be shown only
  road @0 :Text;  # "1", "1H" the elevated 國道1號, "2A" 國道2甲. "" not on one
  kilometresUp @1 :Bool;  # south, east
  kilometre @2 :Float32;
  speedSource @3 :Source;
  eventSource @4 :Source;
  items @5 :List(Item);  # the most important first

  enum Source {
    none @0;
    freewayBureau @1;  # 高速公路局
    tdx @2;  # 交通部 TDX
  }

  struct Item {
    kind @0 :Kind;
    distance @1 :Float32;  # m, 0 in it
    length @2 :Float32;  # m from there (or the car) on, 0 for a place
    speed @3 :Float32;  # km/h, 0 not known
    lanes @4 :Text;  # those blocked: "1,2,RS" from the inside, LS and RS the shoulders. "all". "" none or not known
    place @5 :Text;  # "林口–桃園", or the interchange's name
  }

  enum Kind {
    other @0;
    jam @1;  # below 40 km/h
    slow @2;  # below 60 km/h
    closed @3;
    accident @4;
    roadwork @5;
    control @6;
    obstacle @7;  # something on the road
    breakdown @8;  # a car that stopped
    disaster @9;
    weather @10;
    exitJam @11;  # an exit's queue
  }
}

struct CustomReserved9 @0xa1680744031fdb2d {
}

struct CustomReserved10 @0xcb9fd56c7057593a {
}

struct CustomReserved11 @0xc2243c65e0340384 {
}

struct CustomReserved12 @0x9ccdc8676701b412 {
}

struct CustomReserved13 @0xcd96dafb67a082d0 {
}

struct CustomReserved14 @0xb057204d7deadf3f {
}

struct CustomReserved15 @0xbd443b539493bc68 {
}

struct CustomReserved16 @0xfc6241ed8877b611 {
}

# TOP: pfeiferj's mapd (v2), from its cereal/custom/custom.capnp as is (third_party/mapd_pfeiferj/cereal, the
# version there): CustomReserved17/18/19 are its MapdExtendedOut/MapdIn/MapdOut (the same ids), log.capnp's
# mapdExtendedOut/mapdIn/mapdOut. Not changed here: mapd writes and reads them by this layout

struct MapdDownloadLocationDetails @0xff889853e7b0987f {
  location @0 :Text;
  totalFiles @1 :UInt32;
  downloadedFiles @2 :UInt32;
}

struct MapdDownloadProgress @0xfaa35dcac85073a2 {
  active @0 :Bool;
  cancelled @1 :Bool;
  totalFiles @2 :UInt32;
  downloadedFiles @3 :UInt32;
  locations @4 :List(Text);
  locationDetails @5 :List(MapdDownloadLocationDetails);
}

struct MapdPathPoint @0xd6f78acca1bc3939 {
  latitude @0 :Float64;
  longitude @1 :Float64;
  curvature @2 :Float32;
  targetVelocity @3 :Float32;
}

struct MapdPosition @0xde9705979aca8339 {
  latitude @0 :Float64;
  longitude @1 :Float64;
}

struct MapdExtendedOut @0xa30662f84033036c {
  downloadProgress @0 :MapdDownloadProgress;
  settings @1 :Text;
  path @2 :List(MapdPathPoint);
  position @3 :MapdPosition;
  loopRateAverage @4 :Float32;
  loopRateMin @5 :Float32;
}

enum MapdInputType {
  download @0;
  reloadSettings @9;
  saveSettings @10;
  loadDefaultSettings @21;
  loadRecommendedSettings @22;
  loadPersistentSettings @26;
  cancelDownload @27;
  setJsonPathFloat @43;
  setJsonPathText @44;
  setJsonPathBool @45;
  acceptSpeedLimit @34;
  setRoadLevel @47;  # TOP: str is a RoadLevel, elevated or surface: the road the driver says the car is on

  # DEPRECATED settings inputs
  setLogLevel @6;
  setLogSource @29;
  setLogJson @28;
  setTargetLateralAccel @1;
  setSpeedLimitOffset @2;
  setSpeedLimitControl @3;
  setMapCurveSpeedControl @4;
  setVisionCurveSpeedControl @5;
  setVisionCurveTargetLatA @7;
  setVisionCurveMinTargetV @8;
  setEnableSpeed @11;
  setVisionCurveUseEnableSpeed @12;
  setMapCurveUseEnableSpeed @13;
  setSpeedLimitUseEnableSpeed @14;
  setHoldLastSeenSpeedLimit @15;
  setTargetSpeedJerk @16;
  setTargetSpeedAccel @17;
  setTargetSpeedTimeOffset @18;
  setDefaultLaneWidth @19;
  setMapCurveTargetLatA @20;
  setSlowDownForNextSpeedLimit @23;
  setSpeedUpForNextSpeedLimit @24;
  setHoldSpeedLimitWhileChangingSetSpeed @25;
  setExternalSpeedLimitControl @30;
  setExternalSpeedLimit @31;
  setSpeedLimitPriority @32;
  setSpeedLimitChangeRequiresAccept @33;
  setPressGasToAcceptSpeedLimit @35;
  setAdjustSetSpeedToAcceptSpeedLimit @36;
  setAcceptSpeedLimitTimeout @37;
  setPressGasToOverrideSpeedLimit @38;
  setConditionalSpeedLimitControl @39;
  setShadowCarState @40;
  setShadowModelV2 @41;
  setShadowGpsLocation @42;
  setShadowGpsLocationExternal @46;
}

enum WaySelectionType {
  current @0;
  predicted @1;
  possible @2;
  extended @3;
  fail @4;
}

# TOP: a viaduct and the road under it (or an expressway and its side road) fit a GPS place both: which one is taken
enum RoadLevel {
  none @0;  # no road on another level here
  surface @1;  # the lower one is taken, there is a higher one
  elevated @2;  # the higher one is taken, there is a lower one
  either @3;  # not known which: no road is taken
}

enum SpeedLimitOffsetType {
  static @0;
  percent @1;
}

struct MapdIn @0xc86a3d38d13eb3ef {
  type @0 :MapdInputType;
  float @1 :Float32;
  str @2 :Text;
  bool @3 :Bool;
  jsonPath @4 :Text;
}

enum RoadContext {
  freeway @0;
  city @1;
  unknown @2;
}

# WARNING: must be kept in perfect sync (names and values) with the
# HighwayClass enum in cereal/offline/offline.capnp — state.go casts directly
# between the two generated enum types.
# unknown either means the way's highway tag was not one of the listed values
# or the loaded map tiles predate this field.
enum HighwayClass {
  unknown @0;
  motorway @1;
  motorwayLink @2;
  trunk @3;
  trunkLink @4;
  primary @5;
  primaryLink @6;
  secondary @7;
  secondaryLink @8;
  tertiary @9;
  tertiaryLink @10;
  unclassified @11;
  residential @12;
  livingStreet @13;
}

struct MapdOut @0xa4f1eb3323f5f582 {
  wayName @0 :Text;
  wayRef @1 :Text;
  roadName @2 :Text;
  speedLimit @3 :Float32;
  nextSpeedLimit @4 :Float32;
  nextSpeedLimitDistance @5 :Float32;
  hazard @6 :Text;
  nextHazard @7 :Text;
  nextHazardDistance @8 :Float32;
  advisorySpeed @9 :Float32;
  nextAdvisorySpeed @10 :Float32;
  nextAdvisorySpeedDistance @11 :Float32;
  oneWay @12 :Bool;
  lanes @13 :UInt8;
  tileLoaded @14 :Bool;
  speedLimitSuggestedSpeed @15 :Float32;
  suggestedSpeed @16 :Float32;
  estimatedRoadWidth @17 :Float32;
  roadContext @18 :RoadContext;
  distanceFromWayCenter @19 :Float32;
  visionCurveSpeed @20 :Float32;
  mapCurveSpeed @21 :Float32;
  waySelectionType @22 :WaySelectionType;
  speedLimitAccepted @23 :Bool;
  highwayClass @24 :HighwayClass;
  wayId @25 :Int64;
  conditionalSpeedLimit @26 :Text;
  isForward @27 :Bool;
  roadLevel @28 :RoadLevel;  # TOP
  roadLevelChosen @29 :Bool;  # TOP: by the driver (setRoadLevel)
}
