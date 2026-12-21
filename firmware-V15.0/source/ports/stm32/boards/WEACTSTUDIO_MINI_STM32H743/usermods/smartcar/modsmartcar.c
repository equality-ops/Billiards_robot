// smartcar module for the WEACT Studio STM32H743 board.
//
// This C extension provides the API documented by the NXP RT1021 smartcar
// firmware: ticker, ADC_Group and encoder. Time-critical capture operations
// execute in C; no Python objects are allocated by the fast capture paths.

#include <stdint.h>
#include <stdbool.h>

#include "py/runtime.h"
#include "py/mphal.h"
#include "py/mpstate.h"
#include "py/mperrno.h"
#include "py/nlr.h"

#include "adc.h"
#include "extint.h"
#include "pin.h"
#include "timer.h"
#include "uart.h"
#include "smartcar_extra.h"

#define SMARTCAR_TICKER_COUNT (4)
#define SMARTCAR_CAPTURE_MAX (8)
#define SMARTCAR_ADC_CHANNEL_MAX (16)
#define SMARTCAR_EXTI_COUNT (16)
// STM32H743 timers are numbered up to TIM17. Index 0 is unused.
#define SMARTCAR_TIMER_OWNER_COUNT (18)

#define SMARTCAR_ADC_PMODE0 (0)
#define SMARTCAR_ADC_PMODE1 (1)
#define SMARTCAR_ADC_PMODE2 (2)
#define SMARTCAR_ADC_PMODE3 (3)

// Forward declarations of the three public types.
static const mp_obj_type_t smartcar_ticker_type;
static const mp_obj_type_t smartcar_adc_group_type;
static const mp_obj_type_t smartcar_encoder_type;

// Objects used directly by IRQ callbacks must be visible to the GC.
MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_ticker_obj[SMARTCAR_TICKER_COUNT]);
// Shared ownership table for all smartcar objects that actively use a timer.
// This prevents an encoder and a ticker (or two tickers) from silently
// reconfiguring the same hardware timer.
MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_timer_owner[SMARTCAR_TIMER_OWNER_COUNT]);
MP_REGISTER_ROOT_POINTER(mp_obj_t smartcar_exti_encoder[SMARTCAR_EXTI_COUNT]);

// ---------------------------------------------------------------------------
// Shared helpers
// ---------------------------------------------------------------------------

mp_obj_t smartcar_timer_make(uint32_t timer_id) {
    mp_obj_t args[1] = { MP_OBJ_NEW_SMALL_INT(timer_id) };
    return MP_OBJ_TYPE_GET_SLOT(&pyb_timer_type, make_new)(&pyb_timer_type, 1, 0, args);
}

void smartcar_call_method_0(mp_obj_t object, qstr method) {
    mp_obj_t args[2];
    mp_load_method(object, method, args);
    mp_call_method_n_kw(0, 0, args);
}

static bool smartcar_encoder_timer_supported(uint8_t timer_id) {
    return timer_id == 1 || timer_id == 2 || timer_id == 3
        || timer_id == 4 || timer_id == 5 || timer_id == 8;
}

static bool smartcar_ticker_timer_supported(uint8_t timer_id) {
    // Timers physically present on STM32H743 and supported by pyb.Timer.
    // TIM9, TIM10 and TIM11 do not exist on this MCU.
    return (timer_id >= 1 && timer_id <= 8)
        || (timer_id >= 12 && timer_id <= 17);
}

mp_obj_t smartcar_timer_owner_get(uint8_t timer_id) {
    if (timer_id >= SMARTCAR_TIMER_OWNER_COUNT) {
        return MP_OBJ_NULL;
    }
    return MP_STATE_PORT(smartcar_timer_owner)[timer_id];
}

void smartcar_timer_owner_set(uint8_t timer_id, mp_obj_t owner) {
    if (timer_id < SMARTCAR_TIMER_OWNER_COUNT) {
        MP_STATE_PORT(smartcar_timer_owner)[timer_id] = owner;
    }
}

void smartcar_timer_owner_release(uint8_t timer_id, mp_obj_t owner) {
    if (timer_id < SMARTCAR_TIMER_OWNER_COUNT
        && MP_STATE_PORT(smartcar_timer_owner)[timer_id] == owner) {
        MP_STATE_PORT(smartcar_timer_owner)[timer_id] = MP_OBJ_NULL;
    }
}

// ---------------------------------------------------------------------------
// ADC_Group
// ---------------------------------------------------------------------------

typedef struct _smartcar_adc_group_obj_t {
    mp_obj_base_t base;
    uint8_t adc_id;
    uint8_t channel_count;
    const machine_pin_obj_t *pins[SMARTCAR_ADC_CHANNEL_MAX];
    uint8_t channels[SMARTCAR_ADC_CHANNEL_MAX];
    uint16_t values[SMARTCAR_ADC_CHANNEL_MAX];
} smartcar_adc_group_obj_t;

// Per-ADC defaults. PMODE3 and AVG1 are safe, conservative defaults.
static uint8_t smartcar_adc_period_mode[2] = {
    SMARTCAR_ADC_PMODE3, SMARTCAR_ADC_PMODE3
};

static uint8_t smartcar_adc_average[2] = { 1, 1 };

// Reset all smartcar state that is stored in MP_STATE_PORT whenever a new
// MicroPython VM starts.  MP_REGISTER_ROOT_POINTER storage survives a soft
// reset unless the module explicitly clears it, so without this function an
// old ticker object can remain registered after Ctrl-D/Thonny soft reboot and
// make the next main.py fail with "ticker(n) is already running".
//
// The STM32 port already calls timer_deinit() and extint_init0() around a soft
// reset, so hardware IRQ sources are stopped separately.  This function resets
// only the smartcar module's VM-visible ownership/registration state.
void smartcar_init0(void) {
    smartcar_extra_init0();
    for (size_t i = 0; i < SMARTCAR_TICKER_COUNT; ++i) {
        MP_STATE_PORT(smartcar_ticker_obj)[i] = MP_OBJ_NULL;
    }
    for (size_t i = 0; i < SMARTCAR_TIMER_OWNER_COUNT; ++i) {
        MP_STATE_PORT(smartcar_timer_owner)[i] = MP_OBJ_NULL;
    }
    for (size_t i = 0; i < SMARTCAR_EXTI_COUNT; ++i) {
        MP_STATE_PORT(smartcar_exti_encoder)[i] = MP_OBJ_NULL;
    }

    // These settings are module-level configuration, so restore the same
    // power-on defaults on every soft reset as well.
    smartcar_adc_period_mode[0] = SMARTCAR_ADC_PMODE3;
    smartcar_adc_period_mode[1] = SMARTCAR_ADC_PMODE3;
    smartcar_adc_average[0] = 1;
    smartcar_adc_average[1] = 1;
}

static ADC_TypeDef *smartcar_adc_instance(uint8_t adc_id) {
    if (adc_id == 1) {
        return ADC1;
    }
    #if defined(ADC2)
    if (adc_id == 2) {
        return ADC2;
    }
    #endif
    return NULL;
}

static uint32_t smartcar_adc_sample_time(uint8_t mode) {
    switch (mode) {
        case SMARTCAR_ADC_PMODE0:
            return ADC_SAMPLETIME_2CYCLES_5;
        case SMARTCAR_ADC_PMODE1:
            return ADC_SAMPLETIME_8CYCLES_5;
        case SMARTCAR_ADC_PMODE2:
            return ADC_SAMPLETIME_32CYCLES_5;
        default:
            return ADC_SAMPLETIME_64CYCLES_5;
    }
}

