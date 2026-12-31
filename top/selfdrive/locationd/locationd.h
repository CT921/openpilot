#pragma once

#include <eigen3/Eigen/Dense>
#include <deque>
#include <fstream>
#include <memory>
#include <map>
#include <string>

#include "cereal/messaging/messaging.h"
#include "top/common/transformations/coordinates.hpp"
#include "top/common/transformations/orientation.hpp"
#include "common/params.h"
#include "common/swaglog.h"
#include "common/timing.h"
#include "common/util.h"

#define VISION_DECIMATION 2
#define SENSOR_DECIMATION 10
#include "top/selfdrive/locationd/models/live_kf.h"

#define POSENET_STD_HIST_HALF 20

enum LocalizerGnssSource {
  UBLOX, QCOM
};

class Localizer {
public:
  Localizer(LocalizerGnssSource gnss_source = LocalizerGnssSource::UBLOX);

  int locationd_thread();

  void reset_kalman(double current_time = NAN);
  void reset_kalman(double current_time, const Eigen::VectorXd &init_orient, const Eigen::VectorXd &init_pos, const Eigen::VectorXd &init_vel, const MatrixXdr &init_pos_R, const MatrixXdr &init_vel_R);
  void reset_kalman(double current_time, const Eigen::VectorXd &init_x, const MatrixXdr &init_P);
  void finite_check(double current_time = NAN);
  void time_check(double current_time = NAN);
  void update_reset_tracker(double current_time);
  bool is_gps_ok(double current_time);
  bool moving_forward(double current_time);
  bool inputs_below_limit(const std::vector<std::string> &service_names);
  bool is_timestamp_valid(double current_time);
  void determine_gps_mode(double current_time);
  bool are_inputs_ok();
  bool are_sensors_ok();
  void input_invalid(const std::string &service);
  void input_valid(const std::string &service);

  kj::ArrayPtr<capnp::byte> get_message_bytes(MessageBuilder& msg_builder,
    bool inputsOK, bool sensorsOK, bool gpsOK, bool msgValid);
  void build_live_location(cereal::LiveLocationKalman::Builder& fix, bool gps_ok);

  Eigen::VectorXd get_position_geodetic();
  Eigen::VectorXd get_state();
  Eigen::VectorXd get_stdev();

  void handle_msg_bytes(const char *data, const size_t size);
  void handle_msg(const cereal::Event::Reader& log);
  void handle_sensor(double current_time, const cereal::SensorEventData::Reader& log);
  void handle_gps(double current_time, const cereal::GpsLocationData::Reader& log, const double sensor_time_offset);
  void handle_car_state(double current_time, const cereal::CarState::Reader& log);
  void handle_cam_odo(double current_time, const cereal::CameraOdometry::Reader& log);
  void handle_live_calib(double current_time, const cereal::ExtrinsicsCalibration::Reader& log);

  void input_fake_gps_observations(double current_time);

private:
  std::unique_ptr<LiveKalman> kf;

  Eigen::VectorXd calib;
  MatrixXdr device_from_calib;
  MatrixXdr calib_from_device;
  bool calibrated = false;

  double car_speed = 0.0;
  double last_reset_time = NAN;
  std::deque<double> posenet_stds;

  std::unique_ptr<LocalCoord> converter;

  int64_t unix_timestamp_millis = 0;
  double reset_tracker = 0.0;
  bool device_fell = false;
  bool gps_mode = false;
  double first_valid_log_time = NAN;
  double ttff = NAN;
  double last_gps_msg = 0;
  double last_gps_log_time = 0;  // the last good fix's message
  LocalizerGnssSource gnss_source;
  std::map<std::string, double> observation_values_invalid;
  std::map<std::string, double> input_invalid_threshold;
  std::map<std::string, double> input_invalid_decay;
  bool standstill = true;
  int gear_direction = 0;  // 1 forward, -1 reverse, 0 not known (carState's gear)
  double car_state_time = -1e9;
  double camodo_forward_speed = 0.0;
  double camodo_time = -1e9;
  int gps_far_count = 0;
  Eigen::Vector3d gps_far_pos = Eigen::Vector3d::Zero();
  Eigen::Vector3d gps_far_vel = Eigen::Vector3d::Zero();
  double gps_far_time = 0.0;
  int gps_orientation_off_count = 0;
  double gps_orientation_error = 0.0;
  double gps_orientation_time = 0.0;
  bool gps_way_ok = false;  // the last good fix has the car going the filter's way
  float gps_std_factor;
  float gps_variance_factor;
  float gps_vertical_variance_factor;
  Eigen::VectorXd camodo_yawrate_distribution = Eigen::Vector2d(0.0, 10.0); // mean, std

  void configure_gnss_source(const LocalizerGnssSource &source);
};
