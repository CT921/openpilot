#ifndef BOARD_STM32F4_LLMPU_H
#define BOARD_STM32F4_LLMPU_H

// TOP: the F4 (dos) runs without the MPU protection of the safety state (H7 only, see board/stm32h7/llmpu.h).
// mpu_safety_open/close keep the critical section, so the safety code runs with interrupts off like on H7.

void mpu_safety_open(void) {
  ENTER_CRITICAL();
}

void mpu_safety_close(void) {
  EXIT_CRITICAL();
}

void mpu_init(void) {
}

void mpu_check(void) {
}

#endif  // BOARD_STM32F4_LLMPU_H
