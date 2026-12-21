/* SPDX-License-Identifier: GPL-3.0-or-later
 * Sensor initialisation / protocol reference: SEEKFREE RT1064 library.
 * Copyright (c) 2022 SEEKFREE.
 * STM32H743/MicroPython adaptation: 2026-09-19.
 * See LICENSE-Seekfree-GPL-3.0.txt and THIRD_PARTY_NOTICES.txt.
 * Distributed without warranty; see the accompanying license.
 */
// Wireless UART transport and Seekfree Assistant framing (little endian IEEE754).
#include <string.h>
#include "py/runtime.h"
#include "py/objstr.h"
#include "py/mphal.h"
#include "py/mpstate.h"
#include "py/mperrno.h"
#include "extmod/modmachine.h"
#include "uart.h"
#include "smartcar_extra.h"

MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_wireless_owner[2]);
typedef struct {
    mp_obj_base_t base;
    mp_obj_t uart_obj;
    uint8_t slot, uart_id, used, frame[8], flags[8];
    float values[8];
    bool active;
} wireless_t;
void smartcar_wireless_init0(void) {
    memset(MP_STATE_PORT(smartcar_wireless_owner), 0, sizeof(MP_STATE_PORT(smartcar_wireless_owner)));
}
static machine_uart_obj_t *wireless_check(wireless_t *s) {
    if (!s->active || MP_STATE_PORT(smartcar_wireless_owner)[s->slot] != MP_OBJ_FROM_PTR(s)) {
        mp_raise_OSError(MP_ENODEV);
    }
    machine_uart_obj_t *uart = MP_OBJ_TO_PTR(s->uart_obj);
    if (!uart->is_enabled || uart->char_width != CHAR_WIDTH_8BIT) { mp_raise_OSError(MP_ENODEV); }
    return uart;
}
static void wireless_foreground(void) {
    if (__get_IPSR() || __get_PRIMASK()) {
        mp_raise_msg(&mp_type_RuntimeError, MP_ERROR_TEXT("WIRELESS_UART methods require foreground context"));
    }
}
static mp_obj_t wireless_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    static const mp_arg_t allowed[] = {
        {MP_QSTR_baudrate, MP_ARG_INT, {.u_int = 460800}},
        {MP_QSTR_uart, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 3}},
    };
    mp_arg_val_t v[2];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, 2, allowed, v);
    wireless_foreground();
    if (v[1].u_int != 3 && v[1].u_int != 7) { mp_raise_ValueError(MP_ERROR_TEXT("uart must be 3 (D8/D9) or 7 (E8/E7)")); }
    if (v[0].u_int < 1200 || v[0].u_int > 3000000) { mp_raise_ValueError(MP_ERROR_TEXT("baudrate must be 1200..3000000")); }
    uint8_t slot = v[1].u_int == 3 ? 0 : 1;
    if (MP_STATE_PORT(smartcar_wireless_owner)[slot] != MP_OBJ_NULL) { mp_raise_ValueError(MP_ERROR_TEXT("wireless UART already active")); }
    machine_uart_obj_t *existing = MP_STATE_PORT(machine_uart_obj_all)[v[1].u_int - 1];
    if (existing != NULL && existing->is_enabled) {
        mp_raise_ValueError(MP_ERROR_TEXT("UART already enabled by native driver; deinit it first"));
    }
    wireless_t *s = mp_obj_malloc(wireless_t, type);
    s->slot = slot; s->uart_id = v[1].u_int; s->used = 0; s->active = false;
    memset(s->flags, 0, sizeof(s->flags)); memset(s->values, 0, sizeof(s->values));
    mp_obj_t a[] = {MP_OBJ_NEW_SMALL_INT(s->uart_id), mp_obj_new_int(v[0].u_int),
        MP_OBJ_NEW_QSTR(MP_QSTR_timeout), MP_OBJ_NEW_SMALL_INT(0),
        MP_OBJ_NEW_QSTR(MP_QSTR_rxbuf), MP_OBJ_NEW_SMALL_INT(1024)};
    s->uart_obj = MP_OBJ_TYPE_GET_SLOT(&machine_uart_type, make_new)(&machine_uart_type, 2, 2, a);
    s->active = true;
    MP_STATE_PORT(smartcar_wireless_owner)[slot] = MP_OBJ_FROM_PTR(s);
    return MP_OBJ_FROM_PTR(s);
}
static mp_obj_t wireless_send(wireless_t *s, const void *buf, size_t len) {
    wireless_foreground();
    machine_uart_obj_t *uart = wireless_check(s);
    int err = 0;
    size_t sent = uart_tx_data(uart, buf, len, &err);
    if (err != 0) { mp_raise_OSError(err); }
    return mp_obj_new_int_from_uint(sent);
}
static mp_obj_t wireless_send_str(mp_obj_t obj, mp_obj_t text) {
    size_t len;
    const char *buf = mp_obj_str_get_data(text, &len);
    return wireless_send(MP_OBJ_TO_PTR(obj), buf, len);
}
static MP_DEFINE_CONST_FUN_OBJ_2(wireless_send_str_obj, wireless_send_str);
static mp_obj_t wireless_send_bytes(mp_obj_t obj, mp_obj_t buf_obj, mp_obj_t length) {
    mp_buffer_info_t buf; mp_get_buffer_raise(buf_obj, &buf, MP_BUFFER_READ);
    mp_int_t n = mp_obj_get_int(length);
    if (n < 0 || (size_t)n > buf.len) { mp_raise_ValueError(MP_ERROR_TEXT("length outside buffer")); }
    return wireless_send(MP_OBJ_TO_PTR(obj), buf.buf, n);
}
static MP_DEFINE_CONST_FUN_OBJ_3(wireless_send_bytes_obj, wireless_send_bytes);
static mp_obj_t wireless_receive(mp_obj_t obj, mp_obj_t buf_obj, mp_obj_t length) {
    wireless_foreground();
    wireless_t *s = MP_OBJ_TO_PTR(obj); machine_uart_obj_t *uart = wireless_check(s);
    mp_buffer_info_t buf; mp_get_buffer_raise(buf_obj, &buf, MP_BUFFER_WRITE);
    mp_int_t n = mp_obj_get_int(length);
    if (n < 0 || (size_t)n > buf.len) { mp_raise_ValueError(MP_ERROR_TEXT("length outside buffer")); }
    size_t count = 0;
    while (count < (size_t)n && uart_rx_any(uart)) { ((uint8_t *)buf.buf)[count++] = uart_rx_char(uart); }
    return mp_obj_new_int_from_uint(count);
}
static MP_DEFINE_CONST_FUN_OBJ_3(wireless_receive_obj, wireless_receive);
static void put_float(uint8_t *p, float f) {
    uint32_t u; memcpy(&u, &f, sizeof(u));
    for (size_t i = 0; i < 4; ++i) { p[i] = (uint8_t)(u >> (8 * i)); }
}
static float get_float(const uint8_t *p) {
    uint32_t u = (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24;
    float f; memcpy(&f, &u, sizeof(f)); return f;
}
static mp_obj_t wireless_scope(size_t n, const mp_obj_t *args) {
    uint8_t frame[36] = {0xaa, 0, 0, 0};
    size_t channels = n - 1, len = 4 + 4 * channels;
    frame[1] = 0x10 | channels; frame[3] = len;
    for (size_t i = 0; i < channels; ++i) { put_float(&frame[4 + 4 * i], (float)mp_obj_get_float(args[i + 1])); }
    uint8_t sum = 0;
    for (size_t i = 0; i < len; ++i) { sum += frame[i]; }
    frame[2] = sum;
    return wireless_send(MP_OBJ_TO_PTR(args[0]), frame, len);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(wireless_scope_obj, 2, 9, wireless_scope);
static void wireless_parse_byte(wireless_t *s, uint8_t b) {
    s->frame[s->used++] = b;
    // Sliding window: do not discard a new header inside a corrupted frame.
    while (s->used != 0) {
        if (s->frame[0] != 0x55 || (s->used >= 2 && s->frame[1] != 0x20)
            || (s->used >= 3 && (s->frame[2] < 1 || s->frame[2] > 8))) {
            --s->used; memmove(s->frame, s->frame + 1, s->used); continue;
        }
        if (s->used < 8) { return; }
        uint8_t sum = 0;
        for (size_t i = 0; i < 8; ++i) { if (i != 3) { sum += s->frame[i]; } }
        if (sum == s->frame[3]) {
            size_t channel = s->frame[2] - 1;
            s->values[channel] = get_float(s->frame + 4); s->flags[channel] = 1; s->used = 0; return;
        }
        --s->used; memmove(s->frame, s->frame + 1, s->used);
    }
}
static mp_obj_t wireless_analysis(mp_obj_t obj) {
    wireless_foreground();
    wireless_t *s = MP_OBJ_TO_PTR(obj); machine_uart_obj_t *uart = wireless_check(s);
    size_t budget = uart_rx_any(uart);
    if (budget > 1024) { budget = 1024; }
    while (budget-- && uart_rx_any(uart)) { wireless_parse_byte(s, uart_rx_char(uart)); }
    mp_obj_t items[8];
    for (size_t i = 0; i < 8; ++i) { items[i] = MP_OBJ_NEW_SMALL_INT(s->flags[i]); }
    mp_obj_t result = mp_obj_new_list(8, items);
    memset(s->flags, 0, sizeof(s->flags)); return result;
}
static MP_DEFINE_CONST_FUN_OBJ_1(wireless_analysis_obj, wireless_analysis);
static mp_obj_t wireless_data(mp_obj_t obj) {
    wireless_foreground();
    wireless_t *s = MP_OBJ_TO_PTR(obj); wireless_check(s);
    mp_obj_t items[8];
    for (size_t i = 0; i < 8; ++i) { items[i] = mp_obj_new_float(s->values[i]); }
    return mp_obj_new_list(8, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(wireless_data_obj, wireless_data);
static mp_obj_t wireless_ccd(mp_obj_t obj, mp_obj_t index) {
    (void)obj; (void)index;
    mp_raise_NotImplementedError(MP_ERROR_TEXT("CCD capture/buffer provider is not implemented on this board"));
}
static MP_DEFINE_CONST_FUN_OBJ_2(wireless_ccd_obj, wireless_ccd);
static mp_obj_t wireless_uart(mp_obj_t obj) { return MP_OBJ_NEW_SMALL_INT(((wireless_t *)MP_OBJ_TO_PTR(obj))->uart_id); }
static MP_DEFINE_CONST_FUN_OBJ_1(wireless_uart_obj, wireless_uart);
static mp_obj_t wireless_deinit(mp_obj_t obj) {
    wireless_foreground();
    wireless_t *s = MP_OBJ_TO_PTR(obj);
    if (MP_STATE_PORT(smartcar_wireless_owner)[s->slot] == obj) {
        uart_deinit(MP_OBJ_TO_PTR(s->uart_obj));
        MP_STATE_PORT(smartcar_wireless_owner)[s->slot] = MP_OBJ_NULL;
    }
    s->active = false; return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(wireless_deinit_obj, wireless_deinit);
static mp_obj_t wireless_info(mp_obj_t obj) {
    wireless_t *s = MP_OBJ_TO_PTR(obj);
    mp_printf(&mp_plat_print, "WIRELESS_UART UART%u, active=%d, RX parser pending=%u\n", s->uart_id, s->active, s->used);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(wireless_info_obj, wireless_info);
static mp_obj_t wireless_help(size_t n, const mp_obj_t *args) {
    (void)n; (void)args;
    mp_print_str(&mp_plat_print, "WIRELESS_UART(baudrate=460800, *, uart=3): UART3 D8/D9 or UART7 E8/E7\nsend_str(str), send_bytearray(buf,n), receive_bytearray(buf,n), send_oscilloscope(d1,...,d8),\ndata_analysis(), get_data(), uart(), deinit(), info(). Foreground only; CCD unsupported.\n");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(wireless_help_obj, 0, 1, wireless_help);
static const mp_rom_map_elem_t wireless_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_send_str), MP_ROM_PTR(&wireless_send_str_obj)},
    {MP_ROM_QSTR(MP_QSTR_send_bytearray), MP_ROM_PTR(&wireless_send_bytes_obj)},
    {MP_ROM_QSTR(MP_QSTR_receive_bytearray), MP_ROM_PTR(&wireless_receive_obj)},
    {MP_ROM_QSTR(MP_QSTR_send_oscilloscope), MP_ROM_PTR(&wireless_scope_obj)},
    {MP_ROM_QSTR(MP_QSTR_send_ccd_image), MP_ROM_PTR(&wireless_ccd_obj)},
    {MP_ROM_QSTR(MP_QSTR_data_analysis), MP_ROM_PTR(&wireless_analysis_obj)},
    {MP_ROM_QSTR(MP_QSTR_get_data), MP_ROM_PTR(&wireless_data_obj)},
    {MP_ROM_QSTR(MP_QSTR_uart), MP_ROM_PTR(&wireless_uart_obj)},
    {MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&wireless_deinit_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&wireless_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_help), MP_ROM_PTR(&wireless_help_obj)},
};
static MP_DEFINE_CONST_DICT(wireless_locals, wireless_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_wireless_uart_type, MP_QSTR_WIRELESS_UART, MP_TYPE_FLAG_NONE,
    make_new, wireless_make_new, locals_dict, &wireless_locals);
