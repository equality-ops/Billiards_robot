/*
 * Board-specific helpers for WEACTSTUDIO_MINI_STM32H743.
 *
 * Exposes machine.pinmap([group]) so a beginner can query the fixed peripheral
 * allocation compiled into this firmware.  The actual Pin/UART/SPI/I2C/ADC/PWM
 * implementations remain the native STM32 MicroPython machine classes.
 */

#include <string.h>

#include "py/runtime.h"

// The PWM ALL group currently contains more than 40 entries. Keep enough
// headroom for future board aliases while bounding the temporary stack array.
#define MACHINE_BOARD_MAX_TUPLE_ITEMS (64)

static mp_obj_t machine_board_make_tuple(const char *const *items, size_t len) {
    if (len > MACHINE_BOARD_MAX_TUPLE_ITEMS) {
        mp_raise_ValueError(MP_ERROR_TEXT("pin map tuple too large"));
    }
    mp_obj_t values[MACHINE_BOARD_MAX_TUPLE_ITEMS];
    for (size_t i = 0; i < len; ++i) {
        values[i] = mp_obj_new_str(items[i], strlen(items[i]));
    }
    return mp_obj_new_tuple(len, values);
}

static void machine_board_dict_tuple(mp_obj_t dict, const char *key, const char *const *items, size_t len) {
    mp_obj_dict_store(
        dict,
        mp_obj_new_str(key, strlen(key)),
        machine_board_make_tuple(items, len));
}

static mp_obj_t machine_board_pin_map(void) {
    // All GPIO names exported by this board's pins.csv, grouped by port.
    // A pin can only have one active function at a time; consult RESERVED before use.
    static const char *const porta[] = {
        "A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7",
        "A8", "A9", "A10", "A11", "A12", "A15",
    };
    static const char *const portb[] = {
        "B0", "B1", "B2", "B3", "B4", "B5", "B6", "B7",
        "B8", "B9", "B10", "B11", "B12", "B13", "B14", "B15",
    };
    static const char *const portc[] = {
        "C0", "C1", "C2", "C3", "C4", "C5", "C6", "C7",
        "C8", "C9", "C10", "C11", "C12", "C13", "C14", "C15",
    };
    static const char *const portd[] = {
        "D0", "D1", "D2", "D3", "D4", "D5", "D6", "D7",
        "D8", "D9", "D10", "D11", "D12", "D13", "D14", "D15",
    };
    static const char *const porte[] = {
        "E0", "E1", "E2", "E3", "E4", "E5", "E6", "E7",
        "E8", "E9", "E10", "E11", "E12", "E13", "E14", "E15",
    };
    static const char *const special[] = {"KEY_1=C13", "LED_BLUE=E3"};
    mp_obj_t dict = mp_obj_new_dict(6);
    machine_board_dict_tuple(dict, "PORTA", porta, MP_ARRAY_SIZE(porta));
    machine_board_dict_tuple(dict, "PORTB", portb, MP_ARRAY_SIZE(portb));
    machine_board_dict_tuple(dict, "PORTC", portc, MP_ARRAY_SIZE(portc));
    machine_board_dict_tuple(dict, "PORTD", portd, MP_ARRAY_SIZE(portd));
    machine_board_dict_tuple(dict, "PORTE", porte, MP_ARRAY_SIZE(porte));
    machine_board_dict_tuple(dict, "SPECIAL", special, MP_ARRAY_SIZE(special));
    return dict;
}
static mp_obj_t machine_board_uart_map(void) {
    // Tuple order: (TX, RX).  Names match the STM32 hardware peripheral number.
    static const char *const uart1[] = {"A9", "A10"};
    static const char *const uart2[] = {"A2", "A3"};
    static const char *const uart3[] = {"D8", "D9"};
    static const char *const uart4[] = {"D1", "D0"};
    static const char *const uart5[] = {"B13", "B12"};
    static const char *const uart6[] = {"C6", "C7"};
    static const char *const uart7[] = {"E8", "E7"};
    static const char *const uart8[] = {"E1", "E0"};
    mp_obj_t dict = mp_obj_new_dict(8);
    machine_board_dict_tuple(dict, "UART1", uart1, MP_ARRAY_SIZE(uart1));
    machine_board_dict_tuple(dict, "UART2", uart2, MP_ARRAY_SIZE(uart2));
    machine_board_dict_tuple(dict, "UART3", uart3, MP_ARRAY_SIZE(uart3));
    machine_board_dict_tuple(dict, "UART4", uart4, MP_ARRAY_SIZE(uart4));
    machine_board_dict_tuple(dict, "UART5", uart5, MP_ARRAY_SIZE(uart5));
    machine_board_dict_tuple(dict, "UART6", uart6, MP_ARRAY_SIZE(uart6));
    machine_board_dict_tuple(dict, "UART7", uart7, MP_ARRAY_SIZE(uart7));
    machine_board_dict_tuple(dict, "UART8", uart8, MP_ARRAY_SIZE(uart8));
    return dict;
}