static bool smartcar_adc_average_valid(mp_int_t average) {
    return average == 1 || average == 4 || average == 8
        || average == 16 || average == 32;
}

// Fast C-only capture. This function does not allocate Python objects.
static void smartcar_adc_group_capture_fast(smartcar_adc_group_obj_t *self) {
    ADC_TypeDef *adc = smartcar_adc_instance(self->adc_id);
    uint8_t cfg_index = self->adc_id - 1;
    uint8_t average = smartcar_adc_average[cfg_index];
    uint32_t sample_time = smartcar_adc_sample_time(smartcar_adc_period_mode[cfg_index]);

    adc_config(adc, 12);
    for (size_t channel_index = 0; channel_index < self->channel_count; ++channel_index) {
        uint32_t sum = 0;
        for (size_t sample = 0; sample < average; ++sample) {
            // The STM32 port returns a 16-bit scaled ADC result. Shift it back
            // to the 12-bit range used by the reference smartcar API.
            sum += adc_config_and_read_u16(adc, self->channels[channel_index], sample_time) >> 4;
        }
        self->values[channel_index] = (sum + average / 2) / average;
    }
}

static mp_obj_t smartcar_adc_group_make_new(const mp_obj_type_t *type, size_t n_args,
    size_t n_kw, const mp_obj_t *args) {
    mp_arg_check_num(n_args, n_kw, 1, 1, false);
    mp_int_t adc_id = mp_obj_get_int(args[0]);
    if (adc_id != 1 && adc_id != 2) {
        mp_raise_ValueError(MP_ERROR_TEXT("ADC_Group id must be 1 or 2"));
    }
    if (smartcar_adc_instance(adc_id) == NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("selected ADC is not available"));
    }

    smartcar_adc_group_obj_t *self = mp_obj_malloc(smartcar_adc_group_obj_t, type);
    self->adc_id = adc_id;
    self->channel_count = 0;
    for (size_t i = 0; i < SMARTCAR_ADC_CHANNEL_MAX; ++i) {
        self->pins[i] = NULL;
        self->channels[i] = 0;
        self->values[i] = 0;
    }
    adc_config(smartcar_adc_instance(self->adc_id), 12);
    return MP_OBJ_FROM_PTR(self);
}

// Works in both forms:
//   ADC_Group.init(1, period=..., average=...)
//   adc_group.init(period=..., average=...)
static mp_obj_t smartcar_adc_group_init(size_t n_args, const mp_obj_t *pos_args, mp_map_t *kw_args) {
    enum { ARG_period, ARG_average };
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_period, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = -1} },
        { MP_QSTR_average, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = -1} },
    };

    uint8_t adc_id;
    if (mp_obj_is_type(pos_args[0], &smartcar_adc_group_type)) {
        smartcar_adc_group_obj_t *self = MP_OBJ_TO_PTR(pos_args[0]);
        adc_id = self->adc_id;
    } else {
        mp_int_t parsed_id = mp_obj_get_int(pos_args[0]);
        if (parsed_id != 1 && parsed_id != 2) {
            mp_raise_ValueError(MP_ERROR_TEXT("ADC_Group id must be 1 or 2"));
        }
        adc_id = parsed_id;
    }

    mp_arg_val_t parsed[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args - 1, pos_args + 1, kw_args,
        MP_ARRAY_SIZE(allowed_args), allowed_args, parsed);

    if (parsed[ARG_period].u_int != -1) {
        if (parsed[ARG_period].u_int < SMARTCAR_ADC_PMODE0
            || parsed[ARG_period].u_int > SMARTCAR_ADC_PMODE3) {
            mp_raise_ValueError(MP_ERROR_TEXT("invalid ADC period mode"));
        }
        smartcar_adc_period_mode[adc_id - 1] = parsed[ARG_period].u_int;
    }
    if (parsed[ARG_average].u_int != -1) {
        if (!smartcar_adc_average_valid(parsed[ARG_average].u_int)) {
            mp_raise_ValueError(MP_ERROR_TEXT("average must be AVG1/4/8/16/32"));
        }
        smartcar_adc_average[adc_id - 1] = parsed[ARG_average].u_int;
    }

    adc_config(smartcar_adc_instance(adc_id), 12);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(smartcar_adc_group_init_obj, 1, smartcar_adc_group_init);

static mp_obj_t smartcar_adc_group_addch(mp_obj_t self_in, mp_obj_t pin_in) {
    smartcar_adc_group_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->channel_count >= SMARTCAR_ADC_CHANNEL_MAX) {
        mp_raise_ValueError(MP_ERROR_TEXT("ADC_Group supports at most 16 channels"));
    }

    const machine_pin_obj_t *pin = pin_find(pin_in);
    uint8_t adc_mask = self->adc_id == 1 ? PIN_ADC1 : PIN_ADC2;
    if ((pin->adc_num & adc_mask) == 0) {
        mp_raise_msg_varg(&mp_type_ValueError,
            MP_ERROR_TEXT("Pin(%q) is not connected to ADC%d"), pin->name, self->adc_id);
    }
    for (size_t i = 0; i < self->channel_count; ++i) {
        if (self->pins[i] == pin) {
            mp_raise_msg_varg(&mp_type_ValueError,
                MP_ERROR_TEXT("Pin(%q) is already in this group"), pin->name);
        }
    }

    mp_hal_pin_config(pin, MP_HAL_PIN_MODE_ADC, MP_HAL_PIN_PULL_NONE, 0);
    self->pins[self->channel_count] = pin;
    self->channels[self->channel_count] = pin->adc_channel;
    self->values[self->channel_count] = 0;
    ++self->channel_count;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(smartcar_adc_group_addch_obj, smartcar_adc_group_addch);

static mp_obj_t smartcar_adc_group_capture(mp_obj_t self_in) {
    smartcar_adc_group_capture_fast(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_adc_group_capture_obj, smartcar_adc_group_capture);

static mp_obj_t smartcar_adc_group_get(mp_obj_t self_in) {
    smartcar_adc_group_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_obj_t result[SMARTCAR_ADC_CHANNEL_MAX];
    for (size_t i = 0; i < self->channel_count; ++i) {
        result[i] = MP_OBJ_NEW_SMALL_INT(self->values[i]);
    }
    return mp_obj_new_list(self->channel_count, result);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_adc_group_get_obj, smartcar_adc_group_get);

static mp_obj_t smartcar_adc_group_read(mp_obj_t self_in) {
    smartcar_adc_group_capture_fast(MP_OBJ_TO_PTR(self_in));
    return smartcar_adc_group_get(self_in);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_adc_group_read_obj, smartcar_adc_group_read);

static const mp_rom_map_elem_t smartcar_adc_group_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_init), MP_ROM_PTR(&smartcar_adc_group_init_obj) },
    { MP_ROM_QSTR(MP_QSTR_addch), MP_ROM_PTR(&smartcar_adc_group_addch_obj) },
    { MP_ROM_QSTR(MP_QSTR_capture), MP_ROM_PTR(&smartcar_adc_group_capture_obj) },
    { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&smartcar_adc_group_get_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&smartcar_adc_group_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_PMODE0), MP_ROM_INT(SMARTCAR_ADC_PMODE0) },
    { MP_ROM_QSTR(MP_QSTR_PMODE1), MP_ROM_INT(SMARTCAR_ADC_PMODE1) },
    { MP_ROM_QSTR(MP_QSTR_PMODE2), MP_ROM_INT(SMARTCAR_ADC_PMODE2) },
    { MP_ROM_QSTR(MP_QSTR_PMODE3), MP_ROM_INT(SMARTCAR_ADC_PMODE3) },
    { MP_ROM_QSTR(MP_QSTR_AVG1), MP_ROM_INT(1) },
    { MP_ROM_QSTR(MP_QSTR_AVG4), MP_ROM_INT(4) },
    { MP_ROM_QSTR(MP_QSTR_AVG8), MP_ROM_INT(8) },
    { MP_ROM_QSTR(MP_QSTR_AVG16), MP_ROM_INT(16) },
    { MP_ROM_QSTR(MP_QSTR_AVG32), MP_ROM_INT(32) },
};
static MP_DEFINE_CONST_DICT(smartcar_adc_group_locals, smartcar_adc_group_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    smartcar_adc_group_type,
    MP_QSTR_ADC_Group,
    MP_TYPE_FLAG_NONE,
    make_new, smartcar_adc_group_make_new,
    locals_dict, &smartcar_adc_group_locals
    );

