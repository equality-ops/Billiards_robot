/* SPDX-License-Identifier: GPL-3.0-or-later
 * VL53L4CD register sequence derived from the user-supplied MicroPython driver
 * (itself ported from Adafruit CircuitPython). TCA9548A protocol follows the
 * device control-register format. STM32H743 adaptation: V13 lifecycle/diagnostics; V17 byte-reload I2C transport and transfer-phase diagnostics.
 */
#include <string.h>
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mpstate.h"
#include "py/mperrno.h"
#include "pin.h"
#include "i2c.h"
#include "smartcar_extra.h"

#define TOF_COUNT (8)
#define TOF_DEFAULT_MUX_ADDR (0x70)
#define TOF_DEFAULT_SENSOR_ADDR (0x29)
#define TOF_I2C_FREQ (400000)
#define TOF_REG_GPIO_HV_MUX_CTRL (0x0030)
#define TOF_REG_GPIO_TIO_HV_STATUS (0x0031)
#define TOF_REG_RANGE_CONFIG_A (0x005e)
#define TOF_REG_RANGE_CONFIG_B (0x0061)
#define TOF_REG_INTERMEASUREMENT_MS (0x006c)
#define TOF_REG_INTERRUPT_CLEAR (0x0086)
#define TOF_REG_SYSTEM_START (0x0087)
#define TOF_REG_RESULT_RANGE_STATUS (0x0089)
#define TOF_REG_RESULT_OSC_CALIBRATE (0x00de)
#define TOF_REG_FIRMWARE_STATUS (0x00e5)
#define TOF_REG_MODEL_ID (0x010f)

MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_tof_owner[TOF_COUNT]);

static volatile bool tof_bus_busy;
static bool tof_i2c_ready;
static uint32_t tof_bus_frequency = TOF_I2C_FREQ;

// Plain C state: safe to record from an IRQ and survives failed construction.
// Latest failure remains available until the next VM initialization.
typedef struct {
    const char *stage;
    const char *phase; // transfer subphase; independent of sensor initialization stage
    int byte_index; // zero based within TX or RX, -1 for address/idle
    uint32_t cr2; // captured before error recovery
    int channel; // -1 for direct I2C2 (no TCA channel)
    bool direct;
    uint16_t reg;
    uint16_t model_id;
    uint8_t address;
    uint32_t isr;
    int error;
    int cleanup_error;
} tof_diag_t;
static tof_diag_t tof_trace;
static tof_diag_t tof_last_failure;

typedef struct {
    mp_obj_base_t base;
    uint8_t channel; // owner slot; direct mode always uses slot 0
    bool direct;
    uint8_t mux_addr;
    uint8_t sensor_addr;
    uint16_t capture_div;
    uint16_t capture_count;
    uint16_t timing_budget_ms;
    uint16_t inter_measurement_ms;
    uint16_t distance_mm;
    uint8_t range_status;
    bool active;
    bool ranging;
    bool identified;
    bool valid;
    uint8_t interrupt_polarity;
    uint32_t samples;
    uint32_t errors;
    int last_error;
} tof_obj_t;

typedef struct {
    mp_obj_base_t base;
    uint8_t address;
    uint8_t selected_mask;
    bool active;
} tca_obj_t;

static const uint8_t tof_status_map[24] = {
    0xff, 0xff, 0xff, 0x05, 0x02, 0x04, 0x01, 0x07,
    0x03, 0x00, 0xff, 0xff, 0x09, 0xff, 0xff, 0xff,
    0xff, 0xff, 0x0a, 0x06, 0xff, 0xff, 0x0b, 0x0c,
};

static const uint8_t tof_init_sequence[] = {
    0x12,0x00,0x00,0x11,0x02,0x00,0x02,0x08,0x00,0x08,0x10,0x01,0x01,0x00,0x00,0x00,
    0x00,0xff,0x00,0x0f,0x00,0x00,0x00,0x00,0x00,0x20,0x0b,0x00,0x00,0x02,0x14,0x21,
    0x00,0x00,0x05,0x00,0x00,0x00,0x00,0xc8,0x00,0x00,0x38,0xff,0x01,0x00,0x08,0x00,
    0x00,0x01,0xcc,0x07,0x01,0xf1,0x05,0x00,0xa0,0x00,0x80,0x08,0x38,0x00,0x00,0x00,
    0x00,0x0f,0x89,0x00,0x00,0x00,0x00,0x00,0x00,0x00,0x01,0x07,0x05,0x06,0x06,0x00,
    0x00,0x02,0xc7,0xff,0x9b,0x00,0x00,0x00,0x01,0x00,0x00,
};

static void tof_foreground(void) {
    if (__get_IPSR() || __get_PRIMASK()) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("TOF method requires foreground context"));
    }
}

static bool tof_lock(void) {
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    bool ok = !tof_bus_busy;
    if (ok) {
        tof_bus_busy = true;
    }
    MICROPY_END_ATOMIC_SECTION(state);
    return ok;
}

static void tof_unlock(void) {
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    tof_bus_busy = false;
    MICROPY_END_ATOMIC_SECTION(state);
}

static int tof_i2c_init(void) {
    if (tof_i2c_ready) {
        return 0;
    }
    int ret = i2c_init(I2C2, pin_B10, pin_B11, tof_bus_frequency, 10);
    if (ret == 0) {
        tof_i2c_ready = true;
    }
    return ret;
}

static bool tof_deadline_expired(uint32_t start, uint32_t budget) {
    return (uint32_t)(mp_hal_ticks_cpu() - start) >= budget;
}

