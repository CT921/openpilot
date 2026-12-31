#ifndef BOARD_STM32F4_SELF_TEST_H
#define BOARD_STM32F4_SELF_TEST_H

#include "board/crc.h"

// TOP: the comma three's (dos) of board/drivers/self_test.h, as sunnypilot has them on the F4. In a file of its own, so
// that the other's lines, and with them the comma 3X's and four's firmware (__LINE__), stay the same.
// at boot: all of RAM in board/stm32h7/self_test.s before the C runtime, then CPU, FPU and the whole flash image
// 7 times a second: CPU, FPU, one RAM block and one flash chunk. No ECC on the F4, and no DMA into its RAM
// a fault is only reported (PERMANENT_FAULTS), in pandaStates' faults

// keep in sync with board/stm32h7/self_test.s
#define SELF_TEST_PASS 0x5AFEC0DEU

// all IRQs share one priority, and the bxCAN RX FIFOs only hold 3 messages (0.7ms and more at 500kbps): 0.25ms at most
#define RAM_TEST_BLOCK_WORDS 32U
#define FLASH_CRC_CHUNK 0x100U
// consecutive blocks overlap by two words, for coupling across a block boundary
#define RAM_TEST_STEP ((RAM_TEST_BLOCK_WORDS - 2U) * 4U)
// kept clear of the frames of the running test
#define RAM_TEST_STACK_WINDOW 512U
// one alias per address bit above the block, for 128K: 0x80 to 0x10000
#define RAM_TEST_ALIASES 10U

// linker symbols, see stm32f4_flash.ld
extern uint32_t ram_start;
extern uint32_t ram_end;
extern uint32_t canram_start;
extern uint32_t canram_end;
extern uint32_t self_test_cookie;

typedef struct {
  uint32_t start;
  uint32_t end;
} ram_region;

// board/stm32h7/self_test.s
uint32_t cpu_test(void);
uint32_t fpu_test(void);

// march c-, word wide
static bool ram_test_march(volatile uint32_t *p, uint32_t n, uint32_t bg) {
  const uint32_t inv = ~bg;
  bool ok = true;
  for (uint32_t i = 0U; i < n; i++) {
    p[i] = bg;
  }
  for (uint32_t i = 0U; i < n; i++) {
    ok = ok && (p[i] == bg);
    p[i] = inv;
  }
  for (uint32_t i = 0U; i < n; i++) {
    ok = ok && (p[i] == inv);
    p[i] = bg;
  }
  for (uint32_t i = n; i > 0U; i--) {
    ok = ok && (p[i - 1U] == bg);
    p[i - 1U] = inv;
  }
  for (uint32_t i = n; i > 0U; i--) {
    ok = ok && (p[i - 1U] == inv);
    p[i - 1U] = bg;
  }
  for (uint32_t i = 0U; i < n; i++) {
    ok = ok && (p[i] == bg);
  }
  return ok;
}

// the running frames can't hold test patterns, they're covered at boot
static bool ram_test_skip(uint32_t start, uint32_t end) {
  uint32_t sp = __get_MSP();
  return (start < (sp + RAM_TEST_STACK_WINDOW)) && (end > (sp - RAM_TEST_STACK_WINDOW));
}

// a decoder fault on an address bit above the block makes the block share cells with an alias, which then reads the patterns
static bool ram_test_aliases_ok(volatile uint32_t *const *alias, const uint32_t *val, uint8_t n) {
  bool ok = true;
  for (uint8_t i = 0U; i < n; i++) {
    ok = ok && (*alias[i] == val[i]);
  }
  return ok;
}

// transparent, interrupts stay off while the block holds test patterns
// the march covers the address decoder within the block, the aliases the address bits above it,
// checked after both backgrounds since an alias can hold one of them already
static bool ram_test_block(uint32_t addr, uint32_t words, uint32_t start, uint32_t end) {
  // in SRAM2, outside the tested regions, copies are read back instead
  __attribute__((section(".sram2"))) static volatile uint32_t ram_test_backup[RAM_TEST_BLOCK_WORDS];
  volatile uint32_t *p = (uint32_t *)addr;
  volatile uint32_t *alias[RAM_TEST_ALIASES];
  uint32_t alias_val[RAM_TEST_ALIASES];
  uint8_t aliases = 0U;
  for (uint32_t bit = RAM_TEST_BLOCK_WORDS * 4U; (bit < (end - start)) && (aliases < RAM_TEST_ALIASES); bit <<= 1U) {
    uint32_t a = addr ^ bit;
    if ((a >= start) && ((a + 4U) <= end) && !ram_test_skip(a, a + 4U)) {
      alias[aliases] = (uint32_t *)a;
      aliases++;
    }
  }
  bool ok = true;
  ENTER_CRITICAL()
  for (uint32_t i = 0U; i < words; i++) {
    ram_test_backup[i] = p[i];
  }
  for (uint32_t i = 0U; i < words; i++) {
    ok = ok && (ram_test_backup[i] == p[i]);
  }
  // with a bad copy (SRAM2 broken) the block is left as it is: restored from it, live RAM would be wrong from then on
  if (ok) {
    for (uint8_t i = 0U; i < aliases; i++) {
      alias_val[i] = *alias[i];
    }
    ok = ram_test_march(p, words, 0x00000000U);
    // cppcheck-suppress uninitvar ; only the first aliases entries are read and all of them are written above
    ok = ram_test_aliases_ok(alias, alias_val, aliases) && ok;
    ok = ram_test_march(p, words, 0x55555555U) && ok;
    // cppcheck-suppress uninitvar ; only the first aliases entries are read and all of them are written above
    ok = ram_test_aliases_ok(alias, alias_val, aliases) && ok;
    for (uint32_t i = 0U; i < words; i++) {
      p[i] = ram_test_backup[i];
    }
    for (uint32_t i = 0U; i < words; i++) {
      ok = ok && (p[i] == ram_test_backup[i]);
    }
  }
  EXIT_CRITICAL()
  return ok;
}