// ---------------------------------------------------------------------------
// encoder
// ---------------------------------------------------------------------------

typedef struct _smartcar_encoder_obj_t {
    mp_obj_base_t base;
    const machine_pin_obj_t *phase_a;
    const machine_pin_obj_t *phase_b;
    const pin_af_obj_t *phase_a_af;
    const pin_af_obj_t *phase_b_af;
    bool hardware_mode;
    bool swap_direction;
    bool invert;
    uint8_t timer_id;
    uint16_t capture_div;
    uint16_t capture_counter;
    mp_obj_t timer_obj;
    TIM_HandleTypeDef *timer_handle;
    uint32_t previous_counter;
    uint8_t previous_ab;
    volatile int32_t pulse_accumulator;
    int32_t value;
} smartcar_encoder_obj_t;

static bool smartcar_pin_pair_is(const machine_pin_obj_t *phase_a,
    const machine_pin_obj_t *phase_b, const machine_pin_obj_t *pin_1,
    const machine_pin_obj_t *pin_2) {
    return (phase_a == pin_1 && phase_b == pin_2)
        || (phase_a == pin_2 && phase_b == pin_1);
}

static uint8_t smartcar_encoder_default_timer(const machine_pin_obj_t *phase_a,
    const machine_pin_obj_t *phase_b) {
    // Hardware-timer defaults for the four recommended quadrature inputs.
    if (smartcar_pin_pair_is(phase_a, phase_b, pin_A0, pin_A1)) {
        return 2;
    }
    if (smartcar_pin_pair_is(phase_a, phase_b, pin_A6, pin_A7)) {
        return 3;
    }
    if (smartcar_pin_pair_is(phase_a, phase_b, pin_C6, pin_C7)) {
        return 8;
    }
    if (smartcar_pin_pair_is(phase_a, phase_b, pin_E9, pin_E11)) {
        return 1;
    }
    return 0; // Other pin pairs keep automatic AF selection.
}

// Board-level guard called by machine.UART immediately before UART hardware
// initialisation. PC6/PC7 can be either USART6 or a timer encoder input, but
// both peripherals must never own the pins at the same time.
void smartcar_uart_init_guard(int uart_id) {
    if (uart_id != PYB_UART_6) {
        return;
    }
    for (uint8_t timer_id = 1; timer_id < SMARTCAR_TIMER_OWNER_COUNT; ++timer_id) {
        mp_obj_t owner = smartcar_timer_owner_get(timer_id);
        if (owner != MP_OBJ_NULL && owner != mp_const_none
            && mp_obj_is_type(owner, &smartcar_encoder_type)) {
            smartcar_encoder_obj_t *encoder = MP_OBJ_TO_PTR(owner);
            if (smartcar_pin_pair_is(encoder->phase_a, encoder->phase_b, pin_C6, pin_C7)) {
                mp_raise_msg(&mp_type_OSError,
                    MP_ERROR_TEXT("C6/C7 already used by smartcar encoder"));
            }
        }
    }
}

static bool smartcar_find_encoder_af(const machine_pin_obj_t *phase_a,
    const machine_pin_obj_t *phase_b, uint8_t requested_timer,
    const pin_af_obj_t **phase_a_af, const pin_af_obj_t **phase_b_af,
    uint8_t *timer_id, bool *swap_direction) {
    for (size_t a = 0; a < phase_a->num_af; ++a) {
        const pin_af_obj_t *af_a = &phase_a->af[a];
        if (af_a->fn != AF_FN_TIM || !smartcar_encoder_timer_supported(af_a->unit)
            || (requested_timer != 0 && af_a->unit != requested_timer)) {
            continue;
        }
        if (af_a->type != AF_PIN_TYPE_TIM_CH1 && af_a->type != AF_PIN_TYPE_TIM_CH2) {
            continue;
        }
        for (size_t b = 0; b < phase_b->num_af; ++b) {
            const pin_af_obj_t *af_b = &phase_b->af[b];
            if (af_b->fn != AF_FN_TIM || af_b->unit != af_a->unit) {
                continue;
            }
            bool normal = af_a->type == AF_PIN_TYPE_TIM_CH1
                && af_b->type == AF_PIN_TYPE_TIM_CH2;
            bool swapped = af_a->type == AF_PIN_TYPE_TIM_CH2
                && af_b->type == AF_PIN_TYPE_TIM_CH1;
            if (normal || swapped) {
                *phase_a_af = af_a;
                *phase_b_af = af_b;
                *timer_id = af_a->unit;
                *swap_direction = swapped;
                return true;
            }
        }
    }
    return false;
}