// mask == 0 waits for START to clear (address phase), matching i2c_start_addr.
// CPU-cycle deadline + finite spin cap also work when HAL_GetTick cannot advance.
static int tof_wait(uint32_t mask, uint32_t start, uint32_t budget) {
    const uint32_t errors = I2C_ISR_NACKF | I2C_ISR_BERR | I2C_ISR_ARLO | I2C_ISR_OVR | I2C_ISR_TIMEOUT;
    uint32_t spins = 1000000;
    while (spins--) {
        uint32_t isr = I2C2->ISR;
        if (isr & errors) {
            tof_trace.isr = isr;
            return (isr & I2C_ISR_NACKF) ? -MP_ENODEV : -MP_EIO;
        }
        if (mask ? (isr & mask) != 0 : (I2C2->CR2 & I2C_CR2_START) == 0) {
            return 0;
        }
        if (isr & I2C_ISR_STOPF) {
            tof_trace.isr = isr;
            return -MP_EIO; // unexpected early STOP, not a successful transfer
        }
        if (tof_deadline_expired(start, budget)) {
            tof_trace.isr = isr;
            return -MP_ETIMEDOUT;
        }
    }
    tof_trace.isr = I2C2->ISR;
    return -MP_ETIMEDOUT;
}

static void tof_i2c_recover(void) {
    // Do not request STOP after losing arbitration. Recovery is bounded even
    // when the cycle counter is stopped; it never allocates or runs Python.
    if ((I2C2->ISR & I2C_ISR_BUSY) && !(I2C2->ISR & I2C_ISR_ARLO)) {
        I2C2->CR2 |= I2C_CR2_STOP;
        uint32_t start = mp_hal_ticks_cpu();
        uint32_t budget = SystemCoreClock / 1000;
        uint32_t spins = 100000;
        while (!(I2C2->ISR & I2C_ISR_STOPF) && !tof_deadline_expired(start, budget) && spins--) {
        }
    }
    I2C2->CR1 &= ~I2C_CR1_PE;
    I2C2->CR2 = 0;
    I2C2->ICR = I2C_ICR_STOPCF | I2C_ICR_NACKCF | I2C_ICR_BERRCF
        | I2C_ICR_ARLOCF | I2C_ICR_OVRCF | I2C_ICR_TIMOUTCF;
}

// Register sequencing follows ports/stm32/i2c.c at 52b5fbcb4b79
// (MicroPython, Copyright (c) 2016-2018 Damien P. George, MIT licensed).
// Use one byte + RELOAD, configure START separately, check address completion,
// then enable AUTOEND. Unlike that foreground driver, waits here use neither
// HAL_GetTick nor pending Python callbacks, so hard ticker capture stays bounded.
static int tof_i2c_address(uint8_t address, bool read, size_t len, bool stop,
    uint32_t start, uint32_t budget) {
    tof_trace.phase = read ? "read-address" : "write-address";
    tof_trace.byte_index = -1;
    I2C2->CR1 |= I2C_CR1_PE;
    I2C2->CR2 = ((uint32_t)address << 1)
        | (len > 1 ? I2C_CR2_RELOAD : 0) | (1u << I2C_CR2_NBYTES_Pos)
        | (read ? I2C_CR2_RD_WRN : 0);
    I2C2->CR2 |= I2C_CR2_START;
    int ret = tof_wait(0, start, budget);
    if (ret == 0 && stop) {
        I2C2->CR2 |= I2C_CR2_AUTOEND;
    }
    return ret;
}

// One complete write, read, or repeated-START write/read. Payloads <= 255 B.
static int tof_i2c_txrx(uint8_t address, const uint8_t *tx, size_t tx_len, uint8_t *rx, size_t rx_len) {
    tof_trace.address = address;
    tof_trace.isr = 0;
    tof_trace.cr2 = 0;
    tof_trace.phase = "validate";
    tof_trace.byte_index = -1;
    if (address > 0x7f || tx_len > 255 || rx_len > 255 || (tx_len == 0 && rx_len == 0)
        || (tx_len && tx == NULL) || (rx_len && rx == NULL)) {
        return -MP_EINVAL;
    }
    int ret;
    if (!tof_i2c_ready) {
        if (__get_IPSR() || __get_PRIMASK()) {
            return -MP_ENODEV;
        }
        ret = tof_i2c_init();
        if (ret != 0) {
            return ret;
        }
    }
    uint32_t start = mp_hal_ticks_cpu();
    uint32_t bytes = tx_len + rx_len + 4;
    uint32_t budget = (uint32_t)(((uint64_t)SystemCoreClock * (2000 + bytes * (9000000 / tof_bus_frequency + 60))) / 1000000);
    if (budget < SystemCoreClock / 1000) {
        budget = SystemCoreClock / 1000;
    }

    tof_trace.phase = "bus-idle";
    uint32_t spins = 1000000;
    while ((I2C2->ISR & I2C_ISR_BUSY) && !tof_deadline_expired(start, budget) && spins--) {
    }
    if (I2C2->ISR & I2C_ISR_BUSY) {
        tof_trace.isr = I2C2->ISR;
        ret = -MP_EBUSY;
        goto fail;
    }
    // Begin and end each complete transaction with PE disabled, as the standard
    // driver's STOP path does. Do NOT disable PE between write and repeated START.
    I2C2->CR1 &= ~I2C_CR1_PE;
    I2C2->ICR = I2C_ICR_STOPCF | I2C_ICR_NACKCF | I2C_ICR_BERRCF
        | I2C_ICR_ARLOCF | I2C_ICR_OVRCF | I2C_ICR_TIMOUTCF;
    if (tx_len) {
        ret = tof_i2c_address(address, false, tx_len, rx_len == 0, start, budget);
        if (ret != 0) {
            goto fail;
        }
        for (size_t i = 0; i < tx_len; ++i) {
            tof_trace.byte_index = i;
            tof_trace.phase = "write-ready";
            if ((ret = tof_wait(I2C_ISR_TXE, start, budget)) != 0) {
                goto fail;
            }
            I2C2->TXDR = tx[i];
            tof_trace.phase = "write-byte";
            uint32_t flag = i + 1 < tx_len ? I2C_ISR_TCR : (rx_len ? I2C_ISR_TC : I2C_ISR_STOPF);
            if ((ret = tof_wait(flag, start, budget)) != 0) {
                goto fail;
            }
            if (i + 1 < tx_len) {
                I2C2->CR2 = (I2C2->CR2 & I2C_CR2_AUTOEND)
                    | (i + 2 < tx_len ? I2C_CR2_RELOAD : 0) | (1u << I2C_CR2_NBYTES_Pos);
            }
        }
    }
    if (rx_len) {
        ret = tof_i2c_address(address, true, rx_len, true, start, budget);
        if (ret != 0) {
            goto fail;
        }
        for (size_t i = 0; i < rx_len; ++i) {
            tof_trace.phase = "read-byte";
            tof_trace.byte_index = i;
            if ((ret = tof_wait(I2C_ISR_RXNE, start, budget)) != 0) {
                goto fail;
            }
            rx[i] = I2C2->RXDR;
            if (i + 1 < rx_len) {
                tof_trace.phase = "read-reload";
                if ((ret = tof_wait(I2C_ISR_TCR, start, budget)) != 0) {
                    goto fail;
                }
                I2C2->CR2 = (I2C2->CR2 & I2C_CR2_AUTOEND)
                    | (i + 2 < rx_len ? I2C_CR2_RELOAD : 0) | (1u << I2C_CR2_NBYTES_Pos);
            }
        }
    }
    tof_trace.phase = "stop";
    if ((ret = tof_wait(I2C_ISR_STOPF, start, budget)) != 0) {
        goto fail;
    }
    I2C2->CR1 &= ~I2C_CR1_PE;
    I2C2->ICR = I2C_ICR_STOPCF;
    tof_trace.phase = "done";
    tof_trace.byte_index = -1;
    return 0;

fail:
    tof_trace.cr2 = I2C2->CR2; // preserve the failing state before recovery
    tof_i2c_recover();
    return ret;
}

