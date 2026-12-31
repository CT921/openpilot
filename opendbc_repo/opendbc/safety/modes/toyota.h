#ifndef SAFETY_MODES_TOYOTA_H
#define SAFETY_MODES_TOYOTA_H

#include "opendbc/safety/declarations.h"

// Stock longitudinal
#define TOYOTA_BASE_TX_MSGS \
  {0x191, 0, 8, .check_relay = true}, {0x412, 0, 8, .check_relay = true}, {0x1D2, 0, 8, .check_relay = false}, {0x750, 0, 8, .check_relay = false}, /* TOP: white list 0x750 for Enhanced Diagnostic Request */  \

#define TOYOTA_COMMON_TX_MSGS \
  TOYOTA_BASE_TX_MSGS \
  {0x2E4, 0, 5, .check_relay = true}, \
  {0x343, 0, 8, .check_relay = false},  /* ACC cancel cmd */  \

#define TOYOTA_COMMON_SECOC_TX_MSGS \
  TOYOTA_BASE_TX_MSGS \
  {0x2E4, 0, 8, .check_relay = true}, {0x131, 0, 8, .check_relay = true}, \
  {0x343, 0, 8, .check_relay = false},  /* ACC cancel cmd */ \

#define TOYOTA_COMMON_LONG_TX_MSGS \
  TOYOTA_COMMON_TX_MSGS \
  /* DSU bus 0 */ \
  {0x283, 0, 7, .check_relay = false}, {0x2E6, 0, 8, .check_relay = false}, {0x2E7, 0, 8, .check_relay = false}, {0x33E, 0, 7, .check_relay = false}, \
  {0x344, 0, 8, .check_relay = false}, {0x365, 0, 7, .check_relay = false}, {0x366, 0, 7, .check_relay = false}, {0x4CB, 0, 8, .check_relay = false}, \
  /* DSU bus 1 */ \
  {0x128, 1, 6, .check_relay = false}, {0x141, 1, 4, .check_relay = false}, {0x160, 1, 8, .check_relay = false}, {0x161, 1, 7, .check_relay = false}, \
  {0x470, 1, 4, .check_relay = false}, \
  /* PCS_HUD */                        \
  {0x411, 0, 8, .check_relay = false}, \
  /* radar diagnostic address */       \
  {0x750, 0, 8, .check_relay = false}, \
  /* ACC */                            \
  {0x343, 0, 8, .check_relay = true},  \

#define TOYOTA_COMMON_SECOC_LONG_TX_MSGS \
  TOYOTA_COMMON_SECOC_TX_MSGS \
  {0x343, 0, 8, .check_relay = true}, \
  {0x183, 0, 8, .check_relay = true},  /* ACC_CONTROL_2 */ \

// TOP: smartDSU, the DSU stays on the bus and keeps sending 0x343, so no relay check on it
#define TOYOTA_COMMON_LONG_TX_MSGS_SDSU \
  TOYOTA_COMMON_TX_MSGS \
  /* DSU bus 0 */ \
  {0x283, 0, 7, .check_relay = false}, {0x2E6, 0, 8, .check_relay = false}, {0x2E7, 0, 8, .check_relay = false}, {0x33E, 0, 7, .check_relay = false}, \
  {0x344, 0, 8, .check_relay = false}, {0x365, 0, 7, .check_relay = false}, {0x366, 0, 7, .check_relay = false}, {0x4CB, 0, 8, .check_relay = false}, \
  /* DSU bus 1 */ \
  {0x128, 1, 6, .check_relay = false}, {0x141, 1, 4, .check_relay = false}, {0x160, 1, 8, .check_relay = false}, {0x161, 1, 7, .check_relay = false}, \
  {0x470, 1, 4, .check_relay = false}, \
  /* PCS_HUD */                        \
  {0x411, 0, 8, .check_relay = false}, \
  /* radar diagnostic address */       \
  {0x750, 0, 8, .check_relay = false}, \
  /* ACC */                            \
  {0x343, 0, 8, .check_relay = false}, \

#define TOYOTA_COMMON_RX_CHECKS(lta)                                                                                                     \
  {.msg = {{ 0xaa, 0, 8, 83U, .ignore_checksum = true, .ignore_counter = true}, { 0 }, { 0 }}},      \
  {.msg = {{0x260, 0, 8, 50U, .ignore_counter = true, .ignore_quality_flag=!(lta)}, { 0 }, { 0 }}},  \