static mp_obj_t smartcar_encoder_exti_callback(mp_obj_t pin_in) {
    const machine_pin_obj_t *pin = MP_OBJ_TO_PTR(pin_in);
    if (pin->pin < SMARTCAR_EXTI_COUNT) {
        mp_obj_t owner = MP_STATE_PORT(smartcar_exti_encoder)[pin->pin];
        if (owner != MP_OBJ_NULL && owner != mp_const_none) {
            smartcar_encoder_obj_t *self = MP_OBJ_TO_PTR(owner);
            // Full x4 GPIO quadrature decoding for pin pairs that cannot use
            // a hardware encoder timer. Both A and B trigger on both edges.
            // Invalid two-bit transitions are ignored as noise/missed edges.
            static const int8_t transition[16] = {
                 0,  1, -1,  0,
                -1,  0,  0,  1,
                 1,  0,  0, -1,
                 0, -1,  1,  0,
            };
            uint8_t current = (mp_hal_pin_read(self->phase_a) << 1)
                | mp_hal_pin_read(self->phase_b);
            self->pulse_accumulator += transition[(self->previous_ab << 2) | current];
            self->previous_ab = current;
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_encoder_exti_callback_obj,
    smartcar_encoder_exti_callback);

static void smartcar_encoder_capture_fast(smartcar_encoder_obj_t *self) {
    ++self->capture_counter;
    if (self->capture_counter < self->capture_div) {
        return;
    }
    self->capture_counter = 0;

    int32_t delta;
    if (self->hardware_mode) {
        uint32_t current = __HAL_TIM_GET_COUNTER(self->timer_handle);
        uint64_t modulus = (uint64_t)__HAL_TIM_GET_AUTORELOAD(self->timer_handle) + 1u;
        int64_t signed_delta = (int64_t)current - (int64_t)self->previous_counter;
        int64_t half_modulus = (int64_t)(modulus / 2u);
        if (signed_delta > half_modulus) {
            signed_delta -= (int64_t)modulus;
        } else if (signed_delta < -half_modulus) {
            signed_delta += (int64_t)modulus;
        }
        delta = (int32_t)signed_delta;
        self->previous_counter = current;
        if (self->swap_direction) {
            delta = -delta;
        }
    } else {
        mp_uint_t atomic_state = MICROPY_BEGIN_ATOMIC_SECTION();
        delta = self->pulse_accumulator;
        self->pulse_accumulator = 0;
        MICROPY_END_ATOMIC_SECTION(atomic_state);
    }

    self->value = self->invert ? -delta : delta;
}

static mp_obj_t smartcar_encoder_make_new(const mp_obj_type_t *type, size_t n_args,
    size_t n_kw, const mp_obj_t *args) {
    enum { ARG_phase_a, ARG_phase_b, ARG_invert, ARG_capture_div, ARG_timer };
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_phase_a, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
        { MP_QSTR_phase_b, MP_ARG_REQUIRED | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
        { MP_QSTR_invert, MP_ARG_BOOL, {.u_bool = false} },
        { MP_QSTR_capture_div, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 1} },
        { MP_QSTR_timer, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
    };
    mp_arg_val_t parsed[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args,
        MP_ARRAY_SIZE(allowed_args), allowed_args, parsed);

    if (parsed[ARG_capture_div].u_int < 1 || parsed[ARG_capture_div].u_int > 65535) {
        mp_raise_ValueError(MP_ERROR_TEXT("capture_div must be 1..65535"));
    }

    const machine_pin_obj_t *phase_a = pin_find(parsed[ARG_phase_a].u_obj);
    const machine_pin_obj_t *phase_b = pin_find(parsed[ARG_phase_b].u_obj);
    if (phase_a == phase_b) {
        mp_raise_ValueError(MP_ERROR_TEXT("encoder pins must be different"));
    }
    // PC6/PC7 are shared by USART6 and the default TIM8 encoder. Reject the
    // encoder if UART6 is already active; machine.UART applies the reciprocal
    // check before it initialises UART6.
    if (smartcar_pin_pair_is(phase_a, phase_b, pin_C6, pin_C7)) {
        machine_uart_obj_t *uart6 =
            MP_STATE_PORT(machine_uart_obj_all)[PYB_UART_6 - 1];
        if (uart6 != NULL && uart6->is_enabled) {
            mp_raise_msg(&mp_type_OSError,
                MP_ERROR_TEXT("UART6 already uses C6/C7"));
        }
    }

    uint8_t requested_timer = smartcar_encoder_default_timer(phase_a, phase_b);
    if (parsed[ARG_timer].u_obj != mp_const_none) {
        mp_int_t timer_arg = mp_obj_get_int(parsed[ARG_timer].u_obj);
        if (timer_arg < 0 || timer_arg >= SMARTCAR_TIMER_OWNER_COUNT) {
            mp_raise_ValueError(MP_ERROR_TEXT("encoder timer must be 0, 1, 2, 3, 4, 5 or 8"));
        }
        requested_timer = timer_arg;
    }
    if (requested_timer != 0 && !smartcar_encoder_timer_supported(requested_timer)) {
        mp_raise_ValueError(MP_ERROR_TEXT("encoder timer must be 0, 1, 2, 3, 4, 5 or 8"));
    }

    smartcar_encoder_obj_t *self = mp_obj_malloc(smartcar_encoder_obj_t, type);
    self->phase_a = phase_a;
    self->phase_b = phase_b;
    self->phase_a_af = NULL;
    self->phase_b_af = NULL;
    self->hardware_mode = false;
    self->swap_direction = false;
    self->invert = parsed[ARG_invert].u_bool;
    self->timer_id = 0;
    self->capture_div = parsed[ARG_capture_div].u_int;
    self->capture_counter = 0;
    self->timer_obj = MP_OBJ_NULL;
    self->timer_handle = NULL;
    self->previous_counter = 0;
    self->previous_ab = 0;
    self->pulse_accumulator = 0;
    self->value = 0;

    if (smartcar_find_encoder_af(phase_a, phase_b, requested_timer,
        &self->phase_a_af, &self->phase_b_af, &self->timer_id,
        &self->swap_direction)) {
        mp_obj_t existing = smartcar_timer_owner_get(self->timer_id);
        if (existing != MP_OBJ_NULL && existing != mp_const_none) {
            mp_raise_msg_varg(&mp_type_OSError,
                MP_ERROR_TEXT("Timer(%d) is already used by smartcar"),
                self->timer_id);
        }

        self->timer_obj = smartcar_timer_make(self->timer_id);
        self->timer_handle = pyb_timer_get_handle(self->timer_obj);
        // MP_ARG_INT on a 32-bit MicroPython build cannot accept the unsigned
        // value 0xffffffff.  Use a signed-machine-word-safe auto-reload value
        // for 32-bit timers; capture_fast handles wrap using the actual ARR.
        uint32_t period = IS_TIM_32B_COUNTER_INSTANCE(self->timer_handle->Instance)
            ? 0x7fffffffu : 0xffffu;

        mp_obj_t init_args[6];
        mp_load_method(self->timer_obj, MP_QSTR_init, init_args);
        init_args[2] = MP_OBJ_NEW_QSTR(MP_QSTR_prescaler);
        init_args[3] = MP_OBJ_NEW_SMALL_INT(0);
        init_args[4] = MP_OBJ_NEW_QSTR(MP_QSTR_period);
        init_args[5] = mp_obj_new_int_from_uint(period);
        mp_call_method_n_kw(0, 2, init_args);

        mp_hal_pin_config(phase_a, MP_HAL_PIN_MODE_ALT, MP_HAL_PIN_PULL_UP,
            self->phase_a_af->idx);
        mp_hal_pin_config(phase_b, MP_HAL_PIN_MODE_ALT, MP_HAL_PIN_PULL_UP,
            self->phase_b_af->idx);

        TIM_Encoder_InitTypeDef config = {0};
        config.EncoderMode = TIM_ENCODERMODE_TI12;
        config.IC1Polarity = TIM_ICPOLARITY_RISING;
        config.IC1Selection = TIM_ICSELECTION_DIRECTTI;
        config.IC1Prescaler = TIM_ICPSC_DIV1;
        config.IC1Filter = 0;
        config.IC2Polarity = TIM_ICPOLARITY_RISING;
        config.IC2Selection = TIM_ICSELECTION_DIRECTTI;
        config.IC2Prescaler = TIM_ICPSC_DIV1;
        config.IC2Filter = 0;

        __HAL_TIM_DISABLE_IT(self->timer_handle, TIM_IT_UPDATE);
        if (HAL_TIM_Encoder_Init(self->timer_handle, &config) != HAL_OK) {
            mp_raise_OSError(MP_EIO);
        }
        __HAL_TIM_SET_COUNTER(self->timer_handle, 0);
        if (HAL_TIM_Encoder_Start(self->timer_handle, TIM_CHANNEL_ALL) != HAL_OK) {
            mp_raise_OSError(MP_EIO);
        }
        self->previous_counter = 0;
        self->hardware_mode = true;
        smartcar_timer_owner_set(self->timer_id, MP_OBJ_FROM_PTR(self));
    } else {
        if (requested_timer != 0) {
            mp_raise_msg_varg(&mp_type_ValueError,
                MP_ERROR_TEXT("pins do not provide TIM%d CH1/CH2"), requested_timer);
        }
        // No common hardware encoder timer pair: use both GPIO EXTI lines
        // and decode full x4 AB quadrature in the hard IRQ callback.  The V10
        // recommended third encoder is PE10/PE15, which consumes no timer and
        // therefore leaves PC6/PC7 untouched for USART6.
        if (phase_a->pin >= SMARTCAR_EXTI_COUNT || phase_b->pin >= SMARTCAR_EXTI_COUNT
            || phase_a->pin == phase_b->pin) {
            mp_raise_ValueError(MP_ERROR_TEXT("software encoder pins need different EXTI line numbers"));
        }
        mp_obj_t existing_a = MP_STATE_PORT(smartcar_exti_encoder)[phase_a->pin];
        mp_obj_t existing_b = MP_STATE_PORT(smartcar_exti_encoder)[phase_b->pin];
        if ((existing_a != MP_OBJ_NULL && existing_a != mp_const_none)
            || (existing_b != MP_OBJ_NULL && existing_b != mp_const_none)) {
            mp_raise_ValueError(MP_ERROR_TEXT("encoder EXTI line is already used"));
        }
        mp_hal_pin_config(phase_a, MP_HAL_PIN_MODE_INPUT, MP_HAL_PIN_PULL_UP, 0);
        mp_hal_pin_config(phase_b, MP_HAL_PIN_MODE_INPUT, MP_HAL_PIN_PULL_UP, 0);
        self->previous_ab = (mp_hal_pin_read(phase_a) << 1) | mp_hal_pin_read(phase_b);

        // Register both EXTI lines before publishing the GC roots.  If the
        // second line is already owned by another Pin IRQ, undo the first
        // registration so a failed constructor cannot leak a live IRQ.
        extint_register_pin(phase_a, GPIO_MODE_IT_RISING_FALLING, true,
            MP_OBJ_FROM_PTR(&smartcar_encoder_exti_callback_obj));
        nlr_buf_t nlr;
        if (nlr_push(&nlr) == 0) {
            extint_register_pin(phase_b, GPIO_MODE_IT_RISING_FALLING, true,
                MP_OBJ_FROM_PTR(&smartcar_encoder_exti_callback_obj));
            nlr_pop();
        } else {
            extint_register_pin(phase_a, GPIO_MODE_IT_RISING_FALLING, true, mp_const_none);
            nlr_jump(nlr.ret_val);
        }
        MP_STATE_PORT(smartcar_exti_encoder)[phase_a->pin] = MP_OBJ_FROM_PTR(self);
        MP_STATE_PORT(smartcar_exti_encoder)[phase_b->pin] = MP_OBJ_FROM_PTR(self);
    }

    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t smartcar_encoder_capture(mp_obj_t self_in) {
    smartcar_encoder_capture_fast(MP_OBJ_TO_PTR(self_in));
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_encoder_capture_obj, smartcar_encoder_capture);

static mp_obj_t smartcar_encoder_get(mp_obj_t self_in) {
    smartcar_encoder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_int(self->value);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_encoder_get_obj, smartcar_encoder_get);

static mp_obj_t smartcar_encoder_read(mp_obj_t self_in) {
    smartcar_encoder_capture_fast(MP_OBJ_TO_PTR(self_in));
    return smartcar_encoder_get(self_in);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_encoder_read_obj, smartcar_encoder_read);

static mp_obj_t smartcar_encoder_timer(mp_obj_t self_in) {
    smartcar_encoder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (!self->hardware_mode) {
        return mp_const_none;
    }
    return MP_OBJ_NEW_SMALL_INT(self->timer_id);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_encoder_timer_obj, smartcar_encoder_timer);

static mp_obj_t smartcar_encoder_deinit(mp_obj_t self_in) {
    smartcar_encoder_obj_t *self = MP_OBJ_TO_PTR(self_in);
    if (self->hardware_mode) {
        if (self->timer_handle != NULL) {
            HAL_TIM_Encoder_Stop(self->timer_handle, TIM_CHANNEL_ALL);
        }
        if (self->timer_obj != MP_OBJ_NULL) {
            smartcar_call_method_0(self->timer_obj, MP_QSTR_deinit);
        }
        smartcar_timer_owner_release(self->timer_id, self_in);
    } else if (self->phase_a != NULL && self->phase_b != NULL) {
        extint_register_pin(self->phase_a, GPIO_MODE_IT_RISING_FALLING, true, mp_const_none);
        extint_register_pin(self->phase_b, GPIO_MODE_IT_RISING_FALLING, true, mp_const_none);
        if (MP_STATE_PORT(smartcar_exti_encoder)[self->phase_a->pin] == self_in) {
            MP_STATE_PORT(smartcar_exti_encoder)[self->phase_a->pin] = MP_OBJ_NULL;
        }
        if (MP_STATE_PORT(smartcar_exti_encoder)[self->phase_b->pin] == self_in) {
            MP_STATE_PORT(smartcar_exti_encoder)[self->phase_b->pin] = MP_OBJ_NULL;
        }
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_encoder_deinit_obj, smartcar_encoder_deinit);

static const mp_rom_map_elem_t smartcar_encoder_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_capture), MP_ROM_PTR(&smartcar_encoder_capture_obj) },
    { MP_ROM_QSTR(MP_QSTR_get), MP_ROM_PTR(&smartcar_encoder_get_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&smartcar_encoder_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_timer), MP_ROM_PTR(&smartcar_encoder_timer_obj) },
    // Extra safety helper. It does not change the documented API.
    { MP_ROM_QSTR(MP_QSTR_deinit), MP_ROM_PTR(&smartcar_encoder_deinit_obj) },
};
static MP_DEFINE_CONST_DICT(smartcar_encoder_locals, smartcar_encoder_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    smartcar_encoder_type,
    MP_QSTR_encoder,
    MP_TYPE_FLAG_NONE,
    make_new, smartcar_encoder_make_new,
    locals_dict, &smartcar_encoder_locals
    );

// ---------------------------------------------------------------------------
// ticker
// ---------------------------------------------------------------------------

// Each start/callback replacement creates a fresh, GC-traced session in the
// foreground. Scheduled jobs retain that session, so stale work cannot call a
// new callback after stop/restart, object replacement, or callback replacement.
typedef struct _smartcar_ticker_dispatch_t {
    mp_obj_base_t base;
    mp_obj_t owner;
    mp_obj_t callback;
    uint32_t pending;
    uint32_t max_pending;
    uint32_t executed;
    uint32_t dropped;
    uint32_t cancelled;
    uint32_t schedule_full;
    uint32_t errors;
    bool hard;
    bool queued; // Remains true while the deferred callback is executing.
} smartcar_ticker_dispatch_t;

typedef struct _smartcar_ticker_obj_t {
    mp_obj_base_t base;
    uint8_t id;
    uint8_t timer_id;
    bool running;
    uint32_t tick_count;
    smartcar_ticker_dispatch_t *dispatch;
    mp_obj_t timer_obj;
    uint8_t capture_count;
    mp_obj_t captures[SMARTCAR_CAPTURE_MAX];
} smartcar_ticker_obj_t;

static const uint8_t smartcar_ticker_timer_ids[SMARTCAR_TICKER_COUNT] = {
    12, 13, 14, 6
};

static void smartcar_ticker_counter_inc(uint32_t *value) {
    if (*value != UINT32_MAX) {
        ++*value;
    }
}

// Call only inside an atomic section (or before this session is published).
static void smartcar_ticker_cancel(smartcar_ticker_dispatch_t *job) {
    if (job == NULL) {
        return;
    }
    uint32_t room = UINT32_MAX - job->cancelled;
    job->cancelled += job->pending > room ? room : job->pending;
    job->pending = 0;
}

static bool smartcar_ticker_job_active(smartcar_ticker_dispatch_t *job) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(job->owner);
    return self->running && self->dispatch == job
        && MP_STATE_PORT(smartcar_ticker_obj)[self->id] == job->owner
        && job->callback != mp_const_none;
}

