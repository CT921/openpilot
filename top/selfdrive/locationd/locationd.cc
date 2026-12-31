#include "top/selfdrive/locationd/locationd.h"
#include "openpilot/cereal/services.h"

#include <sys/time.h>
#include <sys/resource.h>

#include <algorithm>
#include <cmath>
#include <vector>

using namespace EKFS;
using namespace Eigen;

ExitHandler do_exit;
const double ACCEL_SANITY_CHECK = 100.0;  // m/s^2
const double ROTATION_SANITY_CHECK = 10.0;  // rad/s
const double TRANS_SANITY_CHECK = 200.0;  // m/s
const double CALIB_RPY_SANITY_CHECK = 0.5; // rad (+- 30 deg)
const double ALTITUDE_SANITY_CHECK = 10000; // m
const double MIN_STD_SANITY_CHECK = 1e-5; // m or rad
const double VALID_TIME_SINCE_RESET = 1.0; // s
const double VALID_POS_STD = 50.0; // m
const double MAX_RESET_TRACKER = 5.0;
const double SANE_GPS_UNCERTAINTY = 1500.0; // m
const double RESET_TRACKER_DECAY = 0.99995;
// TOP (B-45), as upstream's locationd: bad inputs of a service count against a limit for its rate (10 at 20 Hz, half a
// second of them), and good ones take one over it away in ~10 s, at any rate. It was one bad input against a decay
// per message for 100 Hz: one bad calibration (4 Hz) held inputsOK false for 4 minutes
const double INPUT_INVALID_LIMIT = 10.0;
const double INPUT_INVALID_RECOVERY = 10.0; // s
const std::vector<std::string> CRITICAL_INPUT_SERVICES = {"cameraOdometry", "extrinsicsCalibration", "accelerometer", "gyroscope"};
// TOP (B-42), as upstream's: the pose is of the frames before the one modeld's message is about (context frames)
const double CAM_ODO_POSE_DELAY = 0.1; // s
const double CAM_ODO_MAX_AGE = 1.0; // s, from its frame's end to the message
const double MAX_FILTER_REWIND_TIME = 0.8; // s
const double YAWRATE_CROSS_ERR_CHECK_FACTOR = 30;

// TODO: GPS sensor time offsets are empirically calculated
// They should be replaced with synced time from a real clock
const double GPS_QUECTEL_SENSOR_TIME_OFFSET = 0.630; // s
const double GPS_UBLOX_SENSOR_TIME_OFFSET = 0.095; // s
// TOP (B-38, B-41): what makes a fix good enough to keep or start gps mode (gpsOK), as the GNSS path had (pos std 50,
// vel std 5); and how the filter's resets follow GPS: a fix far from it (a jump) has to be one of
// GPS_CONSISTENT_CNT in a row, with this accuracy to reset the position; the GPS bearing sets the heading only at
// speed, accurate, going forward, also GPS_CONSISTENT_CNT fixes in a row
// gpsOK: a good fix arrived (its message, not the fix's time, B-41 residual 3) this recently; qcom's come at 1 Hz, and
// one missed (~2.1 s apart) doesn't make it false
const double GPS_OK_TIME = 2.0; // s
const double GPS_OK_TIME_QCOM = 2.5; // s
const float  GPS_POS_STD_THRESHOLD = 50.0; // m, horizontalAccuracy
// (B-41 residual 4) qcomgpsd doesn't fill horizontalAccuracy (0: every fix passed) and puts the VDOP in
// verticalAccuracy: its fixes go by the VDOP, this one for the 50 m (a position is off ~the DOP times ~5 m of range
// error). The usual is ~1.6-1.9 (C3X logs), a cold start's first fixes 66
const float  GPS_QCOM_VDOP_THRESHOLD = 10.0;
const float  GPS_VEL_STD_THRESHOLD = 5.0; // m/s, speedAccuracy
const float  GPS_POS_STD_RESET_THRESHOLD = 10.0; // m
const double GPS_POS_ERROR_RESET_THRESHOLD = 100.0; // m
const double GPS_POS_GATE_SIGMAS = 4.0; // a fix further than this from the filter, in their combined std, is a jump
const int    GPS_CONSISTENT_CNT = 3;
// (B-41 residual 1) in a row means agreeing with the one before: within this of where the GPS's own speed puts it from
// there (heading error: of the one before's), and this soon after it. A fix dropped in between doesn't count
const double GPS_CONSISTENT_DIST = 20.0; // m
const double GPS_ORIENTATION_CONSISTENT = 0.35; // rad, 20 deg: twice the bearing accuracy needed
const double GPS_CONSISTENT_MAX_GAP = 2.5; // s, a missed qcom fix
const double GPS_BEARING_MIN_SPEED = 5.0; // m/s
const float  GPS_BEARING_STD_THRESHOLD = 10.0; // deg, bearingAccuracyDeg
const double GPS_ORIENTATION_ERROR_RESET_THRESHOLD = 1.0; // rad
const double GPS_WAY_MIN_SPEED = 2.0; // m/s, the GPS's and the filter's: slower, the GPS's way is noise
const double GPS_WAY_COS = std::cos(1.0); // rad, between the ways they have the car going
// (B-41) going forward, for the bearing: by the gear while carState comes this recently, else the camera odometry
const double CAR_STATE_MAX_AGE = 1.0; // s
// TOP (B-43): an orientation (and its calibrated one, mapd's bearing) is valid with GPS and this certain (roll, pitch,
// yaw): a reset puts 1 rad on it, and the yaw stays that unknown until the car moves
const double ORIENTATION_VALID_STD = 0.1; // rad
// TOP: velocityDevice's std (norm, m/s) under which it's a speed. It was always valid: at a start, and after a reset
// without GPS, the filter's velocity is its initial one, about 0, whatever the car does (0000005b: 15 m/s off, 19 at
// most, for the 2 min until the first fix, its std over 5; tests/velocity_std.py has the numbers, of 7 trips)
const double VALID_VEL_STD = 2.0;
// TOP: and how far off the car's own speed (carState, as recent as CAR_STATE_MAX_AGE) it is one: m/s, or that share of it. After a first
// fix the filter doesn't have which way the car faces yet: until the bearing sets it (~3 s) the GPS's velocity and the camera's pull
// against each other, and what's left between them is anything with a small std (0000005d: 0.2 m/s at 6.3, std 0.2, and going the other
// way, 175 deg off)
const double VALID_VEL_CAR_DIFF = 2.0;
const double VALID_VEL_CAR_DIFF_SHARE = 0.1;
// TOP: a fix whose speed is further off the car's own than this (m/s, and that share of it) isn't where the car is either: between two tunnels
// of 國道5號 the GPS had 8 s of them (0000003f: 4 to 9 m/s at 18, 800 m off, hAcc 30 to 86 m), taken in, and the position was 230 to 420 m
// off for the next 1.6 km. 17,550 good ones of 3 trips: 4.2 m/s off at the most. Of 7 more only some between high buildings are left out
// (00000001: 6 m/s low, 50 m behind the car, though hAcc says 4 m)
const double GPS_CAR_SPEED_DIFF = 5.0;
const double GPS_CAR_SPEED_DIFF_SHARE = 0.25;
const double HEADING_UNKNOWN_STD = 0.5; // rad: a reset leaves 1 rad, the GPS bearing ~0.15

const bool   DEBUG = getenv("DEBUG") != nullptr && std::string(getenv("DEBUG")) != "0";

