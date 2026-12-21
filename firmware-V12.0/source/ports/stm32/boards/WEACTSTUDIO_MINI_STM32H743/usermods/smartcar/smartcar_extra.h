#ifndef MICROPY_INCLUDED_SMARTCAR_EXTRA_H
#define MICROPY_INCLUDED_SMARTCAR_EXTRA_H

#include <stdint.h>
#include "py/obj.h"

extern const mp_obj_type_t smartcar_motor_controller_type;
extern const mp_obj_type_t smartcar_key_handler_type;
extern const mp_obj_type_t smartcar_imu660rx_type;
extern const mp_obj_type_t smartcar_imu963rx_type;
extern const mp_obj_type_t smartcar_wireless_uart_type;
extern const mp_obj_type_t smartcar_dl1x_type;
extern const mp_obj_type_t smartcar_tca9548a_type;

void smartcar_key_handler_capture_fast_obj(mp_obj_t object);
void smartcar_imu660rx_capture_fast_obj(mp_obj_t object);
void smartcar_imu963rx_capture_fast_obj(mp_obj_t object);
void smartcar_tof_capture_fast_obj(mp_obj_t object);
void smartcar_tof_init0(void);
void smartcar_tof_deinit_all(void);
void smartcar_extra_init0(void);
void smartcar_extra_deinit_all(void);

// Shared helpers implemented by modsmartcar.c.
mp_obj_t smartcar_timer_make(uint32_t timer_id);
void smartcar_call_method_0(mp_obj_t object, qstr method);
mp_obj_t smartcar_timer_owner_get(uint8_t timer_id);
void smartcar_timer_owner_set(uint8_t timer_id, mp_obj_t owner);
void smartcar_timer_owner_release(uint8_t timer_id, mp_obj_t owner);

#endif // MICROPY_INCLUDED_SMARTCAR_EXTRA_H