static mp_obj_t smartcar_ticker_dispatch(mp_obj_t job_in);
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_dispatch_obj, smartcar_ticker_dispatch);

// Caller holds an atomic section. A full global scheduler queue does not erase
// pending work: the next timer interrupt retries. At most one queued/executing
// scheduler entry per active session; no heap allocation occurs here.
static void smartcar_ticker_enqueue(smartcar_ticker_dispatch_t *job) {
    if (job->hard || job->queued || job->pending == 0 || !smartcar_ticker_job_active(job)) {
        return;
    }
    if (mp_sched_schedule(MP_OBJ_FROM_PTR(&smartcar_ticker_dispatch_obj), MP_OBJ_FROM_PTR(job))) {
        job->queued = true;
    } else {
        smartcar_ticker_counter_inc(&job->schedule_full);
    }
}

static void smartcar_ticker_notify(smartcar_ticker_dispatch_t *job) {
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    if (job->pending < job->max_pending) {
        ++job->pending;
    } else {
        smartcar_ticker_counter_inc(&job->dropped);
    }
    smartcar_ticker_enqueue(job);
    MICROPY_END_ATOMIC_SECTION(state);
}

// Scheduler invokes this with interrupts enabled and the GC heap unlocked.
// Process just ONE notification per invocation, then requeue at the tail.
static mp_obj_t smartcar_ticker_dispatch(mp_obj_t job_in) {
    smartcar_ticker_dispatch_t *job = MP_OBJ_TO_PTR(job_in);
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    if (!smartcar_ticker_job_active(job) || job->pending == 0) {
        smartcar_ticker_cancel(job);
        job->queued = false;
        MICROPY_END_ATOMIC_SECTION(state);
        return mp_const_none;
    }
    --job->pending;
    smartcar_ticker_counter_inc(&job->executed);
    mp_obj_t callback = job->callback;
    MICROPY_END_ATOMIC_SECTION(state);

    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_call_function_1(callback, job->owner);
        nlr_pop();
    } else {
        // Disable only THIS callback session, not the C capture timer. A user
        // callback may have installed a different session before raising.
        state = MICROPY_BEGIN_ATOMIC_SECTION();
        smartcar_ticker_counter_inc(&job->errors);
        job->callback = mp_const_none;
        smartcar_ticker_cancel(job);
        job->queued = false;
        MICROPY_END_ATOMIC_SECTION(state);
        nlr_jump(nlr.ret_val); // Standard scheduler exception reporting.
    }

    state = MICROPY_BEGIN_ATOMIC_SECTION();
    job->queued = false;
    if (!smartcar_ticker_job_active(job)) {
        smartcar_ticker_cancel(job);
    } else {
        smartcar_ticker_enqueue(job);
    }
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_const_none;
}