// next block of the running pass, wraps around all regions, failed is set to the block address on a failure
static bool ram_test_next(uint32_t *failed) {
  static const ram_region ram_regions[] = {
    {(uint32_t)&ram_start, (uint32_t)&ram_end},
    {(uint32_t)&canram_start, (uint32_t)&canram_end},
  };
  static uint8_t region = 0U;
  static uint32_t block = 0U;
  if (block == 0U) {
    block = ram_regions[region].start;
  }
  uint32_t words = MIN(RAM_TEST_BLOCK_WORDS, (ram_regions[region].end - block) / 4U);
  bool ok = ram_test_skip(block, block + (words * 4U)) || ram_test_block(block, words, ram_regions[region].start, ram_regions[region].end);
  *failed = block;
  block += RAM_TEST_STEP;
  if (block >= ram_regions[region].end) {
    region = (uint8_t)((region + 1U) % (sizeof(ram_regions) / sizeof(ram_regions[0])));
    block = 0U;
  }
  return ok;
}

// board/crypto/sign.py: length, image, crc32 of everything before it, version tag and version, signature
static uint32_t flash_crc_len(void) {
  uint32_t len = (uint32_t)app_start[0];
  return ((len >= 12U) && (len < sizeof(app_start))) ? (len - 12U) : 0U;
}

static uint32_t flash_crc_stored(void) {
  const uint8_t *p = &((const uint8_t *)app_start)[flash_crc_len()];
  return (uint32_t)p[0] | ((uint32_t)p[1] << 8U) | ((uint32_t)p[2] << 16U) | ((uint32_t)p[3] << 24U);
}

// crc is set to the computed CRC once a pass completes
static bool flash_test_next(uint32_t *crc_out) {
  static uint32_t offset = 0U;
  static uint32_t crc = 0xFFFFFFFFU;
  bool ok = true;
  uint32_t len = flash_crc_len();
  uint32_t n = MIN(FLASH_CRC_CHUNK, len - offset);
  crc = crc32_update(crc, &((const uint8_t *)app_start)[offset], n);
  offset += n;
  if (offset >= len) {
    *crc_out = crc ^ 0xFFFFFFFFU;
    ok = (len != 0U) && (*crc_out == flash_crc_stored());
    offset = 0U;
    crc = 0xFFFFFFFFU;
  }
  return ok;
}

// ram_addr is the failing block, 0 at boot, flash_crc the computed CRC
static void self_test_check(bool cpu_ok, bool ram_ok, uint32_t ram_addr, bool flash_ok, uint32_t flash_crc) {
  if (!cpu_ok) {
    fault_occurred(FAULT_SELF_TEST_CPU);
  }
  if (!ram_ok) {
    fault_occurred_value(FAULT_SELF_TEST_RAM, ram_addr);
  }
  if (!flash_ok) {
    fault_occurred_value(FAULT_SELF_TEST_FLASH, flash_crc);
  }
}

void self_test_init(void) {
  crc32_init();

  bool ram_ok = (self_test_cookie == SELF_TEST_PASS);
  self_test_cookie = 0U;
  uint32_t len = flash_crc_len();
  uint32_t crc = crc32((const uint8_t *)app_start, len);
  bool flash_ok = (len != 0U) && (crc == flash_crc_stored());
  self_test_check((cpu_test() == SELF_TEST_PASS) && (fpu_test() == SELF_TEST_PASS), ram_ok, 0U, flash_ok, crc);
}

void self_test_tick(void) {
  bool cpu_ok = (cpu_test() == SELF_TEST_PASS) && (fpu_test() == SELF_TEST_PASS);
  uint32_t ram_addr = 0U;
  bool ram_ok = ram_test_next(&ram_addr);
  uint32_t crc = 0U;
  bool flash_ok = flash_test_next(&crc);
  self_test_check(cpu_ok, ram_ok, ram_addr, flash_ok, crc);
}

#endif  // BOARD_STM32F4_SELF_TEST_H
