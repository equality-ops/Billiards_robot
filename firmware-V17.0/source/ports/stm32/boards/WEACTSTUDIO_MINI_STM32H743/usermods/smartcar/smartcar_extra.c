// STM32H743 smartcar additions. No allocation in key IRQ capture or PWM update.
#include <string.h>
#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mpstate.h"
#include "py/mperrno.h"
#include "pin.h"
#include "timer.h"
#include "smartcar_extra.h"

MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_motor_owner[4]);
MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_key_owner);
void smartcar_imu_init0(void);
void smartcar_wireless_init0(void);

static const machine_pin_obj_t *const motor_pwm[4] = {pin_D14, pin_E5, pin_B8, pin_B9};
static const machine_pin_obj_t *const motor_dir[4] = {pin_D15, pin_E6, pin_D3, pin_D5};
static const uint8_t motor_timers[4] = {4, 15, 16, 17};
static const machine_pin_obj_t *const key_pins[4] = {pin_C0, pin_C1, pin_C2, pin_C3};

typedef struct {
    mp_obj_base_t base;
    mp_obj_t timer_obj, channel_obj;
    TIM_HandleTypeDef *handle;
    uint8_t index, timer_id, channel;
    bool invert, active;
    int16_t duty;
} motor_t;

static void motor_apply(motor_t *self, int value) {
    // Call with IRQs masked: ticker callbacks may also change duty.
    uint32_t ch = (self->channel - 1) * 4;
    bool reverse = (value < 0) ^ self->invert;
    uint32_t mag = value < 0 ? -value : value;
    uint64_t counts = (uint64_t)self->handle->Instance->ARR + 1;
    uint64_t compare = counts * mag / 10000;
    if (compare > UINT32_MAX) {
        compare = UINT32_MAX;
    }
    // Disable this channel during a direction transition. This is NOT a
    // driver-specific dead-time or current-limited reversing controller.
    uint32_t enable = TIM_CCER_CC1E << ch;
    self->handle->Instance->CCER &= ~enable;
    mp_hal_pin_write(motor_dir[self->index], reverse);
    // ARR+1 may not fit a 16-bit CCR at full duty. Forced-active OC mode
    // implements exactly 100% without wrapping CCR to zero.
    volatile uint32_t *ccmr = self->channel <= 2
        ? &self->handle->Instance->CCMR1 : &self->handle->Instance->CCMR2;
    uint32_t mode_shift = ((self->channel - 1) & 1) * 8;
    uint32_t mode = mag == 10000 ? TIM_OCMODE_FORCED_ACTIVE : TIM_OCMODE_PWM1;
    MODIFY_REG(*ccmr, TIM_CCMR1_OC1M << mode_shift, mode << mode_shift);
    __HAL_TIM_SET_COMPARE(self->handle, ch, mag == 10000 ? 0 : (uint32_t)compare);
    // Apply preloaded CCR immediately, otherwise an old duty can survive one
    // PWM period after a direction change. The timer belongs only to us.
    self->handle->Instance->EGR = TIM_EGR_UG;
    self->handle->Instance->CCER |= enable;
    self->duty = value;
}

static void motor_off(motor_t *self) {
    if (!self->active) {
        return;
    }
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    self->active = false;
    self->handle->Instance->CCER &= ~(TIM_CCER_CC1E << ((self->channel - 1) * 4));
    // Force the output physically low, independent of PWM polarity/preload.
    mp_hal_pin_low(motor_pwm[self->index]);
    mp_hal_pin_config(motor_pwm[self->index], MP_HAL_PIN_MODE_OUTPUT, MP_HAL_PIN_PULL_NONE, 0);
    mp_hal_pin_low(motor_dir[self->index]);
    self->duty = 0;
    MICROPY_END_ATOMIC_SECTION(state);
}

// Invoked before VM teardown; do not allocate or call Python here.
void smartcar_extra_deinit_all(void) {
    smartcar_tof_deinit_all();
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    for (size_t i = 0; i < 4; ++i) {
        mp_obj_t obj = MP_STATE_PORT(smartcar_motor_owner)[i];
        if (obj != MP_OBJ_NULL) {
            motor_off(MP_OBJ_TO_PTR(obj));
        }
    }
    MICROPY_END_ATOMIC_SECTION(state);
}