static int tca_write(uint8_t mux_addr, uint8_t mask) {
    return tof_i2c_txrx(mux_addr, &mask, 1, NULL, 0);
}

static int tof_reg_write(tof_obj_t *self, uint16_t reg, const uint8_t *data, size_t len) {
    tof_trace.reg = reg;
    uint8_t buf[96];
    if (len > sizeof(buf) - 2) {
        return -MP_EINVAL;
    }
    buf[0] = reg >> 8;
    buf[1] = reg;
    memcpy(buf + 2, data, len);
    return tof_i2c_txrx(self->sensor_addr, buf, len + 2, NULL, 0);
}

static int tof_reg_read(tof_obj_t *self, uint16_t reg, uint8_t *data, size_t len) {
    tof_trace.reg = reg;
    uint8_t addr[2] = {reg >> 8, reg};
    return tof_i2c_txrx(self->sensor_addr, addr, 2, data, len);
}

// A direct sensor is always visible on I2C2. Do not mix it with multiplexed
// sensors, even when their addresses differ: this release supports one direct
// sensor only. Check ownership before bus/frequency changes or allocation.
static bool tof_has_direct_owner(void) {
    mp_obj_t owner = MP_STATE_PORT(smartcar_tof_owner)[0];
    return owner != MP_OBJ_NULL && ((tof_obj_t *)MP_OBJ_TO_PTR(owner))->direct;
}

static bool tof_slot_available(bool direct, uint8_t channel) {
    if (direct) {
        for (size_t i = 0; i < TOF_COUNT; ++i) {
            if (MP_STATE_PORT(smartcar_tof_owner)[i] != MP_OBJ_NULL) {
                return false;
            }
        }
        return true;
    }
    return !tof_has_direct_owner() && MP_STATE_PORT(smartcar_tof_owner)[channel] == MP_OBJ_NULL;
}

// Direct mode must NEVER write to a mux, including failure and soft-reset paths.
static int tof_session_close(tof_obj_t *self) {
    if (self->direct) {
        return 0;
    }
    tof_trace.stage = "mux-disable";
    tof_trace.reg = 0xffff;
    return tca_write(self->mux_addr, 0);
}

static int tof_session_begin(tof_obj_t *self) {
    tof_trace = (tof_diag_t){.stage = self->direct ? "i2c-init" : "select",
        .channel = self->direct ? -1 : self->channel, .direct = self->direct,
        .address = self->sensor_addr, .reg = 0xffff, .phase = "none", .byte_index = -1};
    int ret = tof_i2c_init();
    if (ret == 0 && !self->direct) {
        ret = tca_write(self->mux_addr, 1u << self->channel);
    }
    if (ret == 0) {
        tof_trace.stage = "transfer";
    }
    return ret;
}

static int tof_write_u8(tof_obj_t *self, uint16_t reg, uint8_t value) {
    return tof_reg_write(self, reg, &value, 1);
}

static int tof_write_u16(tof_obj_t *self, uint16_t reg, uint16_t value) {
    uint8_t data[2] = {value >> 8, value};
    return tof_reg_write(self, reg, data, 2);
}

static int tof_read_u16(tof_obj_t *self, uint16_t reg, uint16_t *value) {
    uint8_t data[2];
    int ret = tof_reg_read(self, reg, data, 2);
    if (ret == 0) {
        *value = ((uint16_t)data[0] << 8) | data[1];
    }
    return ret;
}

