#pragma once

#include <string>
#include <unordered_map>

#include "openpilot/cereal/gen/cpp/log.capnp.h"

inline static std::unordered_map<std::string, ParamKeyAttributes> keys = {
    {"AccessToken", {CLEAR_ON_MANAGER_START | DONT_LOG, STRING}},
    {"AdbEnabled", {PERSISTENT, BOOL}},
    {"AlwaysOnDM", {PERSISTENT, BOOL}},
    {"AlwaysOnDMLock", {PERSISTENT, BOOL}},
    {"ApiCache_FirehoseStats", {PERSISTENT, JSON}},
    {"AssistNowToken", {PERSISTENT, STRING}},
    {"AthenadPid", {PERSISTENT, INT}},
    {"AthenadUploadQueue", {PERSISTENT, JSON}},
    {"AthenadRecentlyViewedRoutes", {PERSISTENT, STRING}},
    {"BootCount", {PERSISTENT, INT}},
    {"CalibrationParams", {PERSISTENT, BYTES}},
    {"CameraDebugExpGain", {CLEAR_ON_MANAGER_START, STRING}},
    {"CameraDebugExpTime", {CLEAR_ON_MANAGER_START, STRING}},
    {"CarBatteryCapacity", {PERSISTENT, INT}},
    {"CarParams", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, BYTES}},
    {"CarParamsTOP", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, BYTES}},
    {"CarParamsCache", {CLEAR_ON_MANAGER_START, BYTES}},
    {"CarParamsPersistent", {PERSISTENT, BYTES}},
    {"CarParamsPrevRoute", {PERSISTENT, BYTES}},
    {"CompletedTrainingVersion", {PERSISTENT, STRING, "0"}},
    {"ControlsReady", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"CurrentBootlog", {PERSISTENT, STRING}},
    {"CurrentRoute", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, STRING}},
    {"DisableDriverCameraIR", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, BOOL}},
    {"DisableLogging", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, BOOL}},
    {"DisablePowerDown", {PERSISTENT, BOOL}},
    {"DisableUpdates", {PERSISTENT, BOOL}},
    {"DisengageOnAccelerator", {PERSISTENT, BOOL, "0"}},
    {"DongleId", {PERSISTENT, STRING}},
    {"DoReboot", {CLEAR_ON_MANAGER_START, BOOL}},
    {"DoShutdown", {CLEAR_ON_MANAGER_START, BOOL}},
    {"DoUninstall", {CLEAR_ON_MANAGER_START, BOOL}},
    {"DriverTooDistracted", {CLEAR_ON_MANAGER_START | CLEAR_ON_IGNITION_ON, BOOL}},
    {"DriverLockoutCount", {CLEAR_ON_MANAGER_START | CLEAR_ON_IGNITION_ON, INT, "0"}},
    {"AlphaLongitudinalEnabled", {PERSISTENT | DEVELOPMENT_ONLY, BOOL}},
    {"ExperimentalMode", {PERSISTENT, BOOL}},  // TOP: chill by default as in 0.11.1 (upstream #39043 made it "1", then Autospeed removed it), sng_e2e switches it on at standstill
    {"FirmwareQueryDone", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"ForcePowerDown", {PERSISTENT, BOOL}},
    {"GitBranch", {PERSISTENT, STRING}},
    {"GitCommit", {PERSISTENT, STRING}},
    {"GitCommitDate", {PERSISTENT, STRING}},
    {"GitDiff", {PERSISTENT, STRING}},
    {"GithubSshKeys", {PERSISTENT, STRING}},
    {"GithubUsername", {PERSISTENT, STRING}},
    {"GitRemote", {PERSISTENT, STRING}},
    {"GsmApn", {PERSISTENT, STRING}},
    {"GsmMetered", {PERSISTENT, BOOL, "1"}},
    {"GsmRoaming", {PERSISTENT, BOOL}},
    {"HardwareSerial", {PERSISTENT, STRING}},
    {"HasAcceptedTerms", {PERSISTENT, STRING, "0"}},
    {"InitialCruiseSpeedKph", {PERSISTENT, INT, "40"}},
    {"InstallDate", {PERSISTENT, TIME}},
    {"IsDriverViewEnabled", {CLEAR_ON_MANAGER_START, BOOL}},
    {"IsEngaged", {PERSISTENT, BOOL}},
    {"IsLdwEnabled", {PERSISTENT, BOOL, "1"}},
    {"IsLiveStreaming", {CLEAR_ON_MANAGER_START | CLEAR_ON_IGNITION_ON, BOOL}},
    {"IsMetric", {PERSISTENT, BOOL, "1"}},
    {"IsOffroad", {CLEAR_ON_MANAGER_START, BOOL}},
    {"IsRhdDetected", {PERSISTENT, BOOL}},
    {"IsReleaseBranch", {CLEAR_ON_MANAGER_START, BOOL}},
    {"IsTestedBranch", {CLEAR_ON_MANAGER_START, BOOL}},
    {"JoystickDebugMode", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"LanguageSetting", {PERSISTENT, STRING, "en"}},
    {"LastAthenaPingTime", {CLEAR_ON_MANAGER_START, INT}},
    {"LastGPSPosition", {PERSISTENT, BYTES}},
    {"LastManagerExitReason", {CLEAR_ON_MANAGER_START, STRING}},
    {"LastOffroadStatusPacket", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, JSON}},
    {"LastAgnosPowerMonitorShutdown", {CLEAR_ON_MANAGER_START, STRING}},
    {"LastPowerDropDetected", {CLEAR_ON_MANAGER_START, STRING}},
    {"LastUpdateException", {CLEAR_ON_MANAGER_START, STRING}},
    {"LastUpdateRouteCount", {PERSISTENT, INT, "0"}},
    {"LastUpdateTime", {PERSISTENT, TIME}},
    {"LastUpdateUptimeOnroad", {PERSISTENT, FLOAT, "0.0"}},
    // TODO: rename the Live* learner cache keys to match their Cereal services, with migration for persisted values.
    {"LiveDelay", {PERSISTENT, BYTES}},
    {"LiveParametersV2", {PERSISTENT, BYTES}},
    {"LivestreamEncoderBitrate", {CLEAR_ON_MANAGER_START | DONT_LOG, INT}},
    {"LivestreamRequestKeyframe", {CLEAR_ON_MANAGER_START | DONT_LOG, BOOL}},
    {"LiveTorqueParameters", {PERSISTENT | DONT_LOG, BYTES}},
    {"LocationFilterInitialState", {PERSISTENT, BYTES}},
    {"LateralManeuverMode", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"LongitudinalManeuverMode", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"LongitudinalPersonality", {PERSISTENT, INT, std::to_string(static_cast<int>(cereal::LongitudinalPersonality::STANDARD))}},
    {"NavigationEnabled", {PERSISTENT, BOOL, "0"}},
    {"MapAlwaysOn", {PERSISTENT, BOOL, "0"}},  // TOP: the comma 3/3X's map panel without a destination too (navmapd)
    {"MapRoadLevel", {CLEAR_ON_MANAGER_START, JSON}},  // TOP: the road the driver says the car is on (top/mapd/road_level.py)
    {"MapPanelShown", {PERSISTENT, BOOL, "1"}},  // TOP: with MapAlwaysOn, the panel as last left (double tap the right third)
    {"NavMapState", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, STRING}},  // TOP: navmapd has a map (display_map.MAP_STATE_*)
    {"NavMapLastPose", {PERSISTENT | DONT_LOG, JSON}},  // TOP: where navmapd last had a fix (the map shown there without one)
    {"NavDestination", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION | DONT_LOG, JSON}},  // TOP: not in the logs
    {"NetworkMetered", {PERSISTENT, BOOL}},
    {"ObdMultiplexingChanged", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"ObdMultiplexingEnabled", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"Offroad_CarUnrecognized", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"Offroad_CarModelMismatch", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},  // TOP (F-14)
    {"Offroad_ChestnutBranch", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_ChestnutModelError", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_ChestnutNotDetected", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"Offroad_ChestnutOverheated", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_ChestnutPcieUnavailable", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_ChestnutUpdateFailed", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"Offroad_ChestnutUsbSlow", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"Offroad_ConnectivityNeeded", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_ConnectivityNeededPrompt", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_DriverMonitoringUncertain", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"Offroad_ExcessiveActuation", {PERSISTENT, JSON}},
    {"Offroad_Pairing", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_Recalibration", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"Offroad_StorageMissing", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_TemperatureTooHigh", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_UnregisteredHardware", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_UploadsIgnored", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_UpdateFailed", {CLEAR_ON_MANAGER_START, JSON}},
    {"Offroad_DriverMonitoringUncertain", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, JSON}},
    {"OnroadCycleRequested", {CLEAR_ON_MANAGER_START, BOOL}},
    {"OpenpilotEnabledToggle", {PERSISTENT, BOOL, "1"}},
    {"PandaHeartbeatLost", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"PairingEmail", {PERSISTENT, STRING}},
    {"PairingProvider", {PERSISTENT, STRING}},
    {"PrimeType", {PERSISTENT, INT}},
    {"RecordAudio", {PERSISTENT, BOOL}},
    {"RecordFront", {PERSISTENT, BOOL}},
    {"RecordFrontLock", {PERSISTENT, BOOL}},  // for the internal fleet
    {"SecOCKey", {PERSISTENT | DONT_LOG, STRING}},
    {"Notifications", {PERSISTENT, JSON}},
    {"ShowDebugInfo", {PERSISTENT, BOOL}},
    {"RouteCount", {PERSISTENT, INT, "0"}},
    {"SnoozeUpdate", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION, BOOL}},
    {"SshEnabled", {PERSISTENT, BOOL}},
    {"UbloxAvailable", {PERSISTENT, BOOL}},
    {"UpdateAvailable", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, BOOL}},
    {"UpdateFailedCount", {CLEAR_ON_MANAGER_START, INT}},
    {"UpdaterAvailableBranches", {PERSISTENT, STRING}},
    {"UpdaterCurrentDescription", {CLEAR_ON_MANAGER_START, STRING}},
    {"UpdaterCurrentReleaseNotes", {CLEAR_ON_MANAGER_START, BYTES}},
    {"UpdaterFetchAvailable", {CLEAR_ON_MANAGER_START, BOOL}},
    {"UpdaterNewDescription", {CLEAR_ON_MANAGER_START, STRING}},
    {"UpdaterNewReleaseNotes", {CLEAR_ON_MANAGER_START, BYTES}},
    {"UpdaterState", {CLEAR_ON_MANAGER_START, STRING}},
    {"UpdaterTargetBranch", {CLEAR_ON_MANAGER_START, STRING}},
    {"UpdaterLastFetchTime", {PERSISTENT, TIME}},
    {"UptimeOffroad", {PERSISTENT, FLOAT, "0.0"}},
    {"UptimeOnroad", {PERSISTENT, FLOAT, "0.0"}},
    {"ChestnutActive", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION | CLEAR_ON_IGNITION_ON, BOOL}},
    {"ChestnutLoading", {CLEAR_ON_MANAGER_START | CLEAR_ON_OFFROAD_TRANSITION | CLEAR_ON_IGNITION_ON, BOOL}},
    {"ChestnutRetry", {CLEAR_ON_MANAGER_START | CLEAR_ON_IGNITION_ON, BOOL}},
    {"Version", {PERSISTENT, STRING}},

    // TOP
    {"PandaFlashRequest", {CLEAR_ON_MANAGER_START, FLOAT}},  // "Flash Panda" in settings asks pandad.py to reflash, by this time.monotonic()
    {"PandaFlashResult", {CLEAR_ON_MANAGER_START, STRING}},  // pandad.py's answer: "ok" or what failed
    {"OpviewDeviceKey", {PERSISTENT | DONT_LOG, STRING}},  // what the paired opview apps know this device by (opview_api/pairing.py)
    {"OpviewPairingCode", {PERSISTENT | DONT_LOG, STRING}},  // opview app API (top/system/opview_api)
    {"OpviewSshRequest", {CLEAR_ON_MANAGER_START | DONT_LOG, JSON}},  // a phone's SSH key that waits to be allowed on the device (opview_api/ssh.py)
    {"OpviewWatching", {CLEAR_ON_MANAGER_START | DONT_LOG, BOOL}},  // an opview app has the live view open (webrtcd)
    {"OpviewStreamPairing", {PERSISTENT, BOOL, "1"}},  // the live view (/stream) needs that code from the LAN too
    {"NavMapboxToken", {PERSISTENT | DONT_LOG, STRING}},  // navigation without comma prime: the user's Mapbox public token (top/selfdrive/navigation)
    {"NavPlaces", {PERSISTENT | DONT_LOG, JSON}},  // navigation: recent and favorite destinations (opview /nav), not in the logs
    {"AccelPersonality", {PERSISTENT, INT}},
    {"AleSato_AutomaticBrakeHold", {PERSISTENT, BOOL}},
    {"Dynamic_Follow", {PERSISTENT, BOOL}},
    {"CarModel", {PERSISTENT, STRING, "[-Not selected-]"}},
    {"ToyotaTune", {PERSISTENT, BOOL}},
    {"dp_device_offroad", {CLEAR_ON_MANAGER_START, BOOL}},
    {"dp_dev_opview", {PERSISTENT, BOOL, "0"}},
    {"dp_atl", {PERSISTENT, BOOL}},
    {"DrivingPersonalitiesUIWheel", {PERSISTENT, BOOL, "1"}},
    // driving model picked in settings (top/selfdrive/modeld)
    {"DrivingModel", {PERSISTENT, JSON}},
    {"DrivingModelActive", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, STRING}},
    {"DrivingModelList", {PERSISTENT, JSON}},
    {"DrivingModelStatus", {CLEAR_ON_MANAGER_START, JSON}},
    {"e2e_link", {PERSISTENT, BOOL, "1"}},
    {"LastGPSPositionLLK", {PERSISTENT, STRING}},
    {"fleetmanager", {PERSISTENT, BOOL, "1"}},
    {"FleetManagerPairing", {PERSISTENT, BOOL, "1"}},  // its pages need opview's pairing code (OpviewPairingCode)
    {"LateralAllowed", {CLEAR_ON_MANAGER_START | CLEAR_ON_ONROAD_TRANSITION, BOOL}},
    {"DisableLateralLagLearning", {PERSISTENT, BOOL}},
    {"LaneCentering", {PERSISTENT, BOOL}},
    {"NNFF", {PERSISTENT, BOOL}},
    {"NudgelessLaneChange", {PERSISTENT, BOOL}},
    {"OnroadScreenOff", {PERSISTENT, BOOL}},
    {"PrimeAd", {PERSISTENT, BOOL}},
    {"QuietDrive", {PERSISTENT, BOOL}},
    {"AlertVolume", {PERSISTENT, INT, "50"}},  // percent, selfdrive/ui/lib/sound_volume.py: 50 as soundd has it, 100 full volume
    {"ReverseAccChange", {PERSISTENT, BOOL, "1"}},
    {"road_edge_detection", {PERSISTENT, BOOL, "1"}},
    {"SmoothStops", {PERSISTENT, BOOL, "0"}},
    {"sng_e2e", {PERSISTENT, BOOL}},
    {"SngExperimental", {PERSISTENT, BOOL}},  // TOP: ExperimentalMode is on because sng_e2e turned it on (plannerd turns a left one off)
    {"PitchOffset", {PERSISTENT, FLOAT}},  // TOP: upstream locationd's calibrated pitch minus locationd_llk's (rad), learned in controlsd
    {"StandstillMode", {PERSISTENT, BOOL}},
    {"TimSignals", {PERSISTENT, BOOL, "1"}},
    {"topsng", {PERSISTENT, BOOL}},
    {"toyotaautolock", {PERSISTENT, BOOL, "1"}},
    {"toyotaautounlock", {PERSISTENT, BOOL, "1"}},
    {"toyota_bsm", {PERSISTENT, BOOL}},
    {"ToyotaDriveMode", {PERSISTENT, BOOL}},
    {"toyota_stock_long", {PERSISTENT, BOOL}},

    // mapd. TOP: v1's outputs (MapSpeedLimit, RoadName, MapTargetVelocities...) are v2's mapdOut/mapdExtendedOut
    {"MapdVersion", {PERSISTENT, STRING}},
    {"MapdSettings", {PERSISTENT, JSON}},  // TOP: mapd (v2)'s own settings, which it reads; mapd_manager sets the curves' lateral accel
    {"Offroad_OSMUpdateRequired", {CLEAR_ON_MANAGER_START, JSON}},
    {"OsmDbUpdatesCheck", {CLEAR_ON_MANAGER_START, BOOL}},
    {"OsmDownloadedDate", {PERSISTENT, STRING, "0.0"}},
    {"RegistrationGaveUp", {PERSISTENT, BOOL}},  // TOP: the last start got no answer to registering (no internet): the next ones wait less
    {"TiciImei", {PERSISTENT | DONT_LOG, JSON}},  // TOP: a comma three's, for its next start to register with (tici_modem.py)
    {"OsmDownloadIncomplete", {PERSISTENT, BOOL}},  // TOP (B-29): the last map download asked of mapd didn't finish whole
    {"OSMDownloadLocations", {PERSISTENT, JSON}},
    {"OSMDownloadProgress", {CLEAR_ON_MANAGER_START, JSON}},
    {"OsmLocal", {PERSISTENT, BOOL}},
    {"OsmLocationName", {PERSISTENT, STRING}},
    {"OsmLocationTitle", {PERSISTENT, STRING}},
    {"OsmLocationUrl", {PERSISTENT, STRING}},
    {"OsmStateName", {PERSISTENT, STRING, "All"}},
    {"OsmStateTitle", {PERSISTENT, STRING}},
    {"OsmWayTest", {PERSISTENT, STRING}},

    // Speed Limit
    {"MobileCameraWarning", {PERSISTENT, BOOL, "1"}},  // liveMapDataTOP.speedCamera has the places of mobile cameras too
    {"EnforcementWarning", {PERSISTENT, BOOL, "1"}},  // liveMapDataTOP.enforcement: what else than the speed cameras fine for
    {"SpeedCameraVolume", {PERSISTENT, INT, "50"}},  // AlertVolume's, for the words of SpeedCameraVoice
    {"SpeedCameraVoice", {PERSISTENT, BOOL, "1"}},  // the speed camera ahead (liveMapDataTOP.speedCamera), told by soundd
    {"SpeedLimitMode", {PERSISTENT, INT, "1"}},
    {"SpeedLimitOffsetType", {PERSISTENT, INT, "0"}},
    {"SpeedLimitPolicy", {PERSISTENT, INT, "3"}},
    {"SpeedLimitValueOffset", {PERSISTENT, INT, "0"}},
    // TOP: Taiwan's speed limits from the government's open data (top/mapd/tw_limits)
    {"TwLimitsDate", {PERSISTENT, STRING}},  // of the data in use
    {"SpeedLimitSign", {PERSISTENT, INT, "0"}},  // 0: shown before a speed camera, where the cameras are known. 1: always
    {"TwLimitsSource", {PERSISTENT, INT, "0"}},  // 0: the government's, OSM's where it has none. 1: the government's only. 2: OSM's only
    {"TwLimitsStatus", {CLEAR_ON_MANAGER_START, JSON}},
    {"TwLimitsUpdate", {CLEAR_ON_MANAGER_START, BOOL}},
    // TOP: the traffic ahead on Taiwan's freeways (top/mapd/freeway_traffic)
    {"FreewayTraffic", {PERSISTENT, BOOL, "0"}},
    {"FreewayTrafficStatus", {CLEAR_ON_MANAGER_START, JSON}},  // how it went with each source, for the settings
    {"TdxClientId", {PERSISTENT | DONT_LOG, STRING}},  // the user's own key for 交通部's TDX
    {"TdxClientSecret", {PERSISTENT | DONT_LOG, STRING}},
    // Smart Cruise Control
    {"SmartCruiseControlMap", {PERSISTENT, BOOL, "0"}},
    {"SmartCruiseControlVision", {PERSISTENT, BOOL, "1"}},
    {"SmartCruiseControlNav", {PERSISTENT, BOOL, "0"}},  // TOP: N-TSC, slow down for the navigation route's turns
    {"CurveSpeedLearning", {PERSISTENT, BOOL, "0"}},  // TOP: learned turn speeds for V-TSC and M-TSC
    {"CurveSpeedLearned", {PERSISTENT, JSON}},  // TOP: what CurveSpeedLearning learned (curve_speed/learned.py)
    {"NavTurnDesire", {PERSISTENT, BOOL, "0"}},  // TOP: at a turn of the route, the matching blinker asks the model to turn
};