static VectorXd floatlist2vector(const capnp::List<float, capnp::Kind::PRIMITIVE>::Reader& floatlist) {
  VectorXd res(floatlist.size());
  for (int i = 0; i < floatlist.size(); i++) {
    res[i] = floatlist[i];
  }
  return res;
}

static Vector4d quat2vector(const Quaterniond& quat) {
  return Vector4d(quat.w(), quat.x(), quat.y(), quat.z());
}

static Quaterniond vector2quat(const VectorXd& vec) {
  return Quaterniond(vec(0), vec(1), vec(2), vec(3));
}

static void init_measurement(cereal::LiveLocationKalman::Measurement::Builder meas, const VectorXd& val, const VectorXd& std, bool valid) {
  meas.setValue(kj::arrayPtr(val.data(), val.size()));
  meas.setStd(kj::arrayPtr(std.data(), std.size()));
  meas.setValid(valid);
}


static MatrixXdr rotate_cov(const MatrixXdr& rot_matrix, const MatrixXdr& cov_in) {
  // To rotate a covariance matrix, the cov matrix needs to multiplied left and right by the transform matrix
  return ((rot_matrix *  cov_in) * rot_matrix.transpose());
}

static VectorXd rotate_std(const MatrixXdr& rot_matrix, const VectorXd& std_in) {
  // Stds cannot be rotated like values, only covariances can be rotated
  return rotate_cov(rot_matrix, std_in.array().square().matrix().asDiagonal()).diagonal().array().sqrt();
}

Localizer::Localizer(LocalizerGnssSource gnss_source) {
  this->kf = std::make_unique<LiveKalman>();
  this->reset_kalman();

  this->calib = Vector3d(0.0, 0.0, 0.0);
  this->device_from_calib = MatrixXdr::Identity(3, 3);
  this->calib_from_device = MatrixXdr::Identity(3, 3);

  for (int i = 0; i < POSENET_STD_HIST_HALF * 2; i++) {
    this->posenet_stds.push_back(10.0);
  }

  VectorXd ecef_pos = this->kf->get_x().segment<STATE_ECEF_POS_LEN>(STATE_ECEF_POS_START);
  this->converter = std::make_unique<LocalCoord>((ECEF) { .x = ecef_pos[0], .y = ecef_pos[1], .z = ecef_pos[2] });
  this->configure_gnss_source(gnss_source);

  for (const std::string &service : CRITICAL_INPUT_SERVICES) {
    double frequency = services.at(service).frequency;
    double limit = std::max(1.0, std::round(INPUT_INVALID_LIMIT * frequency / 20.0));
    this->input_invalid_threshold[service] = limit - 0.5;
    this->input_invalid_decay[service] = std::pow(1.0 - 1.0 / (2.0 * limit), 1.0 / (INPUT_INVALID_RECOVERY * frequency));
    this->observation_values_invalid[service] = 0.0;
  }
}