static int tof_ready_locked(tof_obj_t *self, bool *ready) {
    uint8_t data;
    int ret = tof_reg_read(self, TOF_REG_GPIO_TIO_HV_STATUS, &data, 1);
    if (ret == 0) {
        *ready = (data & 1) == self->interrupt_polarity;
    }
    return ret;
}

static int tof_set_timing_locked(tof_obj_t *self, uint16_t value_ms) {
    if (value_ms < 10 || value_ms > 200) {
        return -MP_EINVAL;
    }
    if (self->inter_measurement_ms && value_ms > self->inter_measurement_ms) {
        return -MP_EINVAL;
    }
    uint16_t osc;
    int ret = tof_read_u16(self, 0x0006, &osc);
    if (ret != 0 || osc == 0) {
        return ret != 0 ? ret : -MP_EIO;
    }
    uint64_t macro = ((uint64_t)2304 * (1073741824ULL / osc)) >> 6;
    uint64_t timing = (uint64_t)value_ms * 1000;
    if (self->inter_measurement_ms == 0) {
        timing -= 2500;
    } else {
        timing = (timing - 4300) / 2;
    }
    timing <<= 12;
    const uint8_t factors[2] = {16, 12};
    const uint16_t regs[2] = {TOF_REG_RANGE_CONFIG_A, TOF_REG_RANGE_CONFIG_B};
    for (size_t n = 0; n < 2; ++n) {
        uint64_t den = (macro * factors[n]) >> 6;
        if (den == 0) {
            return -MP_EIO;
        }
        uint64_t ls = (timing + (den >> 1)) / den;
        if (ls == 0) {
            return -MP_EINVAL;
        }
        --ls;
        uint8_t ms = 0;
        while (ls > 0xff) {
            ls >>= 1;
            ++ms;
        }
        ret = tof_write_u16(self, regs[n], ((uint16_t)ms << 8) | (uint8_t)ls);
        if (ret != 0) {
            return ret;
        }
    }
    self->timing_budget_ms = value_ms;
    return 0;
}

static int tof_set_inter_locked(tof_obj_t *self, uint16_t value_ms) {
    if (value_ms && value_ms < self->timing_budget_ms) {
        return -MP_EINVAL;
    }
    uint16_t pll;
    int ret = tof_read_u16(self, TOF_REG_RESULT_OSC_CALIBRATE, &pll);
    if (ret != 0) {
        return ret;
    }
    pll &= 0x03ff;
    uint32_t raw = ((uint64_t)1055 * value_ms * pll) / 1000;
    uint8_t data[4] = {raw >> 24, raw >> 16, raw >> 8, raw};
    ret = tof_reg_write(self, TOF_REG_INTERMEASUREMENT_MS, data, 4);
    if (ret == 0) {
        self->inter_measurement_ms = value_ms;
    }
    return ret;
}

static int tof_start_locked(tof_obj_t *self) {
    int ret = tof_write_u8(self, TOF_REG_SYSTEM_START, self->inter_measurement_ms ? 0x40 : 0x21);
    if (ret == 0) {
        self->ranging = true;
    }
    return ret;
}

static int tof_stop_locked(tof_obj_t *self) {
    int ret = tof_write_u8(self, TOF_REG_SYSTEM_START, 0);
    if (ret == 0) {
        self->ranging = false;
    }
    return ret;
}

// Preserve the original failure before best-effort cleanup overwrites registers.
// A constructor failure is not published in owner[], so it must clean up here.
static int tof_session_end(tof_obj_t *self, int ret, bool rollback) {
    tof_diag_t failure = tof_trace;
    int cleanup = 0;
    if (ret != 0 && rollback && self->identified) {
        cleanup = tof_session_begin(self);
        if (cleanup == 0) {
            cleanup = tof_stop_locked(self);
            if (cleanup == 0) {
                cleanup = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1);
            }
        }
    }
    int close_ret = tof_session_close(self);
    if (ret == 0 && close_ret != 0) {
        failure = tof_trace;
        ret = close_ret;
        // Even a final mux-disable error means the constructor cannot publish
        // the object. Stop a sensor that has already started before returning.
        if (rollback && self->identified) {
            cleanup = tof_session_begin(self);
            if (cleanup == 0) {
                cleanup = tof_stop_locked(self);
                if (cleanup == 0) {
                    cleanup = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1);
                }
            }
            close_ret = tof_session_close(self);
        }
    }
    if (ret != 0) {
        failure.error = -ret;
        failure.cleanup_error = cleanup != 0 ? -cleanup : (close_ret != 0 ? -close_ret : 0);
        tof_last_failure = failure;
    }
    return ret;
}

static int tof_wait_ready_locked(tof_obj_t *self, uint32_t timeout_ms) {
    for (uint32_t i = 0; i < timeout_ms; ++i) {
        bool ready = false;
        int ret = tof_ready_locked(self, &ready);
        if (ret != 0 || ready) {
            return ret;
        }
        mp_hal_delay_us(1000); // no pending Python exception while bus is locked
    }
    return -MP_ETIMEDOUT;
}