#define TOYOTA_RX_CHECKS(lta)                                                                                                               \
  TOYOTA_COMMON_RX_CHECKS(lta)                                                                                                              \
  {.msg = {{0x1D2, 0, 8, 33U, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},                            \
  {.msg = {{0x226, 0, 8, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true},  { 0 }, { 0 }}},  \

#define TOYOTA_ALT_BRAKE_RX_CHECKS(lta)                                                                                                    \
  TOYOTA_COMMON_RX_CHECKS(lta)                                                                                                             \
  {.msg = {{0x1D2, 0, 8, 33U, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},                           \
  {.msg = {{0x224, 0, 8, 40U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},  \

#define TOYOTA_SECOC_RX_CHECKS                                                                                                             \
  TOYOTA_COMMON_RX_CHECKS(false)                                                                                                           \
  {.msg = {{0x176, 0, 8, 32U, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},                           \
  {.msg = {{0x116, 0, 8, 42U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},  \
  {.msg = {{0x101, 0, 8, 50U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},  \

// TOP: ACC main switch for ALKA (always on lateral)
#define TOYOTA_PCM_CRUISE_2_ADDR_CHECK                                                                        \
  {.msg = {{0x1D3, 0, 8, 33U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},  \

#define TOYOTA_DSU_CRUISE_ADDR_CHECK                                                                         \
  {.msg = {{0x365, 0, 7, 5U, .ignore_checksum = true, .ignore_counter = true, .ignore_quality_flag = true}, { 0 }, { 0 }}},  \

static uint32_t toyota_compute_checksum(const CANPacket_t *msg) {
  uint32_t len = GET_LEN(msg);
  uint8_t checksum = (uint8_t)(msg->addr) + (uint8_t)((unsigned int)(msg->addr) >> 8U) + (uint8_t)(len);
  for (uint32_t i = 0U; (i + 1U) < len; i++) {
    checksum += (uint8_t)msg->data[i];
  }
  return checksum;
}

static uint32_t toyota_get_checksum(const CANPacket_t *msg) {
  uint32_t checksum_byte = GET_LEN(msg) - 1U;
  return (uint8_t)(msg->data[checksum_byte]);
}

static bool toyota_get_quality_flag_valid(const CANPacket_t *msg) {
  bool valid = false;
  if (msg->addr == 0x260U) {
    valid = !GET_BIT(msg, 3U);  // STEER_TORQUE_SENSOR.STEER_ANGLE_INITIALIZING
  }
  if (msg->addr == 0xaaU) {  // WHEEL_SPEEDS
    // each wheel speed is 1-bit fault + 15-bit speed
    valid = true;
    for (uint8_t i = 0U; i < 4U; i += 1U) {
      if (GET_BIT(msg, (i * 16U) + 7U)) {  // WHEEL_SPEED_xx_FAULT
        valid = false;
        break;
      }
    }
  }
  return valid;
}

// TOP: AleSato's automatic brakehold sends its AEB message (0x344) in place of the camera's while stopped with the ACC
// main switch on and no gas, and only on fresh values: not while an RX check lags or is invalid. Not on the brake pedal:
// the hold (carstate's brakeholdGovernor, 1 s stopped) takes over while the driver's foot is still on the brake, so the
// car stays held once it's lifted; both only brake. Blocking it there (12-12, between TOP01130 and TOP1000) sent the
// camera's message instead until the pedal was up, and TSS2 hybrids no longer held. The gas pedal ends the hold
static bool toyota_brakehold_allowed(void) {
  return ((safety_setup.alternative_experience & ALT_EXP_ALLOW_AEB) != 0) && !safety.vehicle_moving && safety.acc_main_on &&
         !safety.gas_pressed && !safety.safety_rx_checks_invalid;
}

static void toyota_rx_hook(const CANPacket_t *msg) {
  // get eps motor torque (0.66 factor in dbc)
  if (msg_matches(msg, 0x260U, 0U)) {
    int torque_meas_new = to_signed(GET_BYTES_BE(msg, 5, 2), 16);

    // scale by dbc_factor
    torque_meas_new = (torque_meas_new * safety_setup.toyota_dbc_eps_torque_factor) / 100;

    // update array of sample
    update_sample(&safety.torque_meas, torque_meas_new);

    // increase torque_meas by 1 to be conservative on rounding
    safety.torque_meas.min--;
    safety.torque_meas.max++;

    // driver torque for angle limiting
    int torque_driver_new = to_signed(GET_BYTES_BE(msg, 1, 2), 16);
    update_sample(&safety.torque_driver, torque_driver_new);

    // LTA request angle should match current angle while inactive, clipped to max accepted angle.
    // note that angle can be relative to init angle on some TSS2 platforms, LTA has the same offset
    bool steer_angle_initializing = GET_BIT(msg, 3U);
    if (!steer_angle_initializing) {
      int angle_meas_new = to_signed(GET_BYTES_BE(msg, 3, 2), 16);
      update_sample(&safety.angle_meas, angle_meas_new);
    }
  }

  // enter controls on rising edge of ACC, exit controls on ACC off
  // exit controls on rising edge of gas press, if not alternative experience
  // exit controls on rising edge of brake press
  if (safety_setup.toyota_secoc) {
    if (msg_matches(msg, 0x176U, 0U)) {
      bool cruise_engaged = GET_BIT(msg, 5U);  // PCM_CRUISE.CRUISE_ACTIVE
      pcm_cruise_check(cruise_engaged);
    }
    if (msg_matches(msg, 0x116U, 0U)) {
      safety.gas_pressed = msg->data[1] != 0U;  // GAS_PEDAL.GAS_PEDAL_USER
    }
    if (msg_matches(msg, 0x101U, 0U)) {
      safety.brake_pressed = GET_BIT(msg, 3U);  // BRAKE_MODULE.BRAKE_PRESSED (toyota_rav4_prime_generated.dbc)
    }
  } else {
    if (msg_matches(msg, 0x1D2U, 0U)) {
      bool cruise_engaged = GET_BIT(msg, 5U);  // PCM_CRUISE.CRUISE_ACTIVE
      pcm_cruise_check(cruise_engaged);
      safety.gas_pressed = !GET_BIT(msg, 4U);  // PCM_CRUISE.GAS_RELEASED
    }
    if (!safety_setup.toyota_alt_brake && msg_matches(msg, 0x226U, 0U)) {
      safety.brake_pressed = GET_BIT(msg, 37U);  // BRAKE_MODULE.BRAKE_PRESSED (toyota_nodsu_pt_generated.dbc)
    }
    if (safety_setup.toyota_alt_brake && msg_matches(msg, 0x224U, 0U)) {
      safety.brake_pressed = GET_BIT(msg, 5U);  // BRAKE_MODULE.BRAKE_PRESSED (toyota_new_mc_pt_generated.dbc)
    }
  }

  // TOP: wrap lateral controls on main
  if (msg_matches(msg, 0x1D3U, 0U)) {
    // ACC main switch on is a prerequisite to enter controls, exit controls immediately on main switch off
    // Signal: PCM_CRUISE_2/MAIN_ON at 15th bit
    safety.acc_main_on = GET_BIT(msg, 15U);
  }

  if (safety_setup.toyota_unsupported_dsu_car && msg_matches(msg, 0x365U, 0U)) {
    safety.acc_main_on = GET_BIT(msg, 0U);  // DSU_CRUISE.MAIN_ON
  }

  // sample speed
  if (msg_matches(msg, 0xaaU, 0U)) {
    int speed = 0;
    bool moving = false;
    // sum 4 wheel speeds. conversion: raw * 0.01 - 67.67
    for (int i = 0; i < 8; i += 2) {
      uint32_t wheel_speed_raw = GET_BYTES_BE(msg, i, 2) & 0x7FFFU;
      int wheel_speed = (int)wheel_speed_raw - 6767;
      speed += wheel_speed;
      // moving if any wheel turns, either way, even when the speeds sum to zero
      moving = moving || (wheel_speed != 0);
    }
    safety.vehicle_moving = moving;

    UPDATE_VEHICLE_SPEED((float)speed / 4.0f * 0.01f * KPH_TO_MS);
  }
}

// true if both the smallest and largest recent samples are beyond +/-limit
static bool toyota_torque_over_limit(const struct sample_t *sample, const int limit) {
  return safety_max_limit_check(sample->min, limit, -limit) && safety_max_limit_check(sample->max, limit, -limit);
}

static bool toyota_tx_hook(const CANPacket_t *msg) {
  const TorqueSteeringLimits TOYOTA_TORQUE_STEERING_LIMITS = {
    .max_torque = 1500,
    .max_rate_up = 15,          // ramp up slow
    .max_rate_down = 25,        // ramp down fast
    .max_torque_error = 350,    // max torque cmd in excess of motor torque
    .max_rt_delta = 450,        // the real time limit is 1800/sec, a 20% buffer
    .type = TorqueMotorLimited,

    // the EPS faults when the steering angle rate is above a certain threshold for too long. to prevent this,
    // we allow setting STEER_REQUEST bit to 0 while maintaining the requested torque value for a single frame
    .min_valid_request_frames = 17,
    .max_invalid_request_frames = 1,
    .min_valid_request_rt_interval = 162000,  // 162ms; a ~10% buffer on cutting every 18 frames
    .has_steer_req_tolerance = true,
  };

  static const AngleSteeringLimits TOYOTA_ANGLE_STEERING_LIMITS = {
    // LTA angle limits
    // factor for STEER_TORQUE_SENSOR->STEER_ANGLE and STEERING_LTA->STEER_ANGLE_CMD (1 / 0.0573)
    .max_angle = 1657,  // EPS only accepts up to 94.9461
    .angle_deg_to_can = 17.452007f,
    .angle_rate_up_lookup = {
      {5.f, 25.f, 25.f},
      {0.3f, 0.15f, 0.15f}
    },
    .angle_rate_down_lookup = {
      {5.f, 25.f, 25.f},
      {0.36f, 0.26f, 0.26f}
    },
  };

  const int TOYOTA_LTA_MAX_MEAS_TORQUE = 1500;
  const int TOYOTA_LTA_MAX_DRIVER_TORQUE = 150;

  // longitudinal limits
  const LongitudinalLimits TOYOTA_LONG_LIMITS = {
    .max_accel = 2000,   // 2.0 m/s2
    .min_accel = -3500,  // -3.5 m/s2
  };

  bool tx = true;

  // Check if msg is sent on BUS 0
  // ACCEL: safety check on byte 1-2
  if (msg_matches(msg, 0x343U, 0U)) {
    int desired_accel = to_signed(GET_BYTES_BE(msg, 0, 2), 16);

    bool violation = false;
    if (safety_setup.toyota_secoc) {
      // SecOC cars move accel to 0x183. Only allow inactive accel on 0x343 to match stock behavior
      violation = desired_accel != TOYOTA_LONG_LIMITS.inactive_accel;
    }
    const bool accel_violation = longitudinal_accel_checks(desired_accel, TOYOTA_LONG_LIMITS);
    violation = violation || accel_violation;

    // only ACC messages that cancel are allowed when openpilot is not controlling longitudinal
    if (safety_setup.toyota_stock_longitudinal) {
      bool cancel_req = GET_BIT(msg, 24U);
      if (!cancel_req) {
        violation = true;
      }
      if (desired_accel != TOYOTA_LONG_LIMITS.inactive_accel) {
        violation = true;
      }
    }

    if (violation) {
      tx = false;
    }
  }

  if (msg_matches(msg, 0x183U, 0U)) {
    int desired_accel = to_signed(GET_BYTES_BE(msg, 0, 2), 16);

    tx = !longitudinal_accel_checks(desired_accel, TOYOTA_LONG_LIMITS);
  }

  // AEB: block all actuation. only used when DSU is unplugged
  if (msg_matches(msg, 0x283U, 0U)) {
    // only allow the checksum, which is the last byte
    bool block = GET_BYTES_64_LE(msg, 0, 6) != 0U;
    if (block) {
      tx = false;
    }
  }

  // STEERING_LTA angle steering check
  if (msg_matches(msg, 0x191U, 0U)) {
    // check the STEER_REQUEST, STEER_REQUEST_2, TORQUE_WIND_DOWN, STEER_ANGLE_CMD signals
    bool lta_request = GET_BIT(msg, 0U);
    bool lta_request2 = GET_BIT(msg, 25U);
    uint8_t torque_wind_down = msg->data[5];
    int lta_angle = to_signed(GET_BYTES_BE(msg, 1, 2), 16);

    bool steer_control_enabled = lta_request || lta_request2;
    if (!safety_setup.toyota_lta) {
      // using torque (LKA), block LTA msgs with actuation requests
      if (steer_control_enabled || (lta_angle != 0) || (torque_wind_down != 0U)) {
        tx = false;
      }
    } else {
      // check angle rate limits and inactive angle
      if (steer_angle_cmd_checks(lta_angle, steer_control_enabled, TOYOTA_ANGLE_STEERING_LIMITS)) {
        tx = false;
      }

      if (lta_request != lta_request2) {
        tx = false;
      }

      // TORQUE_WIND_DOWN is gated on steer request
      if (!steer_control_enabled && (torque_wind_down != 0U)) {
        tx = false;
      }

      // TORQUE_WIND_DOWN can only be no or full torque
      if ((torque_wind_down != 0U) && (torque_wind_down != 100U)) {
        tx = false;
      }

      // check if we should wind down torque
      if (toyota_torque_over_limit(&safety.torque_driver, TOYOTA_LTA_MAX_DRIVER_TORQUE) && (torque_wind_down != 0U)) {
        tx = false;
      }

      if (toyota_torque_over_limit(&safety.torque_meas, TOYOTA_LTA_MAX_MEAS_TORQUE) && (torque_wind_down != 0U)) {
        tx = false;
      }
    }
  }

  // STEERING_LTA_2 angle steering check (SecOC)
  if (safety_setup.toyota_secoc && msg_matches(msg, 0x131U, 0U)) {
    // SecOC cars block any form of LTA actuation for now
    bool lta_request = GET_BIT(msg, 3U);  // STEERING_LTA_2.STEER_REQUEST
    bool lta_request2 = GET_BIT(msg, 0U);  // STEERING_LTA_2.STEER_REQUEST_2
    uint8_t lta_angle_msb = msg->data[2];  // STEERING_LTA_2.STEER_ANGLE_CMD (MSB)
    uint8_t lta_angle_lsb = msg->data[3];  // STEERING_LTA_2.STEER_ANGLE_CMD (LSB)

    bool actuation = lta_request || lta_request2 || (lta_angle_msb != 0U) || (lta_angle_lsb != 0U);
    if (actuation) {
      tx = false;
    }
  }

  // STEER: safety check on bytes 2-3
  if (msg_matches(msg, 0x2E4U, 0U)) {
    int desired_torque = to_signed(GET_BYTES_BE(msg, 1, 2), 16);
    bool steer_req = GET_BIT(msg, 0U);
    // When using LTA (angle control), assert no actuation on LKA message
    if (!safety_setup.toyota_lta) {
      if (steer_torque_cmd_checks(desired_torque, steer_req, TOYOTA_TORQUE_STEERING_LIMITS)) {
        tx = false;
      }
    } else {
      if ((desired_torque != 0) || steer_req) {
        tx = false;
      }
    }
  }

  // TOP: AleSato's automatic brakehold, openpilot's AEB message only while stopped as the hold allows. Whatever it asks
  // for: when not holding, carcontroller sends the camera's own message in its place (the camera's is blocked then,
  // toyota_fwd_hook), which can ask harder than the hold's -2 m/s^2, e.g. the PCS just after an emergency stop; a limit
  // here (12-12) dropped that one with the camera's, and the car got none. Stopped, any braking is harmless
  if (msg_matches(msg, 0x344U, 0U) && ((safety_setup.alternative_experience & ALT_EXP_ALLOW_AEB) != 0)) {
    if (!toyota_brakehold_allowed()) {
      tx = false;
    }
  }

  // UDS: Only tester present ("\x0F\x02\x3E\x00\x00\x00\x00\x00") allowed on diagnostics address
  if (msg->addr == 0x750U) {
    // this address is sub-addressed. only allow tester present to radar (0xF)
    bool invalid_uds_msg = GET_BYTES_64_LE(msg, 0, 8) != 0x00000000003E020FULL;

    // TOP: automatic door locking and unlocking
    const uint32_t uds_lo = GET_BYTES_LE(msg, 0, 4);
    const uint32_t uds_hi = GET_BYTES_LE(msg, 4, 4);
    const bool door_lock_msg = (uds_lo == 0x11300540U) && ((uds_hi == 0x00004000U) ||  // unlock
                                                           (uds_hi == 0x00008000U));   // lock
    invalid_uds_msg = (invalid_uds_msg && !door_lock_msg) || safety_setup.toyota_stock_longitudinal;

    // TOP: enhanced BSM (sunnypilot's), with stock longitudinal too
    if (safety_setup.toyota_enhanced_bsm) {
      const bool bsm_msg = ((uds_lo == 0x01100241U) ||  // disable left BSM debug
                            (uds_lo == 0x60100241U) ||  // enable left BSM debug
                            (uds_lo == 0x69210241U) ||  // poll left BSM status
                            (uds_lo == 0x01100242U) ||  // disable right BSM debug
                            (uds_lo == 0x60100242U) ||  // enable right BSM debug
                            (uds_lo == 0x69210242U))    // poll right BSM status
                           && (uds_hi == 0x0U);
      invalid_uds_msg = invalid_uds_msg && !bsm_msg;
    }

    if (invalid_uds_msg) {
      tx = false;
    }
  }

  return tx;
}

static safety_config toyota_init(uint16_t param) {
  static const CanMsg TOYOTA_TX_MSGS[] = {
    TOYOTA_COMMON_TX_MSGS
  };

  static const CanMsg TOYOTA_SECOC_TX_MSGS[] = {
    TOYOTA_COMMON_SECOC_TX_MSGS
  };

  static const CanMsg TOYOTA_LONG_TX_MSGS[] = {
    TOYOTA_COMMON_LONG_TX_MSGS
  };

  static const CanMsg TOYOTA_SECOC_LONG_TX_MSGS[] = {
    TOYOTA_COMMON_SECOC_LONG_TX_MSGS
  };

  static const CanMsg TOYOTA_LONG_TX_MSGS_SDSU[] = {
    TOYOTA_COMMON_LONG_TX_MSGS_SDSU
  };

  // safety param flags
  // first byte is for EPS factor, second is for flags
  const uint32_t TOYOTA_PARAM_OFFSET = 8U;
  const uint32_t TOYOTA_EPS_FACTOR = (1UL << TOYOTA_PARAM_OFFSET) - 1U;
  const uint32_t TOYOTA_PARAM_ALT_BRAKE = 1UL << TOYOTA_PARAM_OFFSET;
  const uint32_t TOYOTA_PARAM_STOCK_LONGITUDINAL = 2UL << TOYOTA_PARAM_OFFSET;
  const uint32_t TOYOTA_PARAM_LTA = 4UL << TOYOTA_PARAM_OFFSET;

  // TOP
  const uint32_t TOYOTA_PARAM_SDSU = 32UL << TOYOTA_PARAM_OFFSET;
  const uint32_t TOYOTA_PARAM_UNSUPPORTED_DSU_CAR = 64UL << TOYOTA_PARAM_OFFSET;
  const uint32_t TOYOTA_PARAM_ENHANCED_BSM = 128UL << TOYOTA_PARAM_OFFSET;

#ifdef ALLOW_DEBUG
  const uint32_t TOYOTA_PARAM_SECOC = 8UL << TOYOTA_PARAM_OFFSET;
  safety_setup.toyota_secoc = GET_FLAG(param, TOYOTA_PARAM_SECOC);
#endif

  safety_setup.toyota_alt_brake = GET_FLAG(param, TOYOTA_PARAM_ALT_BRAKE);
  safety_setup.toyota_stock_longitudinal = GET_FLAG(param, TOYOTA_PARAM_STOCK_LONGITUDINAL);
  safety_setup.toyota_lta = GET_FLAG(param, TOYOTA_PARAM_LTA);
  uint32_t eps_factor = param & TOYOTA_EPS_FACTOR;
  safety_setup.toyota_dbc_eps_torque_factor = (int)eps_factor;
  const bool toyota_sdsu = GET_FLAG(param, TOYOTA_PARAM_SDSU);
  safety_setup.toyota_unsupported_dsu_car = GET_FLAG(param, TOYOTA_PARAM_UNSUPPORTED_DSU_CAR);
  safety_setup.toyota_enhanced_bsm = GET_FLAG(param, TOYOTA_PARAM_ENHANCED_BSM) && !safety_setup.toyota_secoc;

  safety_config ret;
  if (safety_setup.toyota_secoc) {
    if (safety_setup.toyota_stock_longitudinal) {
      SET_TX_MSGS(TOYOTA_SECOC_TX_MSGS, ret);
    } else {
      SET_TX_MSGS(TOYOTA_SECOC_LONG_TX_MSGS, ret);
    }
  } else {
    if (safety_setup.toyota_stock_longitudinal) {
      SET_TX_MSGS(TOYOTA_TX_MSGS, ret);
    } else if (toyota_sdsu) {
      SET_TX_MSGS(TOYOTA_LONG_TX_MSGS_SDSU, ret);
    } else {
      SET_TX_MSGS(TOYOTA_LONG_TX_MSGS, ret);
    }
  }

  if (safety_setup.toyota_secoc) {
    static const RxCheck toyota_secoc_rx_checks[] = {
      TOYOTA_SECOC_RX_CHECKS
      TOYOTA_PCM_CRUISE_2_ADDR_CHECK
    };

    SET_RX_CHECKS(toyota_secoc_rx_checks, ret);
  } else if (safety_setup.toyota_lta) {
    // Check the quality flag for angle measurement when using LTA, since it's not set on TSS-P cars
    static const RxCheck toyota_lta_rx_checks[] = {
      TOYOTA_RX_CHECKS(true)
      TOYOTA_PCM_CRUISE_2_ADDR_CHECK
    };

    SET_RX_CHECKS(toyota_lta_rx_checks, ret);
  } else {
    static const RxCheck toyota_lka_rx_checks[] = {
      TOYOTA_RX_CHECKS(false)
      TOYOTA_PCM_CRUISE_2_ADDR_CHECK
    };
    static const RxCheck toyota_lka_alt_brake_rx_checks[] = {
      TOYOTA_ALT_BRAKE_RX_CHECKS(false)
      TOYOTA_PCM_CRUISE_2_ADDR_CHECK
    };
    // TOP: the DSU sends ACC main on these cars
    static const RxCheck toyota_lka_unsupported_dsu_car_rx_checks[] = {
      TOYOTA_RX_CHECKS(false)
      TOYOTA_DSU_CRUISE_ADDR_CHECK
    };
    static const RxCheck toyota_lka_alt_brake_unsupported_dsu_car_rx_checks[] = {
      TOYOTA_ALT_BRAKE_RX_CHECKS(false)
      TOYOTA_DSU_CRUISE_ADDR_CHECK
    };

    if (!safety_setup.toyota_alt_brake) {
      if (safety_setup.toyota_unsupported_dsu_car) {
        SET_RX_CHECKS(toyota_lka_unsupported_dsu_car_rx_checks, ret);
      } else {
        SET_RX_CHECKS(toyota_lka_rx_checks, ret);
      }
    } else {
      if (safety_setup.toyota_unsupported_dsu_car) {
        SET_RX_CHECKS(toyota_lka_alt_brake_unsupported_dsu_car_rx_checks, ret);
      } else {
        SET_RX_CHECKS(toyota_lka_alt_brake_rx_checks, ret);
      }
    }
  }

  return ret;
}

// TOP: AleSato's automatic brakehold
static bool toyota_fwd_hook(int bus_num, int addr) {
  bool block_msg = false;
  if (bus_num == 2) {
    // Block the camera's AEB while openpilot sends its own to hold the brakes
    block_msg = (addr == 0x344) && toyota_brakehold_allowed();
  }

  return block_msg;
}

static const safety_hooks toyota_hooks = {
  .init = toyota_init,
  .rx = toyota_rx_hook,
  .tx = toyota_tx_hook,
  .fwd = toyota_fwd_hook,
  .get_checksum = toyota_get_checksum,
  .compute_checksum = toyota_compute_checksum,
  .get_quality_flag_valid = toyota_get_quality_flag_valid,
};

#endif  // SAFETY_MODES_TOYOTA_H