void Localizer::build_live_location(cereal::LiveLocationKalman::Builder& fix, bool gps_ok) {
  VectorXd predicted_state = this->kf->get_x();
  MatrixXdr predicted_cov = this->kf->get_P();
  VectorXd predicted_std = predicted_cov.diagonal().array().sqrt();

  VectorXd fix_ecef = predicted_state.segment<STATE_ECEF_POS_LEN>(STATE_ECEF_POS_START);
  ECEF fix_ecef_ecef = { .x = fix_ecef(0), .y = fix_ecef(1), .z = fix_ecef(2) };
  VectorXd fix_ecef_std = predicted_std.segment<STATE_ECEF_POS_ERR_LEN>(STATE_ECEF_POS_ERR_START);
  VectorXd vel_ecef = predicted_state.segment<STATE_ECEF_VELOCITY_LEN>(STATE_ECEF_VELOCITY_START);
  VectorXd vel_ecef_std = predicted_std.segment<STATE_ECEF_VELOCITY_ERR_LEN>(STATE_ECEF_VELOCITY_ERR_START);
  VectorXd fix_pos_geo_vec = this->get_position_geodetic();
  VectorXd orientation_ecef = quat2euler(vector2quat(predicted_state.segment<STATE_ECEF_ORIENTATION_LEN>(STATE_ECEF_ORIENTATION_START)));
  VectorXd orientation_ecef_std = predicted_std.segment<STATE_ECEF_ORIENTATION_ERR_LEN>(STATE_ECEF_ORIENTATION_ERR_START);
  MatrixXdr orientation_ecef_cov = predicted_cov.block<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>(STATE_ECEF_ORIENTATION_ERR_START, STATE_ECEF_ORIENTATION_ERR_START);
  MatrixXdr device_from_ecef = euler2rot(orientation_ecef).transpose();
  VectorXd calibrated_orientation_ecef = rot2euler((this->calib_from_device * device_from_ecef).transpose());

  VectorXd acc_calib = this->calib_from_device * predicted_state.segment<STATE_ACCELERATION_LEN>(STATE_ACCELERATION_START);
  MatrixXdr acc_calib_cov = predicted_cov.block<STATE_ACCELERATION_ERR_LEN, STATE_ACCELERATION_ERR_LEN>(STATE_ACCELERATION_ERR_START, STATE_ACCELERATION_ERR_START);
  VectorXd acc_calib_std = rotate_cov(this->calib_from_device, acc_calib_cov).diagonal().array().sqrt();
  VectorXd ang_vel_calib = this->calib_from_device * predicted_state.segment<STATE_ANGULAR_VELOCITY_LEN>(STATE_ANGULAR_VELOCITY_START);

  MatrixXdr vel_angular_cov = predicted_cov.block<STATE_ANGULAR_VELOCITY_ERR_LEN, STATE_ANGULAR_VELOCITY_ERR_LEN>(STATE_ANGULAR_VELOCITY_ERR_START, STATE_ANGULAR_VELOCITY_ERR_START);
  VectorXd ang_vel_calib_std = rotate_cov(this->calib_from_device, vel_angular_cov).diagonal().array().sqrt();

  VectorXd vel_device = device_from_ecef * vel_ecef;
  VectorXd device_from_ecef_eul = quat2euler(vector2quat(predicted_state.segment<STATE_ECEF_ORIENTATION_LEN>(STATE_ECEF_ORIENTATION_START))).transpose();
  MatrixXdr condensed_cov(STATE_ECEF_ORIENTATION_ERR_LEN + STATE_ECEF_VELOCITY_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN + STATE_ECEF_VELOCITY_ERR_LEN);
  condensed_cov.topLeftCorner<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>() =
    predicted_cov.block<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>(STATE_ECEF_ORIENTATION_ERR_START, STATE_ECEF_ORIENTATION_ERR_START);
  condensed_cov.topRightCorner<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_VELOCITY_ERR_LEN>() =
    predicted_cov.block<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_VELOCITY_ERR_LEN>(STATE_ECEF_ORIENTATION_ERR_START, STATE_ECEF_VELOCITY_ERR_START);
  condensed_cov.bottomRightCorner<STATE_ECEF_VELOCITY_ERR_LEN, STATE_ECEF_VELOCITY_ERR_LEN>() =
    predicted_cov.block<STATE_ECEF_VELOCITY_ERR_LEN, STATE_ECEF_VELOCITY_ERR_LEN>(STATE_ECEF_VELOCITY_ERR_START, STATE_ECEF_VELOCITY_ERR_START);
  condensed_cov.bottomLeftCorner<STATE_ECEF_VELOCITY_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>() =
    predicted_cov.block<STATE_ECEF_VELOCITY_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>(STATE_ECEF_VELOCITY_ERR_START, STATE_ECEF_ORIENTATION_ERR_START);
  VectorXd H_input(device_from_ecef_eul.size() + vel_ecef.size());
  H_input << device_from_ecef_eul, vel_ecef;
  MatrixXdr HH = this->kf->H(H_input);
  MatrixXdr vel_device_cov = (HH * condensed_cov) * HH.transpose();
  VectorXd vel_device_std = vel_device_cov.diagonal().array().sqrt();

  VectorXd vel_calib = this->calib_from_device * vel_device;
  VectorXd vel_calib_std = rotate_cov(this->calib_from_device, vel_device_cov).diagonal().array().sqrt();

  VectorXd orientation_ned = ned_euler_from_ecef(fix_ecef_ecef, orientation_ecef);
  VectorXd orientation_ned_std = rotate_cov(this->converter->ecef2ned_matrix, orientation_ecef_cov).diagonal().array().sqrt();
  VectorXd calibrated_orientation_ned = ned_euler_from_ecef(fix_ecef_ecef, calibrated_orientation_ecef);
  VectorXd nextfix_ecef = fix_ecef + vel_ecef;
  VectorXd ned_vel = this->converter->ecef2ned((ECEF) { .x = nextfix_ecef(0), .y = nextfix_ecef(1), .z = nextfix_ecef(2) }).to_vector() - converter->ecef2ned(fix_ecef_ecef).to_vector();

  VectorXd accDevice = predicted_state.segment<STATE_ACCELERATION_LEN>(STATE_ACCELERATION_START);
  VectorXd accDeviceErr = predicted_std.segment<STATE_ACCELERATION_ERR_LEN>(STATE_ACCELERATION_ERR_START);

  VectorXd angVelocityDevice = predicted_state.segment<STATE_ANGULAR_VELOCITY_LEN>(STATE_ANGULAR_VELOCITY_START);
  VectorXd angVelocityDeviceErr = predicted_std.segment<STATE_ANGULAR_VELOCITY_ERR_LEN>(STATE_ANGULAR_VELOCITY_ERR_START);

  Vector3d nans = Vector3d(NAN, NAN, NAN);

  // TOP (B-38, B-39): the position is valid with a recent good fix, not with gps mode, which stayed on (and the
  // dead-reckoned position valid) for as long as its std took to pass 50 m without GPS, through a reset too.
  // (B-43) The orientation also needs to be known: the calibrated frame is the device's turned by the extrinsics, so
  // the device's stds stand for it
  bool orientation_ok = gps_ok && orientation_ned_std.allFinite() && orientation_ned_std.maxCoeff() < ORIENTATION_VALID_STD;
  bool as_the_car = !(this->kf->get_filter_time() - this->car_state_time < CAR_STATE_MAX_AGE) ||
                    std::abs(vel_device.norm() - this->car_speed) < std::max(VALID_VEL_CAR_DIFF, VALID_VEL_CAR_DIFF_SHARE * this->car_speed);
  bool velocity_ok = vel_device_std.allFinite() && vel_device_std.norm() < VALID_VEL_STD && as_the_car;
  // TOP: which way the car goes, once it's known which way it faces: from a stop after a reset the speed was right and the way 90 deg off
  // for 2.5 s, the yaw's std still over 0.1 (00000007). Nor while the GPS has it going another way: after a first fix at 4 m/s the filter
  // was sure of the opposite one for 2.5 s, until it was fast enough for the bearing to reset it (00000006)
  bool way_ok = as_the_car && orientation_ok && this->gps_way_ok;  // only with GPS, orientation_ok
  // write measurements to msg
  init_measurement(fix.initPositionGeodetic(), fix_pos_geo_vec, nans, gps_ok);
  init_measurement(fix.initPositionECEF(), fix_ecef, fix_ecef_std, gps_ok);
  init_measurement(fix.initVelocityECEF(), vel_ecef, vel_ecef_std, way_ok);
  init_measurement(fix.initVelocityNED(), ned_vel, nans, way_ok);
  init_measurement(fix.initVelocityDevice(), vel_device, vel_device_std, velocity_ok);
  init_measurement(fix.initAccelerationDevice(), accDevice, accDeviceErr, true);
  init_measurement(fix.initOrientationECEF(), orientation_ecef, orientation_ecef_std, orientation_ok);
  init_measurement(fix.initCalibratedOrientationECEF(), calibrated_orientation_ecef, orientation_ecef_std, this->calibrated && orientation_ok);
  init_measurement(fix.initOrientationNED(), orientation_ned, orientation_ned_std, orientation_ok);
  init_measurement(fix.initCalibratedOrientationNED(), calibrated_orientation_ned, orientation_ned_std, this->calibrated && orientation_ok);
  init_measurement(fix.initAngularVelocityDevice(), angVelocityDevice, angVelocityDeviceErr, true);
  init_measurement(fix.initVelocityCalibrated(), vel_calib, vel_calib_std, this->calibrated && velocity_ok);  // the same speed, turned
  init_measurement(fix.initAngularVelocityCalibrated(), ang_vel_calib, ang_vel_calib_std, this->calibrated);
  init_measurement(fix.initAccelerationCalibrated(), acc_calib, acc_calib_std, this->calibrated);
  if (DEBUG) {
    init_measurement(fix.initFilterState(), predicted_state, predicted_std, true);
  }

  double old_mean = 0.0, new_mean = 0.0;
  int i = 0;
  for (double x : this->posenet_stds) {
    if (i < POSENET_STD_HIST_HALF) {
      old_mean += x;
    } else {
      new_mean += x;
    }
    i++;
  }
  old_mean /= POSENET_STD_HIST_HALF;
  new_mean /= POSENET_STD_HIST_HALF;
  // experimentally found these values, no false positives in 20k minutes of driving
  bool std_spike = (new_mean / old_mean > 4.0 && new_mean > 7.0);

  fix.setPosenetOK(!(std_spike && this->car_speed > 5.0));
  fix.setDeviceStable(!this->device_fell);
  fix.setExcessiveResets(this->reset_tracker > MAX_RESET_TRACKER);
  fix.setTimeToFirstFix(std::isnan(this->ttff) ? -1. : this->ttff);
  this->device_fell = false;

  //fix.setGpsWeek(this->time.week);
  //fix.setGpsTimeOfWeek(this->time.tow);
  fix.setUnixTimestampMillis(this->unix_timestamp_millis);

  double time_since_reset = this->kf->get_filter_time() - this->last_reset_time;
  fix.setTimeSinceReset(time_since_reset);
  // TOP (B-38, B-39): a position only with a recent good fix, not a dead-reckoned one or the initial state's
  bool position_ok = gps_ok && fix_ecef_std.norm() < VALID_POS_STD && time_since_reset > VALID_TIME_SINCE_RESET;
  if (position_ok && this->calibrated) {
    fix.setStatus(cereal::LiveLocationKalman::Status::VALID);
  } else if (position_ok) {
    fix.setStatus(cereal::LiveLocationKalman::Status::UNCALIBRATED);
  } else {
    fix.setStatus(cereal::LiveLocationKalman::Status::UNINITIALIZED);
  }
}