static int tof_sensor_init_locked(tof_obj_t *self, uint16_t timing_ms, uint16_t inter_ms) {
    int ret;
    tof_trace.stage = "model-id";
    uint8_t id[2];
    if ((ret = tof_reg_read(self, TOF_REG_MODEL_ID, id, 2)) != 0) {
        return ret;
    }
    tof_trace.model_id = ((uint16_t)id[0] << 8) | id[1];
    if (tof_trace.model_id != 0xebaa) {
        return -MP_ENODEV;
    }
    self->identified = true;
    // An external sensor is not reset by the MicroPython VM soft reboot.
    tof_trace.stage = "pre-stop";
    if ((ret = tof_stop_locked(self)) != 0
        || (ret = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1)) != 0) {
        return ret;
    }
    mp_hal_delay_us(1000);
    tof_trace.stage = "boot";
    for (size_t i = 0; i < 1000; ++i) {
        uint8_t status;
        ret = tof_reg_read(self, TOF_REG_FIRMWARE_STATUS, &status, 1);
        if (ret != 0) {
            return ret;
        }
        if (status == 3) {
            break;
        }
        if (i == 999) {
            return -MP_ETIMEDOUT;
        }
        mp_hal_delay_us(1000); // no pending Python exception while bus is locked
    }
    tof_trace.stage = "configuration";
    // Match the ULD byte-wise configuration load; diagnostics identify the
    // exact failing register instead of reporting only the burst start 0x2d.
    for (size_t i = 0; i < sizeof(tof_init_sequence); ++i) {
        if ((ret = tof_write_u8(self, 0x002d + i, tof_init_sequence[i])) != 0) {
            return ret;
        }
    }
    uint8_t mux;
    if ((ret = tof_reg_read(self, TOF_REG_GPIO_HV_MUX_CTRL, &mux, 1)) != 0) {
        return ret;
    }
    self->interrupt_polarity = (mux & 0x10) ? 0 : 1;
    self->inter_measurement_ms = 0;
    self->timing_budget_ms = 10;
    // ST ULD SensorInit starts VHV with 0x40, independent of ranging mode.
    tof_trace.stage = "vhv-calibration";
    if ((ret = tof_write_u8(self, TOF_REG_SYSTEM_START, 0x40)) != 0
        || (ret = tof_wait_ready_locked(self, 1000)) != 0) {
        return ret;
    }
    tof_trace.stage = "timing-configuration";
    if ((ret = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1)) != 0
        || (ret = tof_stop_locked(self)) != 0
        || (ret = tof_write_u8(self, 0x0008, 0x09)) != 0
        || (ret = tof_write_u8(self, 0x000b, 0x00)) != 0
        || (ret = tof_write_u16(self, 0x0024, 0x0500)) != 0
        || (ret = tof_set_inter_locked(self, inter_ms)) != 0
        || (ret = tof_set_timing_locked(self, timing_ms)) != 0) {
        return ret;
    }
    return 0;
}

// Returns 1=new sample, 0=no new sample/divider not reached, negative errno.
static int tof_capture_internal(tof_obj_t *self, bool force) {
    if (!self->active || !self->ranging) {
        return -MP_ENODEV;
    }
    if (!force) {
        if (++self->capture_count < self->capture_div) {
            return 0;
        }
        self->capture_count = 0;
    }
    if (!tof_lock()) {
        return -MP_EBUSY;
    }
    int ret = tof_session_begin(self);
    bool ready = false;
    if (ret == 0) {
        ret = tof_ready_locked(self, &ready);
    }
    uint8_t result[15];
    if (ret == 0 && ready) {
        ret = tof_reg_read(self, TOF_REG_RESULT_RANGE_STATUS, result, sizeof(result));
        if (ret == 0) {
            ret = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1);
        }
    }
    ret = tof_session_end(self, ret, false);
    if (ret != 0) {
        ++self->errors;
        self->last_error = -ret;
        tof_unlock();
        return ret;
    }
    if (ready) {
        uint8_t raw_status = result[0] & 0x1f;
        self->range_status = raw_status < 24 ? tof_status_map[raw_status] : 0xff;
        self->distance_mm = ((uint16_t)result[13] << 8) | result[14];
        self->valid = true;
        ++self->samples;
    }
    self->last_error = 0;
    tof_unlock();
    return ready ? 1 : 0;
}

void smartcar_tof_capture_fast_obj(mp_obj_t object) {
    tof_obj_t *self = MP_OBJ_TO_PTR(object);
    (void)tof_capture_internal(self, false);
}

void smartcar_tof_init0(void) {
    memset(MP_STATE_PORT(smartcar_tof_owner), 0, sizeof(MP_STATE_PORT(smartcar_tof_owner)));
    tof_bus_busy = false;
    tof_i2c_ready = false;
    tof_bus_frequency = TOF_I2C_FREQ;
    tof_trace = (tof_diag_t){.stage = "none", .channel = -1, .reg = 0xffff, .phase = "none", .byte_index = -1};
    tof_last_failure = tof_trace;
}

void smartcar_tof_deinit_all(void) {
    // Disable all IRQ captures first, while roots still keep the objects alive.
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    for (size_t i = 0; i < TOF_COUNT; ++i) {
        mp_obj_t obj = MP_STATE_PORT(smartcar_tof_owner)[i];
        if (obj != MP_OBJ_NULL) {
            ((tof_obj_t *)MP_OBJ_TO_PTR(obj))->active = false;
        }
    }
    MICROPY_END_ATOMIC_SECTION(state);
    if (tof_i2c_ready && tof_lock()) {
        for (size_t i = 0; i < TOF_COUNT; ++i) {
            mp_obj_t obj = MP_STATE_PORT(smartcar_tof_owner)[i];
            if (obj != MP_OBJ_NULL) {
                tof_obj_t *self = MP_OBJ_TO_PTR(obj);
                int ret = tof_session_begin(self);
                if (ret == 0) {
                    tof_trace.stage = "soft-reset-stop";
                    ret = tof_stop_locked(self);
                    if (ret == 0) {
                        ret = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1);
                    }
                }
                (void)tof_session_end(self, ret, false);
            }
        }
        tof_unlock();
    }
    memset(MP_STATE_PORT(smartcar_tof_owner), 0, sizeof(MP_STATE_PORT(smartcar_tof_owner)));
    tof_i2c_ready = false;
}

