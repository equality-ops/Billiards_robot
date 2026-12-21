/* SPDX-License-Identifier: GPL-3.0-or-later
 * Sensor initialisation / protocol reference: SEEKFREE RT1064 library.
 * Copyright (c) 2022 SEEKFREE.
 * STM32H743/MicroPython adaptation: 2026-09-19.
 * See LICENSE-Seekfree-GPL-3.0.txt and THIRD_PARTY_NOTICES.txt.
 * Distributed without warranty; see the accompanying license.
 */
// IMU660RB (LSM6DSR), IMU963RA (LSM6DSR + QMC5883L via sensor hub).
// RX denotes an API family, not a universal register protocol. Other chipsets
// are rejected, rather than returning fabricated/incorrect measurements.
#include <string.h>
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mpstate.h"
#include "py/mperrno.h"
#include "pin.h"
#include "spi.h"
#include "smartcar_extra.h"

MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_imu_owner[2]);
static volatile bool imu_bus_busy;
static bool imu_spi_ready;
static const machine_pin_obj_t *const imu_cs[2] = {pin_B12, pin_E4};
typedef struct {
    mp_obj_base_t base;
    uint8_t slot;
    bool active;
    uint16_t div, count;
    int16_t data[9];
    uint32_t errors, samples, mag_updates;
    int last_error;
} imu_t;
void smartcar_imu_init0(void) {
    memset(MP_STATE_PORT(smartcar_imu_owner), 0, sizeof(MP_STATE_PORT(smartcar_imu_owner)));
    imu_bus_busy = false; imu_spi_ready = false;
}
static bool imu_lock(void) {
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    bool ok = !imu_bus_busy;
    if (ok) { imu_bus_busy = true; }
    MICROPY_END_ATOMIC_SECTION(state);
    return ok;
}
static void imu_unlock(void) {
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    imu_bus_busy = false;
    MICROPY_END_ATOMIC_SECTION(state);
}
static void imu_foreground(void) {
    if (__get_IPSR() || __get_PRIMASK()) { mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("IMU init/deinit/read require foreground context")); }
}

// H743 SPI v3, 8-bit full duplex, no DMA/cache maintenance or HAL tick waits.
// A logical bus lock protects complete sensor-bank operations from nested IRQs.
// Both the cycle deadline and iteration limit bound stalled peripherals.
static bool imu_transfer(imu_t *s, uint8_t reg, uint8_t *buf, size_t len, bool read) {
    SPI_TypeDef *spi = SPI2;
    uint32_t start = mp_hal_ticks_cpu();
    uint32_t deadline = SystemCoreClock / 5000; // 200 us per transaction
    uint32_t spins = 20000;
    size_t tx = 0, rx = 0, total = len + 1;
    bool ok = false;
    spi->CR1 &= ~SPI_CR1_SPE;
    spi->IER = 0;
    spi->CFG1 &= ~(SPI_CFG1_TXDMAEN | SPI_CFG1_RXDMAEN);
    spi->IFCR = SPI_IFCR_EOTC | SPI_IFCR_TXTFC | SPI_IFCR_OVRC | SPI_IFCR_UDRC | SPI_IFCR_MODFC | SPI_IFCR_TIFREC;
    MODIFY_REG(spi->CR2, SPI_CR2_TSIZE, total);
    mp_hal_pin_low(imu_cs[s->slot]);
    spi->CR1 |= SPI_CR1_SPE;
    spi->CR1 |= SPI_CR1_CSTART;
    while (spins--) {
        uint32_t status = spi->SR;
        if (status & (SPI_SR_OVR | SPI_SR_UDR | SPI_SR_MODF | SPI_SR_TIFRE)) { break; }
        if (tx < total && (status & SPI_SR_TXP)) {
            uint8_t b = tx == 0 ? reg | (read ? 0x80 : 0) : (read ? 0 : buf[tx - 1]);
            *((volatile uint8_t *)&spi->TXDR) = b; ++tx;
        }
        if (rx < total && (status & SPI_SR_RXP)) {
            uint8_t b = *((volatile uint8_t *)&spi->RXDR);
            if (rx != 0 && read) { buf[rx - 1] = b; }
            ++rx;
        }
        if (rx == total && tx == total && (spi->SR & SPI_SR_EOT)) { ok = true; break; }
        if ((uint32_t)(mp_hal_ticks_cpu() - start) >= deadline) { break; }
    }
    // Deassert CS on every exit, including a disconnected/stalled sensor.
    spi->CR1 &= ~SPI_CR1_SPE;
    spi->IFCR = SPI_IFCR_EOTC | SPI_IFCR_TXTFC | SPI_IFCR_OVRC | SPI_IFCR_UDRC | SPI_IFCR_MODFC | SPI_IFCR_TIFREC;
    mp_hal_pin_high(imu_cs[s->slot]);
    return ok;
}
static bool imu_write(imu_t *s, uint8_t reg, uint8_t value) { return imu_transfer(s, reg, &value, 1, false); }
static bool imu_read_reg(imu_t *s, uint8_t reg, uint8_t *data, size_t n) { return imu_transfer(s, reg, data, n, true); }
static void imu_require(bool ok) { if (!ok) { mp_raise_OSError(MP_EIO); } }