VectorXd Localizer::get_position_geodetic() {
  VectorXd fix_ecef = this->kf->get_x().segment<STATE_ECEF_POS_LEN>(STATE_ECEF_POS_START);
  ECEF fix_ecef_ecef = { .x = fix_ecef(0), .y = fix_ecef(1), .z = fix_ecef(2) };
  Geodetic fix_pos_geo = ecef2geodetic(fix_ecef_ecef);
  return Vector3d(fix_pos_geo.lat, fix_pos_geo.lon, fix_pos_geo.alt);
}

VectorXd Localizer::get_state() {
  return this->kf->get_x();
}

VectorXd Localizer::get_stdev() {
  return this->kf->get_P().diagonal().array().sqrt();
}

bool Localizer::are_inputs_ok() {
  return this->inputs_below_limit(CRITICAL_INPUT_SERVICES);
}

bool Localizer::are_sensors_ok() {
  return this->inputs_below_limit({"accelerometer", "gyroscope"});
}

void Localizer::input_invalid(const std::string &service) {
  this->observation_values_invalid[service] += 1.0;
}

void Localizer::input_valid(const std::string &service) {
  this->observation_values_invalid[service] *= this->input_invalid_decay.at(service);
}

void Localizer::handle_sensor(double current_time, const cereal::SensorEventData::Reader& log) {
  // TODO does not yet account for double sensor readings in the log

  // Ignore empty readings (e.g. in case the magnetometer had no data ready)
  if (log.getTimestamp() == 0) {
    return;
  }

  double sensor_time = 1e-9 * log.getTimestamp();
  const std::string service = log.which() == cereal::SensorEventData::ACCELERATION ? "accelerometer" : "gyroscope";

  // sensor time and log time should be close
  // TOP (B-45): counted for the sensor, as other bad inputs: a flag cleared every loop didn't make sensorsOK false
  // with every reading dropped
  if (std::abs(current_time - sensor_time) > 0.1) {
    LOGE("Sensor reading ignored, sensor timestamp more than 100ms off from log time");
    this->input_invalid(service);
    return;
  } else if (!this->is_timestamp_valid(sensor_time)) {
    this->input_invalid(service);
    return;
  }

  // TODO: handle messages from two IMUs at the same time
  if (log.getSource() == cereal::SensorEventData::SensorSource::BMX055) {
    return;
  }

  // Gyro Uncalibrated
  // sensord no longer fills the android sensor/type ids (deprecated in 0.11.1), go by the union
  if (log.which() == cereal::SensorEventData::GYRO_UNCALIBRATED) {
    auto v = log.getGyroUncalibrated().getV();
    if (v.size() != 3) {  // TOP: indexed below, an out-of-range read ends the process (B-46)
      this->input_invalid("gyroscope");
      return;
    }
    auto meas = Vector3d(-v[2], -v[1], -v[0]);

    VectorXd gyro_bias = this->kf->get_x().segment<STATE_GYRO_BIAS_LEN>(STATE_GYRO_BIAS_START);
    float gyro_camodo_yawrate_err = std::abs((meas[2] - gyro_bias[2]) - this->camodo_yawrate_distribution[0]);
    float gyro_camodo_yawrate_err_threshold = YAWRATE_CROSS_ERR_CHECK_FACTOR * this->camodo_yawrate_distribution[1];
    bool gyro_valid = gyro_camodo_yawrate_err < gyro_camodo_yawrate_err_threshold;

    if ((meas.norm() < ROTATION_SANITY_CHECK) && gyro_valid) {
      this->kf->predict_and_observe(sensor_time, OBSERVATION_PHONE_GYRO, { meas });
      this->input_valid("gyroscope");
    } else {
      this->input_invalid("gyroscope");
    }
  }

  // Accelerometer
  if (log.which() == cereal::SensorEventData::ACCELERATION) {
    auto v = log.getAcceleration().getV();
    if (v.size() != 3) {  // TOP: as the gyro's
      this->input_invalid("accelerometer");
      return;
    }

    // TODO: reduce false positives and re-enable this check
    // check if device fell, estimate 10 for g
    // 40m/s**2 is a good filter for falling detection, no false positives in 20k minutes of driving
    // this->device_fell |= (floatlist2vector(v) - Vector3d(10.0, 0.0, 0.0)).norm() > 40.0;

    auto meas = Vector3d(-v[2], -v[1], -v[0]);
    if (meas.norm() < ACCEL_SANITY_CHECK) {
      this->kf->predict_and_observe(sensor_time, OBSERVATION_PHONE_ACCEL, { meas });
      this->input_valid("accelerometer");
    } else {
      this->input_invalid("accelerometer");
    }
  }
}

void Localizer::input_fake_gps_observations(double current_time) {
  // This is done to make sure that the error estimate of the position does not blow up
  // when the filter is in no-gps mode
  // Steps : first predict -> observe current obs with reasonable STD
  // TOP: at the filter's time if that's later (the IMU's readings are ahead of a GPS message's time): rednose asserts
  // on a negative dt. Reached only after the position's std passed 1500 m, or from the start since B-39's 10 km
  double filter_time = this->kf->get_filter_time();
  if (!std::isnan(filter_time) && filter_time > current_time) {
    current_time = filter_time;
  }
  this->kf->predict(current_time);

  VectorXd current_x = this->kf->get_x();
  VectorXd ecef_pos = current_x.segment<STATE_ECEF_POS_LEN>(STATE_ECEF_POS_START);
  VectorXd ecef_vel = current_x.segment<STATE_ECEF_VELOCITY_LEN>(STATE_ECEF_VELOCITY_START);
  const MatrixXdr &ecef_pos_R = this->kf->get_fake_gps_pos_cov();
  const MatrixXdr &ecef_vel_R = this->kf->get_fake_gps_vel_cov();

  this->kf->predict_and_observe(current_time, OBSERVATION_ECEF_POS, { ecef_pos }, { ecef_pos_R });
  this->kf->predict_and_observe(current_time, OBSERVATION_ECEF_VEL, { ecef_vel }, { ecef_vel_R });
}