static smartcar_ticker_dispatch_t *smartcar_ticker_new_job(mp_obj_t owner,
    mp_obj_t callback, bool hard, uint32_t max_pending) {
    smartcar_ticker_dispatch_t *job = mp_obj_malloc(smartcar_ticker_dispatch_t, &mp_type_object);
    job->owner = owner;
    job->callback = callback;
    job->pending = 0;
    job->max_pending = max_pending;
    job->executed = 0;
    job->dropped = 0;
    job->cancelled = 0;
    job->schedule_full = 0;
    job->errors = 0;
    job->hard = hard;
    job->queued = false;
    return job;
}

static mp_obj_t smartcar_ticker_irq(mp_obj_t timer_in) {
    for (size_t id = 0; id < SMARTCAR_TICKER_COUNT; ++id) {
        mp_obj_t owner = MP_STATE_PORT(smartcar_ticker_obj)[id];
        if (owner == MP_OBJ_NULL || owner == mp_const_none) {
            continue;
        }
        smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(owner);
        if (!self->running || self->timer_obj != timer_in) {
            continue;
        }

        ++self->tick_count;
        for (size_t i = 0; i < self->capture_count; ++i) {
            mp_obj_t capture = self->captures[i];
            if (mp_obj_is_type(capture, &smartcar_adc_group_type)) {
                smartcar_adc_group_capture_fast(MP_OBJ_TO_PTR(capture));
            } else if (mp_obj_is_type(capture, &smartcar_encoder_type)) {
                smartcar_encoder_capture_fast(MP_OBJ_TO_PTR(capture));
            } else if (mp_obj_is_type(capture, &smartcar_key_handler_type)) {
                smartcar_key_handler_capture_fast_obj(capture);
            } else if (mp_obj_is_type(capture, &smartcar_imu660rx_type)) {
                smartcar_imu660rx_capture_fast_obj(capture);
            } else if (mp_obj_is_type(capture, &smartcar_imu963rx_type)) {
                smartcar_imu963rx_capture_fast_obj(capture);
            } else if (mp_obj_is_type(capture, &smartcar_dl1x_type)) {
                smartcar_tof_capture_fast_obj(capture);
            }
        }
        smartcar_ticker_dispatch_t *job = self->dispatch;
        if (job != NULL && job->callback != mp_const_none) {
            if (job->hard) {
                // Explicit legacy mode: heap allocations remain forbidden.
                smartcar_ticker_counter_inc(&job->executed);
                mp_call_function_1(job->callback, owner);
            } else {
                smartcar_ticker_notify(job);
            }
        }
        break;
    }
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_irq_obj, smartcar_ticker_irq);