static mp_obj_t machine_board_spi_map(void) {
    // Tuple order: (SCK, MOSI, MISO, NSS/CS).
    static const char *const spi1[] = {"B3", "D7", "B4", "D6", "RESERVED:board SPI flash"};
    static const char *const spi2[] = {"B13", "B15", "B14", "B12"};
    static const char *const spi3[] = {"B3", "B5", "B4", "A4", "RESERVED:shares board resources"};
    static const char *const spi4[] = {"E12", "E14", "E13", "E4"};
    mp_obj_t dict = mp_obj_new_dict(4);
    machine_board_dict_tuple(dict, "SPI1", spi1, MP_ARRAY_SIZE(spi1));
    machine_board_dict_tuple(dict, "SPI2", spi2, MP_ARRAY_SIZE(spi2));
    machine_board_dict_tuple(dict, "SPI3", spi3, MP_ARRAY_SIZE(spi3));
    machine_board_dict_tuple(dict, "SPI4", spi4, MP_ARRAY_SIZE(spi4));
    return dict;
}

static mp_obj_t machine_board_i2c_map(void) {
    // Tuple order: (SCL, SDA).
    static const char *const i2c1[] = {"B8", "B9"};
    static const char *const i2c2[] = {"B10", "B11"};
    mp_obj_t dict = mp_obj_new_dict(2);
    machine_board_dict_tuple(dict, "I2C1", i2c1, MP_ARRAY_SIZE(i2c1));
    machine_board_dict_tuple(dict, "I2C2", i2c2, MP_ARRAY_SIZE(i2c2));
    return dict;
}

static mp_obj_t machine_board_adc_map(void) {
    static const char *const pins[] = {
        "A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7",
        "B0", "B1", "C0", "C1", "C2", "C3", "C4", "C5",
    };
    return machine_board_make_tuple(pins, MP_ARRAY_SIZE(pins));
}

static mp_obj_t machine_board_pwm_map(void) {
    // PWM0/PWM1 use TIM4 CH3/CH4; unavailable while MOTOR0 owns TIM4.
    // The ALL tuple lists every board pin with a normal TIMx_CH1..CH4 AF.
    static const char *const recommended[] = {"PWM0=D14", "PWM1=D15", "CONFLICT:MOTOR0/TIM4; do not use simultaneously"};
    static const char *const all[] = {
        "A0", "A1", "A2", "A3", "A5", "A6", "A7", "A8", "A9", "A10", "A11", "A15",
        "B0", "B1", "B3", "B4", "B5", "B6", "B7", "B8", "B9", "B10", "B11", "B13", "B14", "B15",
        "C6", "C7", "C8", "C9", "D12", "D13", "D14", "D15",
        "E5", "E6", "E8", "E9", "E10", "E11", "E12", "E13", "E14",
    };
    mp_obj_t dict = mp_obj_new_dict(2);
    machine_board_dict_tuple(dict, "RECOMMENDED", recommended, MP_ARRAY_SIZE(recommended));
    machine_board_dict_tuple(dict, "ALL", all, MP_ARRAY_SIZE(all));
    return dict;
}