static void imu_spi_init(void) {
    if (imu_spi_ready) { return; }
    SPI_HandleTypeDef *h = spi_obj[1].spi;
    if (h->State != HAL_SPI_STATE_RESET) {
        mp_raise_ValueError(MP_ERROR_TEXT("SPI2 already configured; reserve it exclusively for IMUs"));
    }
    memset(&h->Init, 0, sizeof(h->Init));
    h->Init.Mode = SPI_MODE_MASTER; h->Init.Direction = SPI_DIRECTION_2LINES;
    h->Init.NSS = SPI_NSS_SOFT; h->Init.TIMode = SPI_TIMODE_DISABLE;
    h->Init.CRCCalculation = SPI_CRCCALCULATION_DISABLE; h->Init.CRCPolynomial = 0;
    spi_set_params(&spi_obj[1], 0xffffffff, 10000000, 0, 0, 8, SPI_FIRSTBIT_MSB);
    int ret = spi_init(&spi_obj[1], false);
    if (ret != 0) { spi_deinit(&spi_obj[1]); mp_raise_OSError(-ret); }
    // HAL configures an 8-bit, one-byte threshold for this port. Enforce it for
    // the RXP polling path rather than depending on stale native SPI settings.
    SPI2->CR1 &= ~SPI_CR1_SPE;
    MODIFY_REG(SPI2->CFG1, SPI_CFG1_FTHLV, 0);
    mp_hal_ticks_cpu_enable();
    imu_spi_ready = true;
}
static bool imu_wait_hub(imu_t *s, uint8_t mask) {
    for (size_t tries = 0; tries < 100; ++tries) {
        uint8_t status;
        if (!imu_read_reg(s, 0x22, &status, 1)) { return false; }
        if (status & 0x08) { return false; } // slave 0 NACK
        if (status & mask) { return true; }
        mp_hal_delay_ms(1); // initialisation only, never from ticker IRQ
    }
    return false;
}
static bool imu_mag_write(imu_t *s, uint8_t reg, uint8_t value) {
    return imu_write(s, 0x17, 0) && imu_write(s, 0x15, 0x0d << 1)
        && imu_write(s, 0x16, reg) && imu_write(s, 0x21, value)
        && imu_write(s, 0x14, 0x4c) && imu_wait_hub(s, 0x80);
}
static bool imu_mag_read(imu_t *s, uint8_t reg, uint8_t *value) {
    return imu_write(s, 0x15, (0x0d << 1) | 1) && imu_write(s, 0x16, reg)
        && imu_write(s, 0x17, 1) && imu_write(s, 0x14, 0x4c)
        && imu_wait_hub(s, 1) && imu_read_reg(s, 0x02, value, 1);
}
static void imu_sensor_init(imu_t *s) {
    uint8_t id = 0;
    imu_require(imu_write(s, 0x01, 0));
    imu_require(imu_read_reg(s, 0x0f, &id, 1));
    if (id != 0x6b) {
        mp_raise_ValueError(MP_ERROR_TEXT("unsupported IMU: expected LSM6DSR (IMU660RB / IMU963RA), WHO_AM_I=0x6b"));
    }
    imu_require(imu_write(s, 0x12, 1));
    mp_hal_delay_ms(20);
    imu_require(imu_write(s, 0x12, 0x44)); // BDU + IF_INC
    imu_require(imu_write(s, 0x10, 0x3c)); // accel 52Hz, +/-8g
    imu_require(imu_write(s, 0x11, 0x5c)); // gyro 208Hz, +/-2000dps
    imu_require(imu_write(s, 0x13, 0x02));
    imu_require(imu_write(s, 0x14, 0));
    imu_require(imu_write(s, 0x15, 0));
    imu_require(imu_write(s, 0x16, 0));
    imu_require(imu_write(s, 0x18, 1));
    if (s->slot == 1) {
        imu_require(imu_write(s, 0x01, 0x40));
        imu_require(imu_write(s, 0x14, 0x80)); mp_hal_delay_ms(2);
        imu_require(imu_write(s, 0x14, 0)); mp_hal_delay_ms(2);
        imu_require(imu_mag_write(s, 0x0a, 0x80)); mp_hal_delay_ms(2);
        imu_require(imu_mag_write(s, 0x0a, 0)); mp_hal_delay_ms(2);
        imu_require(imu_mag_read(s, 0x0d, &id));
        if (id != 0xff) { mp_raise_ValueError(MP_ERROR_TEXT("unsupported magnetometer: expected QMC5883L")); }
        imu_require(imu_mag_write(s, 0x09, 0x09));
        imu_require(imu_mag_write(s, 0x0b, 0x01));
        imu_require(imu_write(s, 0x15, (0x0d << 1) | 1));
        imu_require(imu_write(s, 0x16, 0));
        imu_require(imu_write(s, 0x17, 6));
        imu_require(imu_write(s, 0x14, 0x6c));
        imu_require(imu_write(s, 0x01, 0));
    }
    mp_hal_delay_ms(20);
}
static mp_obj_t imu_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    static const mp_arg_t allowed[] = {{MP_QSTR_capture_div, MP_ARG_INT, {.u_int = 1}}};
    mp_arg_val_t v[1];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, 1, allowed, v);
    imu_foreground();
    if (v[0].u_int < 1 || v[0].u_int > 65535) { mp_raise_ValueError(MP_ERROR_TEXT("capture_div must be 1..65535")); }
    uint8_t slot = type == &smartcar_imu660rx_type ? 0 : 1;
    if (MP_STATE_PORT(smartcar_imu_owner)[slot] != MP_OBJ_NULL) { mp_raise_ValueError(MP_ERROR_TEXT("IMU chip select already owned")); }
    imu_t *s = mp_obj_malloc(imu_t, type);
    s->slot = slot; s->active = false; s->div = v[0].u_int; s->count = 0;
    s->errors = s->samples = s->mag_updates = 0; s->last_error = 0;
    memset(s->data, 0, sizeof(s->data));
    if (!imu_lock()) { mp_raise_OSError(MP_EBUSY); }
    bool had_spi = imu_spi_ready;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_hal_pin_high(imu_cs[slot]);
        mp_hal_pin_config(imu_cs[slot], MP_HAL_PIN_MODE_OUTPUT, MP_HAL_PIN_PULL_NONE, 0);
        mp_hal_pin_high(imu_cs[slot]);
        imu_spi_init();
        imu_sensor_init(s);
        MP_STATE_PORT(smartcar_imu_owner)[slot] = MP_OBJ_FROM_PTR(s);
        s->active = true;
        nlr_pop(); imu_unlock();
    } else {
        if (imu_spi_ready) { (void)imu_write(s, 0x01, 0); }
        mp_hal_pin_high(imu_cs[slot]);
        if (!had_spi && imu_spi_ready) { spi_deinit(&spi_obj[1]); imu_spi_ready = false; }
        imu_unlock(); nlr_jump(nlr.ret_val);
    }
    return MP_OBJ_FROM_PTR(s);
}
static int16_t imu_i16(const uint8_t *p) { return (int16_t)((uint16_t)p[0] | (uint16_t)p[1] << 8); }
static bool imu_sample(imu_t *s, bool force) {
    if (!s->active) { s->last_error = MP_ENODEV; return false; }
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    if (!force && ++s->count < s->div) { MICROPY_END_ATOMIC_SECTION(state); return true; }
    s->count = 0;
    MICROPY_END_ATOMIC_SECTION(state);
    if (!imu_lock()) { ++s->errors; s->last_error = MP_EBUSY; return false; }
    uint8_t raw[12], mag[6], status = 0;
    bool have_mag = false;
    bool ok = imu_write(s, 0x01, 0) && imu_read_reg(s, 0x22, raw, sizeof(raw));
    if (ok && s->slot == 1) {
        ok = imu_write(s, 0x01, 0x40) && imu_read_reg(s, 0x22, &status, 1);
        if (ok && (status & 0x08)) { ok = false; }
        if (ok && (status & 1)) { ok = imu_read_reg(s, 0x02, mag, sizeof(mag)); have_mag = ok; }
        bool restored = imu_write(s, 0x01, 0);
        ok = ok && restored;
    }
    if (ok) {
        state = MICROPY_BEGIN_ATOMIC_SECTION();
        for (size_t i = 0; i < 3; ++i) {
            s->data[i] = imu_i16(raw + 6 + 2 * i);
            s->data[i + 3] = imu_i16(raw + 2 * i);
            if (have_mag) { s->data[i + 6] = imu_i16(mag + 2 * i); }
        }
        ++s->samples; if (have_mag) { ++s->mag_updates; }
        s->last_error = 0;
        MICROPY_END_ATOMIC_SECTION(state);
    } else { ++s->errors; s->last_error = MP_EIO; }
    imu_unlock(); return ok;
}
void smartcar_imu660rx_capture_fast_obj(mp_obj_t obj) { (void)imu_sample(MP_OBJ_TO_PTR(obj), false); }
void smartcar_imu963rx_capture_fast_obj(mp_obj_t obj) { (void)imu_sample(MP_OBJ_TO_PTR(obj), false); }
static mp_obj_t imu_capture(mp_obj_t obj) {
    imu_foreground();
    imu_t *s = MP_OBJ_TO_PTR(obj);
    if (!imu_sample(s, false)) { mp_raise_OSError(s->last_error); }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(imu_capture_obj, imu_capture);
static mp_obj_t imu_get(mp_obj_t obj) {
    imu_t *s = MP_OBJ_TO_PTR(obj);
    if (!s->active) { mp_raise_OSError(MP_ENODEV); }
    mp_obj_t items[9]; size_t n = s->slot == 0 ? 6 : 9;
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    for (size_t i = 0; i < n; ++i) { items[i] = MP_OBJ_NEW_SMALL_INT(s->data[i]); }
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_obj_new_list(n, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(imu_get_obj, imu_get);
static mp_obj_t imu_read(mp_obj_t obj) {
    imu_foreground();
    imu_t *s = MP_OBJ_TO_PTR(obj);
    if (!imu_sample(s, true)) { mp_raise_OSError(s->last_error); }
    return imu_get(obj);
}
static MP_DEFINE_CONST_FUN_OBJ_1(imu_read_obj, imu_read);
static mp_obj_t imu_status(mp_obj_t obj) {
    imu_t *s = MP_OBJ_TO_PTR(obj);
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    uint32_t errors = s->errors, samples = s->samples, mag = s->mag_updates;
    int err = s->last_error;
    MICROPY_END_ATOMIC_SECTION(state);
    mp_obj_t items[] = {mp_obj_new_int_from_uint(samples), mp_obj_new_int_from_uint(errors),
        mp_obj_new_int_from_uint(mag), MP_OBJ_NEW_SMALL_INT(err)};
    return mp_obj_new_tuple(4, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(imu_status_obj, imu_status);
static mp_obj_t imu_deinit(mp_obj_t obj) {
    imu_foreground();
    imu_t *s = MP_OBJ_TO_PTR(obj);
    if (!s->active) { return mp_const_none; }
    if (!imu_lock()) { mp_raise_OSError(MP_EBUSY); }
    s->active = false;
    mp_hal_pin_high(imu_cs[s->slot]);
    if (MP_STATE_PORT(smartcar_imu_owner)[s->slot] == obj) { MP_STATE_PORT(smartcar_imu_owner)[s->slot] = MP_OBJ_NULL; }
    if (MP_STATE_PORT(smartcar_imu_owner)[0] == MP_OBJ_NULL && MP_STATE_PORT(smartcar_imu_owner)[1] == MP_OBJ_NULL) {
        spi_deinit(&spi_obj[1]); imu_spi_ready = false;
    }
    imu_unlock(); return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(imu_deinit_obj, imu_deinit);
static mp_obj_t imu_info(mp_obj_t obj) {
    imu_t *s = MP_OBJ_TO_PTR(obj);
    mp_printf(&mp_plat_print, "%s SPI2 B13/B14/B15 CS=%s div=%u active=%d\n",
        s->slot ? "IMU963RA" : "IMU660RB", s->slot ? "E4" : "B12", s->div, s->active);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(imu_info_obj, imu_info);
static mp_obj_t imu_help(size_t n, const mp_obj_t *args) {
    (void)n; (void)args;
    mp_print_str(&mp_plat_print, "IMU660RX / IMU963RX(capture_div=1): capture(), get(), read(), status(), deinit().\nOnly IMU660RB / IMU963RA chipsets supported. Raw signed16 [ax,ay,az,gx,gy,gz,(mx,my,mz)].\nread() forces capture; capture()/ticker use capture_div. status()=(samples,errors,mag_updates,last_errno).\n");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(imu_help_obj, 0, 1, imu_help);
static const mp_rom_map_elem_t imu_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_capture), MP_ROM_PTR(&imu_capture_obj)},
    {MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&imu_get_obj)},
    {MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&imu_read_obj)},
    {MP_ROM_QSTR(MP_QSTR_status), MP_ROM_PTR(&imu_status_obj)},
    {MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&imu_deinit_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&imu_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_help), MP_ROM_PTR(&imu_help_obj)},
};
static MP_DEFINE_CONST_DICT(imu_locals, imu_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_imu660rx_type, MP_QSTR_IMU660RX, MP_TYPE_FLAG_NONE,
    make_new, imu_make_new, locals_dict, &imu_locals);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_imu963rx_type, MP_QSTR_IMU963RX, MP_TYPE_FLAG_NONE,
    make_new, imu_make_new, locals_dict, &imu_locals);