void smartcar_extra_init0(void) {
    memset(MP_STATE_PORT(smartcar_motor_owner), 0, sizeof(MP_STATE_PORT(smartcar_motor_owner)));
    MP_STATE_PORT(smartcar_key_owner) = MP_OBJ_NULL;
    smartcar_imu_init0();
    smartcar_wireless_init0();
    smartcar_tof_init0();
}

static mp_obj_t motor_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    enum { A_index, A_freq, A_duty, A_invert, A_timer };
    static const mp_arg_t allowed[] = {
        {MP_QSTR_index, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0}},
        {MP_QSTR_freq, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0}},
        {MP_QSTR_duty, MP_ARG_INT, {.u_int = 0}},
        {MP_QSTR_invert, MP_ARG_BOOL, {.u_bool = false}},
        {MP_QSTR_timer, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE}},
    };
    mp_arg_val_t v[MP_ARRAY_SIZE(allowed)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, MP_ARRAY_SIZE(allowed), allowed, v);
    mp_int_t idx = v[A_index].u_int, freq = v[A_freq].u_int, duty = v[A_duty].u_int;
    if (idx < 0 || idx > 3 || freq < 1 || freq > 100000 || duty < -10000 || duty > 10000) {
        mp_raise_ValueError(MP_ERROR_TEXT("index=0..3, freq=1..100000, duty=-10000..10000"));
    }
    mp_int_t tid = v[A_timer].u_obj == mp_const_none ? motor_timers[idx] : mp_obj_get_int(v[A_timer].u_obj);
    if (tid < 1 || tid > 17) {
        mp_raise_ValueError(MP_ERROR_TEXT("invalid PWM timer"));
    }
    const pin_af_obj_t *af = pin_find_af(motor_pwm[idx], AF_FN_TIM, tid);
    if (af == NULL || af->type > AF_PIN_TYPE_TIM_CH4) {
        mp_raise_ValueError(MP_ERROR_TEXT("timer does not support this PWM pin"));
    }
    if (MP_STATE_PORT(smartcar_motor_owner)[idx] != MP_OBJ_NULL || smartcar_timer_owner_get(tid) != MP_OBJ_NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("motor index or timer already owned by smartcar"));
    }
    motor_t *self = mp_obj_malloc(motor_t, type);
    self->index = idx; self->timer_id = tid; self->channel = af->type + 1;
    self->invert = v[A_invert].u_bool; self->active = false; self->duty = 0;
    self->timer_obj = smartcar_timer_make(tid);
    self->channel_obj = MP_OBJ_NULL; self->handle = pyb_timer_get_handle(self->timer_obj);
    if (self->handle->Instance->CR1 & TIM_CR1_CEN) {
        mp_raise_ValueError(MP_ERROR_TEXT("timer already running outside smartcar"));
    }
    mp_obj_t obj = MP_OBJ_FROM_PTR(self);
    smartcar_timer_owner_set(tid, obj);
    MP_STATE_PORT(smartcar_motor_owner)[idx] = obj;
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_hal_pin_low(motor_pwm[idx]);
        mp_hal_pin_config(motor_pwm[idx], MP_HAL_PIN_MODE_OUTPUT, MP_HAL_PIN_PULL_NONE, 0);
        mp_hal_pin_low(motor_dir[idx]);
        mp_hal_pin_config(motor_dir[idx], MP_HAL_PIN_MODE_OUTPUT, MP_HAL_PIN_PULL_NONE, 0);
        mp_obj_t a[8];
        mp_load_method(self->timer_obj, MP_QSTR_init, a);
        a[2] = MP_OBJ_NEW_QSTR(MP_QSTR_freq); a[3] = mp_obj_new_int(freq);
        mp_call_method_n_kw(0, 1, a);
        mp_load_method(self->timer_obj, MP_QSTR_channel, a);
        a[2] = MP_OBJ_NEW_SMALL_INT(self->channel); a[3] = MP_OBJ_NEW_SMALL_INT(0); // pyb.Timer.PWM
        a[4] = MP_OBJ_NEW_QSTR(MP_QSTR_pin); a[5] = MP_OBJ_FROM_PTR(motor_pwm[idx]);
        a[6] = MP_OBJ_NEW_QSTR(MP_QSTR_pulse_width); a[7] = MP_OBJ_NEW_SMALL_INT(0);
        self->channel_obj = mp_call_method_n_kw(2, 2, a);
        self->active = true;
        uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
        motor_apply(self, duty);
        MICROPY_END_ATOMIC_SECTION(state);
        nlr_pop();
    } else {
        // No Python calls in rollback, so a cleanup exception cannot mask it.
        self->handle->Instance->CR1 &= ~TIM_CR1_CEN;
        self->handle->Instance->CCER &= ~(TIM_CCER_CC1E << ((self->channel - 1) * 4));
        mp_hal_pin_low(motor_pwm[idx]);
        mp_hal_pin_config(motor_pwm[idx], MP_HAL_PIN_MODE_OUTPUT, MP_HAL_PIN_PULL_NONE, 0);
        mp_hal_pin_low(motor_dir[idx]);
        smartcar_timer_owner_release(tid, obj);
        MP_STATE_PORT(smartcar_motor_owner)[idx] = MP_OBJ_NULL;
        nlr_jump(nlr.ret_val);
    }
    return obj;
}
static mp_obj_t motor_duty(size_t n_args, const mp_obj_t *args) {
    motor_t *self = MP_OBJ_TO_PTR(args[0]);
    if (!self->active) { mp_raise_OSError(MP_ENODEV); }
    if (n_args == 1) { return MP_OBJ_NEW_SMALL_INT(self->duty); }
    mp_int_t v = mp_obj_get_int(args[1]);
    if (v < -10000 || v > 10000) { mp_raise_ValueError(MP_ERROR_TEXT("duty must be -10000..10000")); }
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    motor_apply(self, v);
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(motor_duty_obj, 1, 2, motor_duty);
static mp_obj_t motor_timer(mp_obj_t obj) { return MP_OBJ_NEW_SMALL_INT(((motor_t *)MP_OBJ_TO_PTR(obj))->timer_id); }
static MP_DEFINE_CONST_FUN_OBJ_1(motor_timer_obj, motor_timer);
static mp_obj_t motor_deinit(mp_obj_t obj) {
    motor_t *self = MP_OBJ_TO_PTR(obj);
    if (MP_STATE_PORT(smartcar_motor_owner)[self->index] == obj) {
        motor_off(self);
        smartcar_call_method_0(self->timer_obj, MP_QSTR_deinit);
        smartcar_timer_owner_release(self->timer_id, obj);
        MP_STATE_PORT(smartcar_motor_owner)[self->index] = MP_OBJ_NULL;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(motor_deinit_obj, motor_deinit);
static mp_obj_t motor_info(mp_obj_t obj) {
    motor_t *s = MP_OBJ_TO_PTR(obj);
    mp_printf(&mp_plat_print, "MOTOR_CONTROLLER(%u): TIM%u CH%u duty=%d active=%d\n", s->index, s->timer_id, s->channel, s->duty, s->active);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(motor_info_obj, motor_info);
static mp_obj_t motor_help(size_t n, const mp_obj_t *args) {
    (void)n; (void)args;
    mp_print_str(&mp_plat_print, "MOTOR_CONTROLLER(index, freq, duty=0, invert=False, *, timer=None)\nindex 0:D14/D15 TIM4; 1:E5/E6 TIM15; 2:B8/D3 TIM16; 3:B9/D5 TIM17\nduty([-10000..10000]), timer(), deinit(), info(). PWM+DIR only.\n");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(motor_help_obj, 0, 1, motor_help);
static const mp_rom_map_elem_t motor_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_duty), MP_ROM_PTR(&motor_duty_obj)},
    {MP_ROM_QSTR(MP_QSTR_timer), MP_ROM_PTR(&motor_timer_obj)},
    {MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&motor_deinit_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&motor_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_help), MP_ROM_PTR(&motor_help_obj)},
    {MP_ROM_QSTR(MP_QSTR_PWM_D14_DIR_D15), MP_ROM_INT(0)},
    {MP_ROM_QSTR(MP_QSTR_PWM_E5_DIR_E6), MP_ROM_INT(1)},
    {MP_ROM_QSTR(MP_QSTR_PWM_B8_DIR_D3), MP_ROM_INT(2)},
    {MP_ROM_QSTR(MP_QSTR_PWM_B9_DIR_D5), MP_ROM_INT(3)},
};
static MP_DEFINE_CONST_DICT(motor_locals, motor_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_motor_controller_type, MP_QSTR_MOTOR_CONTROLLER, MP_TYPE_FLAG_NONE,
    make_new, motor_make_new, locals_dict, &motor_locals);

typedef struct {
    mp_obj_base_t base;
    uint32_t period, changed[4], pressed[4];
    uint8_t raw[4], stable[4], events[4];
    bool long_sent[4], active;
} key_t;
static mp_obj_t key_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {
    static const mp_arg_t allowed[] = {{MP_QSTR_period, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0}}};
    mp_arg_val_t v[1];
    mp_arg_parse_all_kw_array(n_args, n_kw, args, 1, allowed, v);
    if (v[0].u_int < 1 || v[0].u_int > 100) { mp_raise_ValueError(MP_ERROR_TEXT("period must be 1..100 ms")); }
    if (MP_STATE_PORT(smartcar_key_owner) != MP_OBJ_NULL) { mp_raise_ValueError(MP_ERROR_TEXT("KEY_HANDLER already active")); }
    key_t *s = mp_obj_malloc(key_t, type);
    s->period = v[0].u_int; s->active = true;
    uint32_t now = mp_hal_ticks_ms();
    for (size_t i = 0; i < 4; ++i) {
        mp_hal_pin_config(key_pins[i], MP_HAL_PIN_MODE_INPUT, MP_HAL_PIN_PULL_UP, 0);
        s->raw[i] = !mp_hal_pin_read(key_pins[i]); s->stable[i] = 0;
        s->changed[i] = s->pressed[i] = now; s->events[i] = 0; s->long_sent[i] = false;
    }
    MP_STATE_PORT(smartcar_key_owner) = MP_OBJ_FROM_PTR(s);
    return MP_OBJ_FROM_PTR(s);
}
void smartcar_key_handler_capture_fast_obj(mp_obj_t obj) {
    key_t *s = MP_OBJ_TO_PTR(obj);
    if (!s->active) { return; }
    uint32_t atomic = MICROPY_BEGIN_ATOMIC_SECTION();
    uint32_t now = mp_hal_ticks_ms();
    for (size_t i = 0; i < 4; ++i) {
        uint8_t raw = !mp_hal_pin_read(key_pins[i]);
        if (raw != s->raw[i]) { s->raw[i] = raw; s->changed[i] = now; }
        if (raw != s->stable[i] && (uint32_t)(now - s->changed[i]) >= 100) {
            s->stable[i] = raw;
            if (raw) { s->pressed[i] = s->changed[i]; s->long_sent[i] = false; }
            else if (!s->long_sent[i] && s->events[i] != 2) { s->events[i] = 1; }
        }
        if (s->stable[i] && raw && !s->long_sent[i] && (uint32_t)(now - s->pressed[i]) >= 500) {
            s->events[i] = 2; s->long_sent[i] = true;
        }
    }
    MICROPY_END_ATOMIC_SECTION(atomic);
}
static mp_obj_t key_capture(mp_obj_t obj) {
    if (!((key_t *)MP_OBJ_TO_PTR(obj))->active) { mp_raise_OSError(MP_ENODEV); }
    smartcar_key_handler_capture_fast_obj(obj); return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(key_capture_obj, key_capture);
static mp_obj_t key_get(mp_obj_t obj) {
    key_t *s = MP_OBJ_TO_PTR(obj);
    if (!s->active) { mp_raise_OSError(MP_ENODEV); }
    mp_obj_t items[4];
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    for (size_t i = 0; i < 4; ++i) { items[i] = MP_OBJ_NEW_SMALL_INT(s->events[i]); }
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_obj_new_list(4, items);
}
static MP_DEFINE_CONST_FUN_OBJ_1(key_get_obj, key_get);
static mp_obj_t key_read(mp_obj_t obj) { key_capture(obj); return key_get(obj); }
static MP_DEFINE_CONST_FUN_OBJ_1(key_read_obj, key_read);
static mp_obj_t key_clear(size_t n, const mp_obj_t *args) {
    key_t *s = MP_OBJ_TO_PTR(args[0]);
    if (!s->active) { mp_raise_OSError(MP_ENODEV); }
    mp_int_t idx = n == 1 ? 0 : mp_obj_get_int(args[1]);
    if ((n > 1 && idx < 1) || idx > 4) { mp_raise_ValueError(MP_ERROR_TEXT("key index must be 1..4")); }
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    for (size_t i = 0; i < 4; ++i) {
        if ((idx == 0 || idx == (mp_int_t)i + 1) && !(s->stable[i] && s->long_sent[i])) { s->events[i] = 0; }
    }
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(key_clear_obj, 1, 2, key_clear);
static mp_obj_t key_period(mp_obj_t obj) { return mp_obj_new_int_from_uint(((key_t *)MP_OBJ_TO_PTR(obj))->period); }
static MP_DEFINE_CONST_FUN_OBJ_1(key_period_obj, key_period);
static mp_obj_t key_deinit(mp_obj_t obj) {
    key_t *s = MP_OBJ_TO_PTR(obj); s->active = false;
    if (MP_STATE_PORT(smartcar_key_owner) == obj) { MP_STATE_PORT(smartcar_key_owner) = MP_OBJ_NULL; }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(key_deinit_obj, key_deinit);
static mp_obj_t key_info(mp_obj_t obj) {
    key_t *s = MP_OBJ_TO_PTR(obj);
    mp_printf(&mp_plat_print, "KEY_HANDLER PC0/1/2/3 active-low, period=%u ms, active=%d\n", (unsigned)s->period, s->active);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(key_info_obj, key_info);
static mp_obj_t key_help(size_t n, const mp_obj_t *args) {
    (void)n; (void)args;
    mp_print_str(&mp_plat_print, "KEY_HANDLER(period_ms): capture(), get(), read(), clear([1..4]), get_period(), deinit().\n0=none, 1=short-release, 2=long. Debounce=100ms, long=500ms. clear() keeps held long presses.\n");
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(key_help_obj, 0, 1, key_help);
static const mp_rom_map_elem_t key_locals_table[] = {
    {MP_ROM_QSTR(MP_QSTR_capture), MP_ROM_PTR(&key_capture_obj)},
    {MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&key_get_obj)},
    {MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&key_read_obj)},
    {MP_ROM_QSTR(MP_QSTR_clear), MP_ROM_PTR(&key_clear_obj)},
    {MP_ROM_QSTR(MP_QSTR_get_period), MP_ROM_PTR(&key_period_obj)},
    {MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&key_deinit_obj)},
    {MP_ROM_QSTR(MP_QSTR_info), MP_ROM_PTR(&key_info_obj)},
    {MP_ROM_QSTR(MP_QSTR_help), MP_ROM_PTR(&key_help_obj)},
};
static MP_DEFINE_CONST_DICT(key_locals, key_locals_table);
MP_DEFINE_CONST_OBJ_TYPE(smartcar_key_handler_type, MP_QSTR_KEY_HANDLER, MP_TYPE_FLAG_NONE,
    make_new, key_make_new, locals_dict, &key_locals);

// The reference PDF imports these classes from seekfree. Share the exact same
// C types with smartcar: ownership and ticker type checks remain identical.
static const mp_rom_map_elem_t seekfree_globals_table[] = {
    {MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_seekfree)},
    {MP_ROM_QSTR(MP_QSTR_MOTOR_CONTROLLER), MP_ROM_PTR(&smartcar_motor_controller_type)},
    {MP_ROM_QSTR(MP_QSTR_KEY_HANDLER), MP_ROM_PTR(&smartcar_key_handler_type)},
    {MP_ROM_QSTR(MP_QSTR_IMU660RX), MP_ROM_PTR(&smartcar_imu660rx_type)},
    {MP_ROM_QSTR(MP_QSTR_IMU963RX), MP_ROM_PTR(&smartcar_imu963rx_type)},
    {MP_ROM_QSTR(MP_QSTR_WIRELESS_UART), MP_ROM_PTR(&smartcar_wireless_uart_type)},
    {MP_ROM_QSTR(MP_QSTR_DL1X), MP_ROM_PTR(&smartcar_dl1x_type)},
    {MP_ROM_QSTR(MP_QSTR_TCA9548A), MP_ROM_PTR(&smartcar_tca9548a_type)},
};
static MP_DEFINE_CONST_DICT(seekfree_globals, seekfree_globals_table);
const mp_obj_module_t seekfree_module = {
    .base = {&mp_type_module},
    .globals = (mp_obj_dict_t *)&seekfree_globals,
};
MP_REGISTER_MODULE(MP_QSTR_seekfree, seekfree_module);