// Frequency is shared by DL1X and TCA9548A, not a per-channel property.
static void tof_configure_frequency(mp_int_t freq) {
    if (freq != 100000 && freq != 400000) {
        mp_raise_ValueError(MP_ERROR_TEXT("freq must be 100000 or 400000"));
    }
    if ((uint32_t)freq != tof_bus_frequency) {
        for (size_t i = 0; i < TOF_COUNT; ++i) {
            if (MP_STATE_PORT(smartcar_tof_owner)[i] != MP_OBJ_NULL) {
                mp_raise_ValueError(MP_ERROR_TEXT("active DL1X objects must share freq"));
            }
        }
        tof_bus_frequency = freq;
        tof_i2c_ready = false;
    }
}

static mp_obj_t tof_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    // Argument indices must match allowed[] below (direct precedes freq).
    enum { ARG_channel, ARG_capture_div, ARG_i2c, ARG_mux_addr, ARG_address, ARG_timing_budget, ARG_inter_measurement, ARG_start, ARG_direct, ARG_freq };
    static const mp_arg_t allowed[] = {
        {MP_QSTR_channel, MP_ARG_INT, {.u_int = 0}},
        {MP_QSTR_capture_div, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 1}},
        {MP_QSTR_i2c, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 2}},
        {MP_QSTR_mux_addr, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = TOF_DEFAULT_MUX_ADDR}},
        {MP_QSTR_address, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = TOF_DEFAULT_SENSOR_ADDR}},
        {MP_QSTR_timing_budget, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 20}},
        {MP_QSTR_inter_measurement, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 0}},
        {MP_QSTR_start, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = true}},
        {MP_QSTR_direct, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false}},
        {MP_QSTR_freq, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = TOF_I2C_FREQ}},
    };
    mp_arg_val_t v[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, MP_ARRAY_SIZE(allowed), allowed, v);
    tof_foreground();
    if (v[ARG_channel].u_int < 0 || v[ARG_channel].u_int > 7) {
        mp_raise_ValueError(MP_ERROR_TEXT("channel must be 0..7"));
    }
    if (v[ARG_direct].u_bool && v[ARG_channel].u_int != 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("direct TOF has no mux channel; omit channel or use 0"));
    }
    if (v[ARG_capture_div].u_int < 1 || v[ARG_capture_div].u_int > 65535) {
        mp_raise_ValueError(MP_ERROR_TEXT("capture_div must be 1..65535"));
    }
    if (v[ARG_i2c].u_int != 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("TOF supports I2C2 only (PB10/PB11)"));
    }
    if (v[ARG_mux_addr].u_int < 0x70 || v[ARG_mux_addr].u_int > 0x77
        || v[ARG_address].u_int < 0x08 || v[ARG_address].u_int > 0x77) {
        mp_raise_ValueError(MP_ERROR_TEXT("invalid 7-bit I2C address"));
    }
    if (v[ARG_timing_budget].u_int < 10 || v[ARG_timing_budget].u_int > 200
        || v[ARG_inter_measurement].u_int < 0 || v[ARG_inter_measurement].u_int > 65535
        || (v[ARG_inter_measurement].u_int && v[ARG_inter_measurement].u_int < v[ARG_timing_budget].u_int)) {
        mp_raise_ValueError(MP_ERROR_TEXT("timing=10..200; inter=0 or >= timing"));
    }
    uint8_t channel = v[ARG_channel].u_int;
    if (!tof_slot_available(v[ARG_direct].u_bool, channel)) {
        mp_raise_ValueError(MP_ERROR_TEXT("DL1X resource busy: direct mode is exclusive; mux channels must be unique"));
    }
    tof_configure_frequency(v[ARG_freq].u_int);
    tof_obj_t *self = mp_obj_malloc(tof_obj_t, type);
    memset((uint8_t *)self + sizeof(mp_obj_base_t), 0, sizeof(*self) - sizeof(mp_obj_base_t));
    self->channel = channel;
    self->direct = v[ARG_direct].u_bool;
    self->mux_addr = v[ARG_mux_addr].u_int;
    self->sensor_addr = v[ARG_address].u_int;
    self->capture_div = v[ARG_capture_div].u_int;
    self->range_status = 0xff;
    self->last_error = 0;
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    int ret = tof_session_begin(self);
    if (ret == 0) {
        ret = tof_sensor_init_locked(self, v[ARG_timing_budget].u_int, v[ARG_inter_measurement].u_int);
    }
    if (ret == 0 && v[ARG_start].u_bool) {
        tof_trace.stage = "start";
        ret = tof_start_locked(self);
    }
    ret = tof_session_end(self, ret, true);
    if (ret == 0) {
        self->active = true;
        MP_STATE_PORT(smartcar_tof_owner)[channel] = MP_OBJ_FROM_PTR(self);
    }
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t tof_capture(mp_obj_t obj) {
    tof_foreground();
    int ret = tof_capture_internal(MP_OBJ_TO_PTR(obj), false);
    if (ret < 0) {
        mp_raise_OSError(-ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_capture_obj, tof_capture);

static mp_obj_t tof_get(mp_obj_t obj) {
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    bool valid = self->valid;
    uint16_t distance = self->distance_mm;
    MICROPY_END_ATOMIC_SECTION(state);
    return valid ? MP_OBJ_NEW_SMALL_INT(distance) : mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_get_obj, tof_get);

static mp_obj_t tof_read(mp_obj_t obj) {
    tof_foreground();
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    uint32_t timeout = self->timing_budget_ms + self->inter_measurement_ms + 100;
    if (timeout < 200) {
        timeout = 200;
    }
    for (uint32_t i = 0; i < timeout; ++i) {
        int ret = tof_capture_internal(self, true);
        if (ret > 0) {
            return MP_OBJ_NEW_SMALL_INT(self->distance_mm);
        }
        if (ret < 0 && ret != -MP_EBUSY) {
            mp_raise_OSError(-ret);
        }
        mp_hal_delay_ms(1);
    }
    mp_raise_OSError(MP_ETIMEDOUT);
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_read_obj, tof_read);

static mp_obj_t tof_ready(mp_obj_t obj) {
    tof_foreground();
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    if (!self->active) {
        mp_raise_OSError(MP_ENODEV);
    }
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    bool ready = false;
    int ret = tof_session_begin(self);
    if (ret == 0) {
        ret = tof_ready_locked(self, &ready);
    }
    ret = tof_session_end(self, ret, false);
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    return mp_obj_new_bool(ready);
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_ready_obj, tof_ready);

static mp_obj_t tof_start(mp_obj_t obj) {
    tof_foreground();
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    if (!self->active) {
        mp_raise_OSError(MP_ENODEV);
    }
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    int ret = tof_session_begin(self);
    if (ret == 0) {
        ret = tof_start_locked(self);
    }
    ret = tof_session_end(self, ret, false);
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_start_obj, tof_start);

static mp_obj_t tof_stop(mp_obj_t obj) {
    tof_foreground();
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    if (!self->active) {
        return mp_const_none;
    }
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    int ret = tof_session_begin(self);
    if (ret == 0) {
        ret = tof_stop_locked(self);
    }
    ret = tof_session_end(self, ret, false);
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_stop_obj, tof_stop);

static mp_obj_t tof_status(mp_obj_t obj) {
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    mp_obj_t items[6] = {
        mp_obj_new_int_from_uint(self->samples), mp_obj_new_int_from_uint(self->errors),
        MP_OBJ_NEW_SMALL_INT(self->range_status), MP_OBJ_NEW_SMALL_INT(self->last_error),
        mp_obj_new_bool(self->valid), mp_obj_new_bool(self->ranging),
    };
    return mp_obj_new_tuple(6, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_status_obj, tof_status);

static mp_obj_t tof_deinit(mp_obj_t obj) {
    tof_foreground();
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    if (!self->active) {
        return mp_const_none;
    }
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    self->active = false;
    int ret = tof_session_begin(self);
    if (ret == 0) {
        tof_trace.stage = "deinit-stop";
        ret = tof_stop_locked(self);
        if (ret == 0) {
            ret = tof_write_u8(self, TOF_REG_INTERRUPT_CLEAR, 1);
        }
    }
    ret = tof_session_end(self, ret, false);
    if (MP_STATE_PORT(smartcar_tof_owner)[self->channel] == obj) {
        MP_STATE_PORT(smartcar_tof_owner)[self->channel] = MP_OBJ_NULL;
    }
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_deinit_obj, tof_deinit);

static mp_obj_t tof_info(mp_obj_t obj) {
    tof_obj_t *self = MP_OBJ_TO_PTR(obj);
    if (self->direct) {
        mp_printf(&mp_plat_print, "DL1X [reload-v17] VL53L4CD I2C2 PB10/PB11 DIRECT sensor=0x%02x timing=%u inter=%u div=%u active=%d\n",
            self->sensor_addr, self->timing_budget_ms, self->inter_measurement_ms, self->capture_div, self->active);
    } else {
        mp_printf(&mp_plat_print, "DL1X [reload-v17] VL53L4CD I2C2 PB10/PB11 TCA=0x%02x channel=%u sensor=0x%02x timing=%u inter=%u div=%u active=%d\n",
            self->mux_addr, self->channel, self->sensor_addr, self->timing_budget_ms,
            self->inter_measurement_ms, self->capture_div, self->active);
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tof_info_obj, tof_info);

static mp_obj_t tof_help(size_t n, const mp_obj_t *args) {
    (void)n; (void)args;
    mp_print_str(&mp_plat_print,
        "DL1X(channel=0, *, direct=False, capture_div=1, i2c=2, mux_addr=0x70, address=0x29, timing_budget=20, inter_measurement=0, start=True, freq=400000)\n"
        "capture(), get(), read(), ready(), start(), stop(), status(), info(), deinit(), diagnostics(). Distance unit: mm.\n"
        "DL1X(direct=True): one sensor directly on I2C2, no TCA transactions. Do not mix direct and mux devices.\n"
        "Use one TCA9548A channel per identical VL53L4CD. status()=(samples,errors,range_status,last_errno,valid,ranging).\n");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(tof_help_obj, 0, 1, tof_help);

// Available even if DL1X(...) raises: DL1X.diagnostics(). No bus access.
static mp_obj_t tof_diagnostics(void) {
    tof_foreground();
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    tof_diag_t d = tof_last_failure;
    MICROPY_END_ATOMIC_SECTION(state);
    mp_obj_t dict = mp_obj_new_dict(0);
    const char *stage = d.stage ? d.stage : "none";
    const char *phase = d.phase ? d.phase : "none";
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_transport), mp_obj_new_str("reload-v17", 10));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_phase), mp_obj_new_str(phase, strlen(phase)));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_byte_index), mp_obj_new_int(d.byte_index));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_cr2), mp_obj_new_int_from_uint(d.cr2));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_stage), mp_obj_new_str(stage, strlen(stage)));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_channel), mp_obj_new_int(d.channel));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_direct), mp_obj_new_bool(d.direct));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_address), mp_obj_new_int(d.address));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_reg), mp_obj_new_int(d.reg));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_model_id), mp_obj_new_int(d.model_id));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_errno), mp_obj_new_int(d.error));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_isr), mp_obj_new_int_from_uint(d.isr));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_cleanup_errno), mp_obj_new_int(d.cleanup_error));
    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_freq), mp_obj_new_int_from_uint(tof_bus_frequency));
    return dict;
}
static MP_DEFINE_CONST_FUN_OBJ_0(tof_diagnostics_fun_obj, tof_diagnostics);
static MP_DEFINE_CONST_STATICMETHOD_OBJ(tof_diagnostics_obj, MP_ROM_PTR(&tof_diagnostics_fun_obj));