static mp_obj_t smartcar_ticker_make_new(const mp_obj_type_t *type, size_t n_args,
    size_t n_kw, const mp_obj_t *args) {
    enum { ARG_id, ARG_timer };
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_id, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0} },
        { MP_QSTR_timer, MP_ARG_KW_ONLY | MP_ARG_OBJ, {.u_rom_obj = MP_ROM_NONE} },
    };
    mp_arg_val_t parsed[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all_kw_array(n_args, n_kw, args,
        MP_ARRAY_SIZE(allowed_args), allowed_args, parsed);

    mp_int_t id = parsed[ARG_id].u_int;
    if (id < 0 || id >= SMARTCAR_TICKER_COUNT) {
        mp_raise_ValueError(MP_ERROR_TEXT("ticker id must be 0..3"));
    }

    mp_int_t timer_id = smartcar_ticker_timer_ids[id];
    if (parsed[ARG_timer].u_obj != mp_const_none) {
        timer_id = mp_obj_get_int(parsed[ARG_timer].u_obj);
    }
    if (timer_id < 1 || timer_id >= SMARTCAR_TIMER_OWNER_COUNT
        || !smartcar_ticker_timer_supported(timer_id)) {
        mp_raise_ValueError(MP_ERROR_TEXT("ticker timer must be 1..8 or 12..17"));
    }

    smartcar_ticker_obj_t *self = mp_obj_malloc(smartcar_ticker_obj_t, type);
    self->id = id;
    self->timer_id = timer_id;
    self->running = false;
    self->tick_count = 0;
    self->dispatch = NULL;
    self->timer_obj = smartcar_timer_make(self->timer_id);
    self->capture_count = 0;
    for (size_t i = 0; i < SMARTCAR_CAPTURE_MAX; ++i) {
        self->captures[i] = MP_OBJ_NULL;
    }
    return MP_OBJ_FROM_PTR(self);
}

static mp_obj_t smartcar_ticker_callback(size_t n_args, const mp_obj_t *args, mp_map_t *kw_args) {
    enum { ARG_hard, ARG_max_pending };
    static const mp_arg_t allowed_args[] = {
        { MP_QSTR_hard, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false} },
        { MP_QSTR_max_pending, MP_ARG_KW_ONLY | MP_ARG_INT, {.u_int = 64} },
    };
    mp_arg_val_t parsed[MP_ARRAY_SIZE(allowed_args)];
    mp_arg_parse_all(n_args - 2, args + 2, kw_args, MP_ARRAY_SIZE(allowed_args), allowed_args, parsed);
    if (parsed[ARG_max_pending].u_int < 1 || parsed[ARG_max_pending].u_int > 65535) {
        mp_raise_ValueError(MP_ERROR_TEXT("max_pending must be 1..65535"));
    }
    mp_obj_t callback = args[1];
    if (callback != mp_const_none && !mp_obj_is_callable(callback)) {
        mp_raise_TypeError(MP_ERROR_TEXT("callback must be callable or None"));
    }
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    smartcar_ticker_dispatch_t *job = smartcar_ticker_new_job(args[0], callback,
        parsed[ARG_hard].u_bool, parsed[ARG_max_pending].u_int);
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    smartcar_ticker_cancel(self->dispatch);
    self->dispatch = job;
    MICROPY_END_ATOMIC_SECTION(state);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_KW(smartcar_ticker_callback_obj, 2, smartcar_ticker_callback);

static mp_obj_t smartcar_ticker_capture_list(size_t n_args, const mp_obj_t *args) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(args[0]);
    size_t capture_count = n_args - 1;
    if (capture_count < 1 || capture_count > SMARTCAR_CAPTURE_MAX) {
        mp_raise_ValueError(MP_ERROR_TEXT("capture_list needs 1..8 objects"));
    }
    for (size_t i = 0; i < capture_count; ++i) {
        if (!mp_obj_is_type(args[i + 1], &smartcar_adc_group_type)
            && !mp_obj_is_type(args[i + 1], &smartcar_encoder_type)
            && !mp_obj_is_type(args[i + 1], &smartcar_key_handler_type)
            && !mp_obj_is_type(args[i + 1], &smartcar_imu660rx_type)
            && !mp_obj_is_type(args[i + 1], &smartcar_imu963rx_type)
            && !mp_obj_is_type(args[i + 1], &smartcar_dl1x_type)) {
            mp_raise_TypeError(MP_ERROR_TEXT("capture object must be ADC_Group, encoder, KEY_HANDLER, IMU or DL1X"));
        }
    }
    // Publish the whole list atomically: a running ticker must not see a
    // shortened list with the previous count (and dereference a NULL entry).
    uint32_t atomic = MICROPY_BEGIN_ATOMIC_SECTION();
    for (size_t i = 0; i < SMARTCAR_CAPTURE_MAX; ++i) {
        self->captures[i] = i < capture_count ? args[i + 1] : MP_OBJ_NULL;
    }
    self->capture_count = capture_count;
    MICROPY_END_ATOMIC_SECTION(atomic);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(smartcar_ticker_capture_list_obj,
    2, SMARTCAR_CAPTURE_MAX + 1, smartcar_ticker_capture_list);

static mp_obj_t smartcar_ticker_stop(mp_obj_t self_in);

static mp_obj_t smartcar_ticker_start(mp_obj_t self_in, mp_obj_t period_in) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(self_in);
    mp_int_t period_ms = mp_obj_get_int(period_in);
    if (period_ms < 1) {
        mp_raise_ValueError(MP_ERROR_TEXT("ticker period must be at least 1 ms"));
    }

    mp_obj_t existing = MP_STATE_PORT(smartcar_ticker_obj)[self->id];
    if (existing != MP_OBJ_NULL && existing != mp_const_none && existing != self_in) {
        mp_raise_msg_varg(&mp_type_OSError,
            MP_ERROR_TEXT("ticker(%d) is already running"), self->id);
    }

    mp_obj_t timer_owner = smartcar_timer_owner_get(self->timer_id);
    if (timer_owner != MP_OBJ_NULL && timer_owner != mp_const_none
        && timer_owner != self_in) {
        mp_raise_msg_varg(&mp_type_OSError,
            MP_ERROR_TEXT("Timer(%d) is already used by smartcar"), self->timer_id);
    }

    uint8_t timer_id = self->timer_id;
    uint64_t source_hz = timer_get_source_freq(timer_id);
    uint64_t total_counts = (source_hz * (uint64_t)period_ms + 500) / 1000;
    if (total_counts < 1) {
        total_counts = 1;
    }
    uint64_t prescaler_div = (total_counts + 65535) / 65536;
    if (prescaler_div < 1) {
        prescaler_div = 1;
    }
    if (prescaler_div > 65536) {
        mp_raise_ValueError(MP_ERROR_TEXT("ticker period is too large"));
    }
    uint64_t period_counts = (total_counts + prescaler_div / 2) / prescaler_div;
    if (period_counts < 1) {
        period_counts = 1;
    }
    if (period_counts > 65536) {
        period_counts = 65536;
    }

    uint32_t prescaler = prescaler_div - 1;
    uint32_t period = period_counts - 1;

    // Prepare anything that may allocate BEFORE changing the running timer.
    smartcar_ticker_dispatch_t *old = self->dispatch;
    smartcar_ticker_dispatch_t *job = smartcar_ticker_new_job(self_in,
        old == NULL ? mp_const_none : old->callback,
        old == NULL ? false : old->hard, old == NULL ? 64 : old->max_pending);
    mp_obj_t init_args[10];
    mp_load_method(self->timer_obj, MP_QSTR_init, init_args);
    init_args[2] = MP_OBJ_NEW_QSTR(MP_QSTR_prescaler);
    init_args[3] = mp_obj_new_int_from_uint(prescaler);
    init_args[4] = MP_OBJ_NEW_QSTR(MP_QSTR_period);
    init_args[5] = mp_obj_new_int_from_uint(period);
    init_args[6] = MP_OBJ_NEW_QSTR(MP_QSTR_callback);
    init_args[7] = MP_OBJ_FROM_PTR(&smartcar_ticker_irq_obj);
    init_args[8] = MP_OBJ_NEW_QSTR(MP_QSTR_hard);
    init_args[9] = mp_const_true; // C capture ALWAYS remains a hard IRQ.

    smartcar_ticker_stop(self_in);
    self->dispatch = job;
    self->tick_count = 0;
    self->running = true;
    MP_STATE_PORT(smartcar_ticker_obj)[self->id] = self_in;
    smartcar_timer_owner_set(self->timer_id, self_in);
    nlr_buf_t nlr;
    if (nlr_push(&nlr) == 0) {
        mp_call_method_n_kw(0, 4, init_args);
        nlr_pop();
    } else {
        smartcar_ticker_stop(self_in);
        nlr_jump(nlr.ret_val);
    }

    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(smartcar_ticker_start_obj, smartcar_ticker_start);