void Localizer::handle_gps(double current_time, const cereal::GpsLocationData::Reader& log, const double sensor_time_offset) {
  auto vned = log.getVNED();
  // TOP (B-40): NaN and inf pass every comparison below, and a NaN fix went into the filter (B-39's reset); vNED is
  // indexed (B-46)
  bool gps_finite = vned.size() == 3 && std::isfinite(vned[0]) && std::isfinite(vned[1]) && std::isfinite(vned[2]) &&
                    std::isfinite(log.getLatitude()) && std::isfinite(log.getLongitude()) && std::isfinite(log.getAltitude()) &&
                    std::isfinite(log.getHorizontalAccuracy()) && std::isfinite(log.getVerticalAccuracy()) &&
                    std::isfinite(log.getSpeedAccuracy()) && std::isfinite(log.getBearingDeg()) && std::isfinite(log.getBearingAccuracyDeg());
  bool gps_unreasonable = (Vector2d(log.getHorizontalAccuracy(), log.getVerticalAccuracy()).norm() >= SANE_GPS_UNCERTAINTY);
  bool gps_accuracy_insane = ((log.getVerticalAccuracy() <= 0) || (log.getSpeedAccuracy() <= 0) || (log.getBearingAccuracyDeg() <= 0));
  bool gps_lat_lng_alt_insane = ((std::abs(log.getLatitude()) > 90) || (std::abs(log.getLongitude()) > 180) || (std::abs(log.getAltitude()) > ALTITUDE_SANITY_CHECK));
  bool gps_vel_insane = !gps_finite || (floatlist2vector(vned).norm() > TRANS_SANITY_CHECK);
  // TOP (B-41): a fix sane but this vague (1000 m) made gps mode and gpsOK. qcom's by the VDOP (residual 4)
  bool gps_inaccurate = (this->gnss_source == LocalizerGnssSource::QCOM ? log.getVerticalAccuracy() > GPS_QCOM_VDOP_THRESHOLD
                                                                      : log.getHorizontalAccuracy() > GPS_POS_STD_THRESHOLD) ||
                        (log.getSpeedAccuracy() > GPS_VEL_STD_THRESHOLD);
  bool gps_not_the_car = gps_finite && current_time - this->car_state_time < CAR_STATE_MAX_AGE &&
                         std::abs(Vector2d(vned[0], vned[1]).norm() - this->car_speed) > std::max(GPS_CAR_SPEED_DIFF, GPS_CAR_SPEED_DIFF_SHARE * this->car_speed);

  if (!log.getHasFix() || !gps_finite || gps_unreasonable || gps_accuracy_insane || gps_lat_lng_alt_insane || gps_vel_insane || gps_inaccurate || gps_not_the_car) {
    //this->gps_valid = false;
    this->determine_gps_mode(current_time);
    return;
  }

  double sensor_time = current_time - sensor_time_offset;
  // TOP (B-44): a late message is a fix from before the filter's time: compared with where the car is now it reset
  // the filter back there, and it set the time of the last fix back
  if (!this->is_timestamp_valid(sensor_time) || sensor_time <= this->last_gps_msg) {
    return;
  }

  // Process message
  Geodetic geodetic = { log.getLatitude(), log.getLongitude(), log.getAltitude() };
  LocalCoord gps_coord(geodetic);

  VectorXd ecef_pos = gps_coord.ned2ecef({ 0.0, 0.0, 0.0 }).to_vector();
  VectorXd ecef_vel = gps_coord.ned2ecef({ vned[0], vned[1], vned[2] }).to_vector() - ecef_pos;
  float ecef_pos_std = std::sqrt(this->gps_variance_factor * std::pow(log.getHorizontalAccuracy(), 2) + this->gps_vertical_variance_factor * std::pow(log.getVerticalAccuracy(), 2));
  MatrixXdr ecef_pos_R = Vector3d::Constant(std::pow(this->gps_std_factor * ecef_pos_std, 2)).asDiagonal();
  MatrixXdr ecef_vel_R = Vector3d::Constant(std::pow(this->gps_std_factor * log.getSpeedAccuracy(), 2)).asDiagonal();

  VectorXd current_x = this->kf->get_x();
  double gps_est_error = (ecef_pos - current_x.segment<STATE_ECEF_POS_LEN>(STATE_ECEF_POS_START)).norm();

  VectorXd orientation_ecef = quat2euler(vector2quat(current_x.segment<STATE_ECEF_ORIENTATION_LEN>(STATE_ECEF_ORIENTATION_START)));
  VectorXd orientation_ned = ned_euler_from_ecef({ ecef_pos(0), ecef_pos(1), ecef_pos(2) }, orientation_ecef);
  VectorXd orientation_ned_gps = Vector3d(0.0, 0.0, DEG2RAD(log.getBearingDeg()));
  VectorXd orientation_error = (orientation_ned - orientation_ned_gps).array() - M_PI;
  for (int i = 0; i < orientation_error.size(); i++) {
    orientation_error(i) = std::fmod(orientation_error(i), 2.0 * M_PI);
    if (orientation_error(i) < 0.0) {
      orientation_error(i) += 2.0 * M_PI;
    }
    orientation_error(i) -= M_PI;
  }
  // TOP (B-41, B-43): the GPS bearing is where the car goes, the heading where it points: the same only moving
  // forward, at speed, with an accurate bearing. Parked, it's any (u-blox keeps the last one), and reversing it's
  // the opposite: a reset then keeps the filter's heading, level, and its 1 rad of uncertainty says it's unknown
  double gps_speed = Vector2d(vned[0], vned[1]).norm();
  bool bearing_usable = gps_speed > GPS_BEARING_MIN_SPEED && log.getBearingAccuracyDeg() < GPS_BEARING_STD_THRESHOLD &&
                        this->moving_forward(current_time);
  VectorXd orientation_ned_reset = bearing_usable ? orientation_ned_gps : VectorXd(Vector3d(0.0, 0.0, orientation_ned(2)));
  VectorXd reset_pose_ecef_quat = quat2vector(euler2quat(ecef_euler_from_ned({ ecef_pos(0), ecef_pos(1), ecef_pos(2) }, orientation_ned_reset)));

  // TOP (B-41): a fix far from the filter (a jump: multipath, a parallel road) is left out, unless GPS_CONSISTENT_CNT
  // agreeing ones come in a row, when it's the filter that's off. It used to reset at 100 m on any one fix. Far is
  // beyond 4 sigmas of the filter's and the fix's std (R, 10x the accuracy for u-blox: ~100 m at hAcc/vAcc 1 m, ~310 m
  // at the usual 2.2/3.9 m), or (residual 2) beyond 100 m with an accurate fix: within the gate but not the 100 m,
  // a 150 m jump was taken in, and a filter 100-310 m off was never reset, the R taking minutes to bring it back.
  // Agreeing is with the GPS's own track. It was with the last one's offset from the filter, which never stays when it's
  // the filter that's off: started with its heading 150 deg wrong (bad GPS at the start, 3.5 m/s at the most) it went the
  // other way, twice the car's speed further from every fix, and all were left out until the car stopped again: no
  // position, no road and no speed limit, the GPS right to 1 deg (C3X log)
  MatrixXdr pos_P = this->kf->get_P().block<STATE_ECEF_POS_ERR_LEN, STATE_ECEF_POS_ERR_LEN>(STATE_ECEF_POS_ERR_START, STATE_ECEF_POS_ERR_START);
  double pos_sigma = std::sqrt(pos_P.trace() + ecef_pos_R.trace());
  bool off = gps_est_error > GPS_POS_ERROR_RESET_THRESHOLD && log.getHorizontalAccuracy() < GPS_POS_STD_RESET_THRESHOLD;
  bool far = off || gps_est_error > GPS_POS_GATE_SIGMAS * pos_sigma;
  if (this->gps_mode && far) {
    double dt = sensor_time - this->gps_far_time;
    if (this->gps_far_count > 0 && dt <= 0.0) {
      return;  // that one again, or one from before it: it would agree with itself (last_gps_msg is only a taken fix's)
    }
    Vector3d expected_pos = this->gps_far_pos + (this->gps_far_vel + ecef_vel) / 2.0 * dt;
    bool agrees = this->gps_far_count > 0 && dt < GPS_CONSISTENT_MAX_GAP && (ecef_pos - expected_pos).norm() < GPS_CONSISTENT_DIST;
    this->gps_far_count = agrees ? this->gps_far_count + 1 : 1;
    this->gps_far_pos = ecef_pos;
    this->gps_far_vel = ecef_vel;
    this->gps_far_time = sensor_time;
    if (!agrees) {
      return;  // a lone jump: not taken, its bearing not counted either (residual 1)
    }
  } else {
    this->gps_far_count = 0;
  }

  // and (B-43) a heading still unknown (since a reset while parked) is taken from the GPS once it can be: kept until
  // it's 1 rad off, it took the filter tens of seconds to turn the rest of the way, sure of itself all the same
  MatrixXdr orientation_P = this->kf->get_P().block<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>(STATE_ECEF_ORIENTATION_ERR_START, STATE_ECEF_ORIENTATION_ERR_START);
  double yaw_std = std::sqrt(rotate_cov(gps_coord.ecef2ned_matrix, orientation_P)(2, 2));
  bool orientation_off = bearing_usable && (orientation_error.norm() > GPS_ORIENTATION_ERROR_RESET_THRESHOLD || !(yaw_std < HEADING_UNKNOWN_STD));
  if (this->gps_mode && orientation_off) {
    double yaw_change = std::remainder(orientation_error(2) - this->gps_orientation_error, 2.0 * M_PI);
    bool agrees = this->gps_orientation_off_count > 0 && sensor_time - this->gps_orientation_time < GPS_CONSISTENT_MAX_GAP &&
                  std::abs(yaw_change) < GPS_ORIENTATION_CONSISTENT;
    this->gps_orientation_off_count = agrees ? this->gps_orientation_off_count + 1 : 1;
    this->gps_orientation_error = orientation_error(2);
    this->gps_orientation_time = sensor_time;
  } else {
    this->gps_orientation_off_count = 0;
  }
  // one that agrees, but not GPS_CONSISTENT_CNT yet: its bearing counts (a wrong heading is what takes the filter far)
  if (this->gps_mode && far && this->gps_far_count < GPS_CONSISTENT_CNT && this->gps_orientation_off_count < GPS_CONSISTENT_CNT) {
    return;
  }

  // TOP: whether the filter had the car going the GPS's way: if not, which one's right isn't known. One reset now has the GPS's speed, but
  // where it goes from there the next fix says
  Vector2d gps_way(vned[0], vned[1]);
  Vector2d way = (gps_coord.ecef2ned_matrix * current_x.segment<STATE_ECEF_VELOCITY_LEN>(STATE_ECEF_VELOCITY_START)).head<2>();
  bool another_way = std::min(gps_way.norm(), way.norm()) > GPS_WAY_MIN_SPEED && way.dot(gps_way) < GPS_WAY_COS * way.norm() * gps_way.norm();
  this->gps_way_ok = this->gps_mode && !off && this->gps_orientation_off_count < GPS_CONSISTENT_CNT && !another_way;

  if (!this->gps_mode) {
    // TOP (B-39): the first fix (after the start, losing GPS or a reset) puts the filter where it is
    LOGW("Locationd: first good fix, kalman reset to it");
    this->reset_kalman(NAN, reset_pose_ecef_quat, ecef_pos, ecef_vel, ecef_pos_R, ecef_vel_R);
    this->gps_far_count = this->gps_orientation_off_count = 0;
  } else if (this->gps_orientation_off_count >= GPS_CONSISTENT_CNT) {
    LOGE("Locationd vs ubloxLocation orientation difference too large, kalman reset");
    this->reset_kalman(NAN, reset_pose_ecef_quat, ecef_pos, ecef_vel, ecef_pos_R, ecef_vel_R);
    this->kf->predict_and_observe(sensor_time, OBSERVATION_ECEF_ORIENTATION_FROM_GPS, { reset_pose_ecef_quat });
    this->gps_far_count = this->gps_orientation_off_count = 0;
  } else if (off) {
    LOGE("Locationd vs ubloxLocation position difference too large, kalman reset");
    this->reset_kalman(NAN, reset_pose_ecef_quat, ecef_pos, ecef_vel, ecef_pos_R, ecef_vel_R);
    this->gps_far_count = 0;
  }

  this->gps_mode = true;
  this->converter = std::make_unique<LocalCoord>(geodetic);
  this->unix_timestamp_millis = log.getUnixTimestampMillis();
  this->last_gps_msg = sensor_time;
  this->last_gps_log_time = current_time;
  this->kf->predict_and_observe(sensor_time, OBSERVATION_ECEF_POS, { ecef_pos }, { ecef_pos_R });
  this->kf->predict_and_observe(sensor_time, OBSERVATION_ECEF_VEL, { ecef_vel }, { ecef_vel_R });
}