static const mp_rom_map_elem_t tof_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_diagnostics), MP_ROM_PTR(&tof_diagnostics_obj)},
    {MP_ROM_QSTR(MP_QSTR_capture), MP_ROM_PTR(&tof_capture_obj)},
    {MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&tof_get_obj)},
    {MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&tof_read_obj)},
    {MP_ROM_QSTR(MP_QSTR_ready), MP_ROM_PTR(&tof_ready_obj)},
    {MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&tof_start_obj)},
    {MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&tof_stop_obj)},
    {MP_ROM_QSTR(MP_QSTR_status), MP_ROM_PTR(&tof_status_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&tof_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_help), MP_ROM_PTR(&tof_help_obj)},
    {MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&tof_deinit_obj)},
};
static MP_DEFINE_CONST_DICT(tof_locals, tof_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_dl1x_type, MP_QSTR_DL1X, MP_TYPE_FLAG_NONE,
    make_new, tof_make_new, locals_dict, &tof_locals);

static mp_obj_t tca_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    if (tof_has_direct_owner()) {
        mp_raise_OSError(MP_EBUSY);
    }
    enum { ARG_address, ARG_i2c, ARG_freq };
    static const mp_arg_t allowed[] = {
        {MP_QSTR_address, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = TOF_DEFAULT_MUX_ADDR}},
        {MP_QSTR_i2c, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 2}},
        {MP_QSTR_freq, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = TOF_I2C_FREQ}},
    };
    mp_arg_val_t v[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, MP_ARRAY_SIZE(allowed), allowed, v);
    tof_foreground();
    if (v[ARG_i2c].u_int != 2 || v[ARG_address].u_int < 0x70 || v[ARG_address].u_int > 0x77) {
        mp_raise_ValueError(MP_ERROR_TEXT("TCA9548A requires I2C2 and address 0x70..0x77"));
    }
    tof_configure_frequency(v[ARG_freq].u_int);
    tca_obj_t *self = mp_obj_malloc(tca_obj_t, type);
    self->address = v[ARG_address].u_int;
    self->selected_mask = 0;
    self->active = true;
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    int ret = tof_i2c_init();
    if (ret == 0) {
        ret = tca_write(self->address, 0);
    }
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t tca_select(mp_obj_t obj, mp_obj_t channel_in) {
    if (tof_has_direct_owner()) {
        mp_raise_OSError(MP_EBUSY);
    }
    tof_foreground();
    tca_obj_t *self = MP_OBJ_TO_PTR(obj);
    mp_int_t channel = mp_obj_get_int(channel_in);
    if (!self->active || channel < 0 || channel > 7) {
        mp_raise_ValueError(MP_ERROR_TEXT("channel must be 0..7"));
    }
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    int ret = tca_write(self->address, 1u << channel);
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    self->selected_mask = 1u << channel;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(tca_select_obj, tca_select);

static mp_obj_t tca_disable(mp_obj_t obj) {
    if (tof_has_direct_owner()) {
        mp_raise_OSError(MP_EBUSY);
    }
    tof_foreground();
    tca_obj_t *self = MP_OBJ_TO_PTR(obj);
    if (!tof_lock()) {
        mp_raise_OSError(MP_EBUSY);
    }
    int ret = tca_write(self->address, 0);
    tof_unlock();
    if (ret != 0) {
        mp_raise_OSError(-ret);
    }
    self->selected_mask = 0;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tca_disable_obj, tca_disable);

static mp_obj_t tca_mask(mp_obj_t obj) {
    return MP_OBJ_NEW_SMALL_INT(((tca_obj_t *)MP_OBJ_TO_PTR(obj))->selected_mask);
}
static MP_DEFINE_CONST_FUN_OBJ_1(tca_mask_obj, tca_mask);

static mp_obj_t tca_info(mp_obj_t obj) {
    tca_obj_t *self = MP_OBJ_TO_PTR(obj);
    mp_printf(&mp_plat_print, "TCA9548A I2C2 PB10/PB11 address=0x%02x mask=0x%02x\n", self->address, self->selected_mask);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(tca_info_obj, tca_info);

static mp_obj_t tca_help(size_t n, const mp_obj_t *args) {
    (void)n; (void)args;
    mp_print_str(&mp_plat_print, "TCA9548A(*, address=0x70, i2c=2, freq=400000): select(channel), disable(), mask(), info(). Only one channel is enabled by select().\n");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(tca_help_obj, 0, 1, tca_help);

static const mp_rom_map_elem_t tca_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_select), MP_ROM_PTR(&tca_select_obj)},
    {MP_ROM_QSTR(MP_QSTR_disable), MP_ROM_PTR(&tca_disable_obj)},
    {MP_ROM_QSTR(MP_QSTR_mask), MP_ROM_PTR(&tca_mask_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&tca_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_help), MP_ROM_PTR(&tca_help_obj)},
};
static MP_DEFINE_CONST_DICT(tca_locals, tca_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_tca9548a_type, MP_QSTR_TCA9548A, MP_TYPE_FLAG_NONE,
    make_new, tca_make_new, locals_dict, &tca_locals);