static mp_obj_t machine_board_reserved_map(void) {
    static const char *const pins[] = {
        "A11=USB_DM", "A12=USB_DP", "A13=SWDIO", "A14=SWCLK",
        "B2=QSPI_CLK", "B3=SPI_FLASH_SCK", "B4=SPI_FLASH_MISO", "B6=QSPI_CS",
        "C8=SD_D0", "C9=SD_D1", "C10=SD_D2", "C11=SD_D3", "C12=SD_CK",
        "D2=SD_CMD", "D4=SD_DETECT", "D6=SPI_FLASH_CS", "D7=SPI_FLASH_MOSI",
        "D11=QSPI_D0", "D12=QSPI_D1", "D13=QSPI_D3", "E2=QSPI_D2",
        "E3=LED_BLUE", "C13=KEY_1",
    };
    return machine_board_make_tuple(pins, MP_ARRAY_SIZE(pins));
}


// V10 smartcar allocations are conditional on constructing the corresponding
// object. They are not a global pin/resource-lock manager for native drivers.
static mp_obj_t machine_board_motor_map(void) {
    static const char *const m0[] = {"PWM=D14", "DIR=D15", "TIM4_CH3", "conflicts PWM0/PWM1"};
    static const char *const m1[] = {"PWM=E5", "DIR=E6", "TIM15_CH1", "ticker(3) moved to TIM6", "conflicts SPI4 on E5/E6"};
    static const char *const m2[] = {"PWM=B8", "DIR=D3", "TIM16_CH1", "conflicts I2C1/FDCAN1"};
    static const char *const m3[] = {"PWM=B9", "DIR=D5", "TIM17_CH1", "conflicts I2C1/FDCAN1"};
    mp_obj_t d = mp_obj_new_dict(4);
    machine_board_dict_tuple(d, "MOTOR0", m0, MP_ARRAY_SIZE(m0));
    machine_board_dict_tuple(d, "MOTOR1", m1, MP_ARRAY_SIZE(m1));
    machine_board_dict_tuple(d, "MOTOR2", m2, MP_ARRAY_SIZE(m2));
    machine_board_dict_tuple(d, "MOTOR3", m3, MP_ARRAY_SIZE(m3));
    return d;
}
static mp_obj_t machine_board_encoder_map(void) {
    static const char *const e0[] = {"A=A0", "B=A1", "TIM2_CH1/CH2", "hardware x4"};
    static const char *const e1[] = {"A=A6", "B=A7", "TIM3_CH1/CH2", "hardware x4"};
    static const char *const e2[] = {"A=E10", "B=E15", "EXTI10/EXTI15", "software x4", "timer()=None"};
    static const char *const e3[] = {"A=E9", "B=E11", "TIM1_CH1/CH2", "hardware x4"};
    static const char *const uart6[] = {"C6/C7 reserved for UART6", "smartcar encoder rejects this pair"};
    mp_obj_t d = mp_obj_new_dict(5);
    machine_board_dict_tuple(d, "ENCODER0", e0, MP_ARRAY_SIZE(e0));
    machine_board_dict_tuple(d, "ENCODER1", e1, MP_ARRAY_SIZE(e1));
    machine_board_dict_tuple(d, "ENCODER2", e2, MP_ARRAY_SIZE(e2));
    machine_board_dict_tuple(d, "ENCODER3", e3, MP_ARRAY_SIZE(e3));
    machine_board_dict_tuple(d, "UART6_NOTE", uart6, MP_ARRAY_SIZE(uart6));
    return d;
}
static mp_obj_t machine_board_ticker_map(void) {
    static const char *const a[] = {"ticker(0)=TIM12", "ticker(1)=TIM13",
        "ticker(2)=TIM14", "ticker(3)=TIM6", "TIM7 remains free"};
    return machine_board_make_tuple(a, MP_ARRAY_SIZE(a));
}