static mp_obj_t smartcar_ticker_stop(mp_obj_t self_in) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(self_in);
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    bool was_running = self->running;
    self->running = false;
    smartcar_ticker_cancel(self->dispatch);
    MICROPY_END_ATOMIC_SECTION(state);
    if (was_running) {
        smartcar_call_method_0(self->timer_obj, MP_QSTR_deinit);
    }
    if (MP_STATE_PORT(smartcar_ticker_obj)[self->id] == self_in) {
        MP_STATE_PORT(smartcar_ticker_obj)[self->id] = MP_OBJ_NULL;
    }
    smartcar_timer_owner_release(self->timer_id, self_in);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_stop_obj, smartcar_ticker_stop);

// Invalidate deferred jobs before peripheral cleanup or filesystem flush can
// service VM events. Existing motor/TOF/IMU/UART cleanup hooks remain chained.
void smartcar_ticker_deinit_all(void) {
    for (size_t i = 0; i < SMARTCAR_TICKER_COUNT; ++i) {
        mp_obj_t owner = MP_STATE_PORT(smartcar_ticker_obj)[i];
        if (owner != MP_OBJ_NULL && owner != mp_const_none) {
            smartcar_ticker_stop(owner);
        }
    }
}

static mp_obj_t smartcar_ticker_stats(mp_obj_t self_in) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(self_in);
    static const qstr keys[] = {
        MP_QSTR_ticks, MP_QSTR_pending, MP_QSTR_executed, MP_QSTR_dropped,
        MP_QSTR_cancelled, MP_QSTR_schedule_full, MP_QSTR_errors, MP_QSTR_max_pending,
        MP_QSTR_hard, MP_QSTR_queued, MP_QSTR_running, MP_QSTR_callback_enabled,
    };
    uint32_t values[MP_ARRAY_SIZE(keys)] = {0};
    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    smartcar_ticker_dispatch_t *job = self->dispatch;
    values[0] = self->tick_count;
    values[10] = self->running;
    if (job != NULL) {
        values[1] = job->pending;
        values[2] = job->executed;
        values[3] = job->dropped;
        values[4] = job->cancelled;
        values[5] = job->schedule_full;
        values[6] = job->errors;
        values[7] = job->max_pending;
        values[8] = job->hard;
        values[9] = job->queued;
        values[11] = job->callback != mp_const_none;
    }
    MICROPY_END_ATOMIC_SECTION(state);
    mp_obj_t result = mp_obj_new_dict(MP_ARRAY_SIZE(keys));
    for (size_t i = 0; i < MP_ARRAY_SIZE(keys); ++i) {
        mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(keys[i]), mp_obj_new_int_from_uint(values[i]));
    }
    return result;
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_stats_obj, smartcar_ticker_stats);

static mp_obj_t smartcar_ticker_ticks(mp_obj_t self_in) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return mp_obj_new_int_from_uint(self->tick_count);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_ticks_obj, smartcar_ticker_ticks);

static mp_obj_t smartcar_ticker_timer(mp_obj_t self_in) {
    smartcar_ticker_obj_t *self = MP_OBJ_TO_PTR(self_in);
    return MP_OBJ_NEW_SMALL_INT(self->timer_id);
}
static MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_timer_obj, smartcar_ticker_timer);

static const mp_rom_map_elem_t smartcar_ticker_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&smartcar_ticker_stats_obj) },
    { MP_ROM_QSTR(MP_QSTR_callback), MP_ROM_PTR(&smartcar_ticker_callback_obj) },
    { MP_ROM_QSTR(MP_QSTR_capture_list), MP_ROM_PTR(&smartcar_ticker_capture_list_obj) },
    { MP_ROM_QSTR(MP_QSTR_start), MP_ROM_PTR(&smartcar_ticker_start_obj) },
    { MP_ROM_QSTR(MP_QSTR_stop), MP_ROM_PTR(&smartcar_ticker_stop_obj) },
    { MP_ROM_QSTR(MP_QSTR_ticks), MP_ROM_PTR(&smartcar_ticker_ticks_obj) },
    { MP_ROM_QSTR(MP_QSTR_timer), MP_ROM_PTR(&smartcar_ticker_timer_obj) },
};
static MP_DEFINE_CONST_DICT(smartcar_ticker_locals, smartcar_ticker_locals_table);

static MP_DEFINE_CONST_OBJ_TYPE(
    smartcar_ticker_type,
    MP_QSTR_ticker,
    MP_TYPE_FLAG_NONE,
    make_new, smartcar_ticker_make_new,
    locals_dict, &smartcar_ticker_locals
    );

// ---------------------------------------------------------------------------
// Module registration
// ---------------------------------------------------------------------------

static const mp_rom_map_elem_t smartcar_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_smartcar) },
    { MP_ROM_QSTR(MP_QSTR_ticker), MP_ROM_PTR(&smartcar_ticker_type) },
    { MP_ROM_QSTR(MP_QSTR_ADC_Group), MP_ROM_PTR(&smartcar_adc_group_type) },
    { MP_ROM_QSTR(MP_QSTR_encoder), MP_ROM_PTR(&smartcar_encoder_type) },
    { MP_ROM_QSTR(MP_QSTR_MOTOR_CONTROLLER), MP_ROM_PTR(&smartcar_motor_controller_type) },
    { MP_ROM_QSTR(MP_QSTR_KEY_HANDLER), MP_ROM_PTR(&smartcar_key_handler_type) },
    { MP_ROM_QSTR(MP_QSTR_IMU660RX), MP_ROM_PTR(&smartcar_imu660rx_type) },
    { MP_ROM_QSTR(MP_QSTR_IMU963RX), MP_ROM_PTR(&smartcar_imu963rx_type) },
    { MP_ROM_QSTR(MP_QSTR_WIRELESS_UART), MP_ROM_PTR(&smartcar_wireless_uart_type) },
    { MP_ROM_QSTR(MP_QSTR_DL1X), MP_ROM_PTR(&smartcar_dl1x_type) },
    { MP_ROM_QSTR(MP_QSTR_TOF_VL53L4CD), MP_ROM_PTR(&smartcar_dl1x_type) },
    { MP_ROM_QSTR(MP_QSTR_TCA9548A), MP_ROM_PTR(&smartcar_tca9548a_type) },
};
static MP_DEFINE_CONST_DICT(smartcar_module_globals, smartcar_module_globals_table);

const mp_obj_module_t smartcar_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&smartcar_module_globals,
};

MP_REGISTER_MODULE(MP_QSTR_smartcar, smartcar_user_cmodule);