void Localizer::handle_car_state(double current_time, const cereal::CarState::Reader& log) {
  // TOP (B-44): a late one would observe an old standstill at the filter's time
  if (!this->is_timestamp_valid(current_time)) {
    return;
  }
  this->car_speed = std::abs(log.getVEgo());
  auto gear = log.getGearShifter();
  this->gear_direction = gear == cereal::CarState::GearShifter::REVERSE ? -1 :
                         (gear == cereal::CarState::GearShifter::UNKNOWN || gear == cereal::CarState::GearShifter::PARK ||
                          gear == cereal::CarState::GearShifter::NEUTRAL) ? 0 : 1;
  this->car_state_time = current_time;
  this->standstill = log.getStandstill();
  if (this->standstill) {
    this->kf->predict_and_observe(current_time, OBSERVATION_NO_ROT, { Vector3d(0.0, 0.0, 0.0) });
    this->kf->predict_and_observe(current_time, OBSERVATION_NO_ACCEL, { Vector3d(0.0, 0.0, 0.0) });
  }
}

void Localizer::handle_cam_odo(double current_time, const cereal::CameraOdometry::Reader& log) {
  // TOP: 3x3 times a vector of another size is undefined in a release build of Eigen, and the stds are indexed (B-46)
  if (log.getRot().size() != 3 || log.getTrans().size() != 3 || log.getRotStd().size() != 3 || log.getTransStd().size() != 3) {
    this->input_invalid("cameraOdometry");
    return;
  }
  VectorXd rot_device = this->device_from_calib * floatlist2vector(log.getRot());
  VectorXd trans_device = this->device_from_calib * floatlist2vector(log.getTrans());

  // TOP (B-42), as upstream's: the pose is of the frames' time, not modeld's message's. It was ~0.15 s late: 4.5 m
  // behind at 30 m/s, against GPS and the gyro. A message without the frame's time, or one that far, isn't used
  double eof_time = log.getTimestampEof() * 1e-9;
  double pose_time = eof_time - CAM_ODO_POSE_DELAY;
  if (log.getTimestampEof() == 0 || std::abs(current_time - eof_time) > CAM_ODO_MAX_AGE || !this->is_timestamp_valid(pose_time)) {
    this->input_invalid("cameraOdometry");
    return;
  }

  if ((rot_device.norm() > ROTATION_SANITY_CHECK) || (trans_device.norm() > TRANS_SANITY_CHECK)) {
    this->input_invalid("cameraOdometry");
    return;
  }

  VectorXd rot_calib_std = floatlist2vector(log.getRotStd());
  VectorXd trans_calib_std = floatlist2vector(log.getTransStd());

  if ((rot_calib_std.minCoeff() <= MIN_STD_SANITY_CHECK) || (trans_calib_std.minCoeff() <= MIN_STD_SANITY_CHECK)) {
    this->input_invalid("cameraOdometry");
    return;
  }

  if ((rot_calib_std.norm() > 10 * ROTATION_SANITY_CHECK) || (trans_calib_std.norm() > 10 * TRANS_SANITY_CHECK)) {
    this->input_invalid("cameraOdometry");
    return;
  }

  this->posenet_stds.pop_front();
  this->posenet_stds.push_back(trans_calib_std[0]);
  this->camodo_forward_speed = trans_device(0);
  this->camodo_time = current_time;

  // Multiply by 10 to avoid to high certainty in kalman filter because of temporally correlated noise
  trans_calib_std *= 10.0;
  rot_calib_std *= 10.0;
  MatrixXdr rot_device_cov = rotate_std(this->device_from_calib, rot_calib_std).array().square().matrix().asDiagonal();
  MatrixXdr trans_device_cov = rotate_std(this->device_from_calib, trans_calib_std).array().square().matrix().asDiagonal();
  this->kf->predict_and_observe(pose_time, OBSERVATION_CAMERA_ODO_ROTATION,
    { rot_device }, { rot_device_cov });
  this->kf->predict_and_observe(pose_time, OBSERVATION_CAMERA_ODO_TRANSLATION,
    { trans_device }, { trans_device_cov });
  this->input_valid("cameraOdometry");
  this->camodo_yawrate_distribution = Vector2d(rot_device[2], rotate_std(this->device_from_calib, rot_calib_std)[2]);
}