static mp_obj_t machine_board_key_map(void) {
    static const char *const a[] = {"KEY1=C0", "KEY2=C1", "KEY3=C2", "KEY4=C3",
        "active-low pull-up", "conflicts ADC C0..C3", "not onboard K1=C13"};
    return machine_board_make_tuple(a, MP_ARRAY_SIZE(a));
}
static mp_obj_t machine_board_imu_map(void) {
    static const char *const a[] = {"SPI2", "SCK=B13", "MISO=B14", "MOSI=B15", "IMU660RX_CS=B12",
        "IMU963RX_CS=E4", "supported:IMU660RB/IMU963RA", "conflicts UART5 and native SPI2/SPI4_NSS"};
    return machine_board_make_tuple(a, MP_ARRAY_SIZE(a));
}
static mp_obj_t machine_board_wireless_map(void) {
    static const char *const a[] = {"UART3(default)", "TX=D8", "RX=D9"};
    static const char *const b[] = {"UART7", "TX=E8", "RX=E7"};
    mp_obj_t d = mp_obj_new_dict(2);
    machine_board_dict_tuple(d, "WIRELESS0", a, MP_ARRAY_SIZE(a));
    machine_board_dict_tuple(d, "WIRELESS1", b, MP_ARRAY_SIZE(b));
    return d;
}

static mp_obj_t machine_board_pinmap(size_t n_args, const mp_obj_t *args) {
    if (n_args == 1) {
        qstr group = mp_obj_str_get_qstr(args[0]);
        if (group == MP_QSTR_PIN) {
            return machine_board_pin_map();
        } else if (group == MP_QSTR_UART) {
            return machine_board_uart_map();
        } else if (group == MP_QSTR_SPI) {
            return machine_board_spi_map();
        } else if (group == MP_QSTR_I2C) {
            return machine_board_i2c_map();
        } else if (group == MP_QSTR_ADC) {
            return machine_board_adc_map();
        } else if (group == MP_QSTR_PWM) {
            return machine_board_pwm_map();
        } else if (group == MP_QSTR_RESERVED) {
            return machine_board_reserved_map();
        }
        if (group == MP_QSTR_MOTOR) { return machine_board_motor_map(); }
        if (group == MP_QSTR_ENCODER) { return machine_board_encoder_map(); }
        if (group == MP_QSTR_TICKER) { return machine_board_ticker_map(); }
        if (group == MP_QSTR_KEY) { return machine_board_key_map(); }
        if (group == MP_QSTR_IMU) { return machine_board_imu_map(); }
        if (group == MP_QSTR_WIRELESS) { return machine_board_wireless_map(); }
        mp_raise_ValueError(MP_ERROR_TEXT("group must be PIN/UART/SPI/I2C/ADC/PWM/RESERVED/MOTOR/ENCODER/TICKER/KEY/IMU/WIRELESS"));
    }

    mp_obj_t result = mp_obj_new_dict(13);
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_PIN), machine_board_pin_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_UART), machine_board_uart_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_SPI), machine_board_spi_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_I2C), machine_board_i2c_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_ADC), machine_board_adc_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_PWM), machine_board_pwm_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_RESERVED), machine_board_reserved_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_MOTOR), machine_board_motor_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_ENCODER), machine_board_encoder_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_TICKER), machine_board_ticker_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_KEY), machine_board_key_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_IMU), machine_board_imu_map());
    mp_obj_dict_store(result, MP_OBJ_NEW_QSTR(MP_QSTR_WIRELESS), machine_board_wireless_map());
    return result;
}
MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(machine_board_pinmap_obj, 0, 1, machine_board_pinmap);