void Localizer::handle_live_calib(double current_time, const cereal::ExtrinsicsCalibration::Reader& log) {
  if (!this->is_timestamp_valid(current_time)) {
    this->input_invalid("extrinsicsCalibration");
    return;
  }

  // TOP: none is no calibration yet; any other size than 3 would go to euler2rot (B-46)
  if (log.getRpyCalib().size() != 0 && log.getRpyCalib().size() != 3) {
    this->input_invalid("extrinsicsCalibration");
    return;
  }
  if (log.getRpyCalib().size() == 3) {
    auto live_calib = floatlist2vector(log.getRpyCalib());
    if ((live_calib.minCoeff() < -CALIB_RPY_SANITY_CHECK) || (live_calib.maxCoeff() > CALIB_RPY_SANITY_CHECK)) {
      this->input_invalid("extrinsicsCalibration");
      return;
    }

    this->calib = live_calib;
    this->device_from_calib = euler2rot(this->calib);
    this->calib_from_device = this->device_from_calib.transpose();
    this->calibrated = log.getCalStatus() == cereal::ExtrinsicsCalibration::Status::CALIBRATED;
    this->input_valid("extrinsicsCalibration");
  }
}

void Localizer::reset_kalman(double current_time) {
  const VectorXd &init_x = this->kf->get_initial_x();
  const MatrixXdr &init_P = this->kf->get_initial_P();
  this->reset_kalman(current_time, init_x, init_P);
  // TOP (B-39): back to the initial state, in the Atlantic: no fix since. Gps mode and the last fix's time stayed,
  // and 1 s later the position was valid there
  this->gps_mode = false;
  this->last_gps_msg = 0;
  this->last_gps_log_time = 0;
}

void Localizer::finite_check(double current_time) {
  // TOP: both the state and its covariance have to be finite; with `or`, a NaN state next to a finite covariance was
  // never reset and went out to mapd (old upstream locationd had the same)
  bool all_finite = this->kf->get_x().array().isFinite().all() && this->kf->get_P().array().isFinite().all();
  if (!all_finite) {
    LOGE("Non-finite values detected, kalman reset");
    this->reset_kalman(current_time);
  }
}

void Localizer::time_check(double current_time) {
  if (std::isnan(this->last_reset_time)) {
    this->last_reset_time = current_time;
  }
  if (std::isnan(this->first_valid_log_time)) {
    this->first_valid_log_time = current_time;
  }
  double filter_time = this->kf->get_filter_time();
  bool big_time_gap = !std::isnan(filter_time) && (current_time - filter_time > 10);
  if (big_time_gap) {
    LOGE("Time gap of over 10s detected, kalman reset");
    this->reset_kalman(current_time);
  }
}

void Localizer::update_reset_tracker(double current_time) {
  // reset tracker is tuned to trigger when over 1reset/10s over 2min period
  if (this->is_gps_ok(current_time)) {
    this->reset_tracker *= RESET_TRACKER_DECAY;
  } else {
    this->reset_tracker = 0.0;
  }
}

void Localizer::reset_kalman(double current_time, const VectorXd &init_orient, const VectorXd &init_pos, const VectorXd &init_vel, const MatrixXdr &init_pos_R, const MatrixXdr &init_vel_R) {
  // too nonlinear to init on completely wrong
  VectorXd current_x = this->kf->get_x();
  MatrixXdr current_P = this->kf->get_P();
  MatrixXdr init_P = this->kf->get_initial_P();
  const MatrixXdr &reset_orientation_P = this->kf->get_reset_orientation_P();
  int non_ecef_state_err_len = init_P.rows() - (STATE_ECEF_POS_ERR_LEN + STATE_ECEF_ORIENTATION_ERR_LEN + STATE_ECEF_VELOCITY_ERR_LEN);

  current_x.segment<STATE_ECEF_ORIENTATION_LEN>(STATE_ECEF_ORIENTATION_START) = init_orient;
  current_x.segment<STATE_ECEF_VELOCITY_LEN>(STATE_ECEF_VELOCITY_START) = init_vel;
  current_x.segment<STATE_ECEF_POS_LEN>(STATE_ECEF_POS_START) = init_pos;

  init_P.block<STATE_ECEF_POS_ERR_LEN, STATE_ECEF_POS_ERR_LEN>(STATE_ECEF_POS_ERR_START, STATE_ECEF_POS_ERR_START).diagonal() = init_pos_R.diagonal();
  init_P.block<STATE_ECEF_ORIENTATION_ERR_LEN, STATE_ECEF_ORIENTATION_ERR_LEN>(STATE_ECEF_ORIENTATION_ERR_START, STATE_ECEF_ORIENTATION_ERR_START).diagonal() = reset_orientation_P.diagonal();
  init_P.block<STATE_ECEF_VELOCITY_ERR_LEN, STATE_ECEF_VELOCITY_ERR_LEN>(STATE_ECEF_VELOCITY_ERR_START, STATE_ECEF_VELOCITY_ERR_START).diagonal() = init_vel_R.diagonal();
  init_P.block(STATE_ANGULAR_VELOCITY_ERR_START, STATE_ANGULAR_VELOCITY_ERR_START, non_ecef_state_err_len, non_ecef_state_err_len).diagonal() = current_P.block(STATE_ANGULAR_VELOCITY_ERR_START,
    STATE_ANGULAR_VELOCITY_ERR_START, non_ecef_state_err_len, non_ecef_state_err_len).diagonal();

  this->reset_kalman(current_time, current_x, init_P);
}

void Localizer::reset_kalman(double current_time, const VectorXd &init_x, const MatrixXdr &init_P) {
  this->kf->init_state(init_x, init_P, current_time);
  this->last_reset_time = current_time;
  this->reset_tracker += 1.0;
}

void Localizer::handle_msg_bytes(const char *data, const size_t size) {
  AlignedBuffer aligned_buf;

  capnp::FlatArrayMessageReader cmsg(aligned_buf.align(data, size));
  cereal::Event::Reader event = cmsg.getRoot<cereal::Event>();

  this->handle_msg(event);
}

void Localizer::handle_msg(const cereal::Event::Reader& log) {
  double t = log.getLogMonoTime() * 1e-9;
  this->time_check(t);
  if (log.isAccelerometer()) {
    this->handle_sensor(t, log.getAccelerometer());
  } else if (log.isGyroscope()) {
    this->handle_sensor(t, log.getGyroscope());
  } else if (log.isGpsLocation()) {
    this->handle_gps(t, log.getGpsLocation(), GPS_QUECTEL_SENSOR_TIME_OFFSET);
  } else if (log.isGpsLocationExternal()) {
    this->handle_gps(t, log.getGpsLocationExternal(), GPS_UBLOX_SENSOR_TIME_OFFSET);
  } else if (log.isCarState()) {
    this->handle_car_state(t, log.getCarState());
  } else if (log.isCameraOdometry()) {
    this->handle_cam_odo(t, log.getCameraOdometry());
  } else if (log.isExtrinsicsCalibration()) {
    this->handle_live_calib(t, log.getExtrinsicsCalibration());
  }
  this->finite_check(t);  // TOP (B-39): with the time, not NaN for the reset's
  this->update_reset_tracker(t);
}

kj::ArrayPtr<capnp::byte> Localizer::get_message_bytes(MessageBuilder& msg_builder, bool inputsOK,
                                                       bool sensorsOK, bool gpsOK, bool msgValid) {
  cereal::Event::Builder evt = msg_builder.initEvent();
  evt.setValid(msgValid);
  cereal::LiveLocationKalman::Builder liveLoc = evt.initLiveLocationKalman();
  this->build_live_location(liveLoc, gpsOK);
  liveLoc.setSensorsOK(sensorsOK);
  liveLoc.setGpsOK(gpsOK);
  liveLoc.setInputsOK(inputsOK);
  return msg_builder.toBytes();
}

bool Localizer::is_gps_ok(double current_time) {
  // TOP (B-38): with a good fix, that recent. Without one yet (last 0), the first 2 s after boot passed. (B-41
  // residual 3) By the messages' time (the cameraOdometry it's sent on): the filter's stops with its inputs (no IMU, no
  // odometry it takes), and gpsOK stayed with it, the GPS gone, until a 10 s gap reset it, forever with no input taken
  double limit = this->gnss_source == LocalizerGnssSource::QCOM ? GPS_OK_TIME_QCOM : GPS_OK_TIME;
  return this->gps_mode && this->last_gps_log_time > 0 && current_time - this->last_gps_log_time < limit;
}

bool Localizer::moving_forward(double current_time) {
  // TOP (B-41): the gear says, while carState comes; one that doesn't report it (UNKNOWN), PARK/NEUTRAL or no
  // carState: the camera odometry, recent and forward at speed. Reversing over 5 m/s used to take the GPS bearing,
  // 180 deg off, for the heading
  if (current_time - this->car_state_time < CAR_STATE_MAX_AGE && this->gear_direction != 0) {
    return this->gear_direction > 0;
  }
  return current_time - this->camodo_time < CAM_ODO_MAX_AGE && this->camodo_forward_speed > GPS_BEARING_MIN_SPEED / 2.0;
}

bool Localizer::inputs_below_limit(const std::vector<std::string> &service_names) {
  for (const std::string &service : service_names) {
    if (this->observation_values_invalid[service] >= this->input_invalid_threshold.at(service)) {
      return false;
    }
  }
  return true;
}

bool Localizer::is_timestamp_valid(double current_time) {
  double filter_time = this->kf->get_filter_time();
  if (!std::isnan(filter_time) && ((filter_time - current_time) > MAX_FILTER_REWIND_TIME)) {
    LOGE("Observation timestamp is older than the max rewind threshold of the filter");
    return false;
  }
  return true;
}

void Localizer::determine_gps_mode(double current_time) {
  // 1. If the pos_std is greater than what's not acceptable and localizer is in gps-mode, reset to no-gps-mode
  // 2. If the pos_std is greater than what's not acceptable and localizer is in no-gps-mode, fake obs
  // 3. If the pos_std is smaller than what's not acceptable, let gps-mode be whatever it is
  VectorXd current_pos_std = this->kf->get_P().block<STATE_ECEF_POS_ERR_LEN, STATE_ECEF_POS_ERR_LEN>(STATE_ECEF_POS_ERR_START, STATE_ECEF_POS_ERR_START).diagonal().array().sqrt();
  if (current_pos_std.norm() > SANE_GPS_UNCERTAINTY){
    if (this->gps_mode){
      this->gps_mode = false;
      this->reset_kalman(current_time);
    } else {
      this->input_fake_gps_observations(current_time);
    }
  }
}

void Localizer::configure_gnss_source(const LocalizerGnssSource &source) {
  this->gnss_source = source;
  if (source == LocalizerGnssSource::UBLOX) {
    this->gps_std_factor = 10.0;
    this->gps_variance_factor = 1.0;
    this->gps_vertical_variance_factor = 1.0;
  } else {
    this->gps_std_factor = 2.0;
    this->gps_variance_factor = 0.0;
    this->gps_vertical_variance_factor = 3.0;
  }
}

int Localizer::locationd_thread() {
  Params params;
  LocalizerGnssSource source;
  const char* gps_location_socket;
  if (params.getBool("UbloxAvailable")) {
    source = LocalizerGnssSource::UBLOX;
    gps_location_socket = "gpsLocationExternal";
  } else {
    source = LocalizerGnssSource::QCOM;
    gps_location_socket = "gpsLocation";
  }

  this->configure_gnss_source(source);
  const std::initializer_list<const char *> service_list = {gps_location_socket, "cameraOdometry", "extrinsicsCalibration",
                                                          "carState", "accelerometer", "gyroscope"};

  SubMaster sm(service_list, {}, {gps_location_socket});
  PubMaster pm({"liveLocationKalman"});

  uint64_t cnt = 0;
  bool filterInitialized = false;

  while (!do_exit) {
    sm.update();
    if (filterInitialized){
      for (const char* service : service_list) {
        if (sm.updated(service) && sm.valid(service)){
          const cereal::Event::Reader log = sm[service];
          this->handle_msg(log);
        }
      }
    } else {
      filterInitialized = sm.allAliveAndValid();
    }

    const char* trigger_msg = "cameraOdometry";
    if (sm.updated(trigger_msg)) {
      // TOP (B-45): alive too (the GPS isn't checked for it), and the sensors' readings used
      bool inputsOK = sm.allAliveAndValid() && this->are_inputs_ok();
      bool gpsOK = this->is_gps_ok(sm[trigger_msg].getLogMonoTime() * 1e-9);
      bool sensorsOK = sm.allAliveAndValid({"accelerometer", "gyroscope"}) && this->are_sensors_ok();

      // Log time to first fix
      if (gpsOK && std::isnan(this->ttff) && !std::isnan(this->first_valid_log_time)) {
        this->ttff = std::max(1e-3, (sm[trigger_msg].getLogMonoTime() * 1e-9) - this->first_valid_log_time);
      }

      MessageBuilder msg_builder;
      kj::ArrayPtr<capnp::byte> bytes = this->get_message_bytes(msg_builder, inputsOK, sensorsOK, gpsOK, filterInitialized);
      pm.send("liveLocationKalman", bytes.begin(), bytes.size());

      if (cnt % 1200 == 0 && gpsOK) {  // once a minute
        VectorXd posGeo = this->get_position_geodetic();
        std::string lastGPSPosJSON = util::string_format(
          "{\"latitude\": %.15f, \"longitude\": %.15f, \"altitude\": %.15f}", posGeo(0), posGeo(1), posGeo(2));
        params.putNonBlocking("LastGPSPositionLLK", lastGPSPosJSON);
      }
      cnt++;
    }
  }
  return 0;
}

int main() {
  util::set_realtime_priority(5);

  Localizer localizer;
  return localizer.locationd_thread();
}
