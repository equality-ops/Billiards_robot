// test module: a minimal MicroPython module implemented in C.
#include "py/runtime.h"

// Python interface: test.add(a, b)
static mp_obj_t test_add(mp_obj_t a_obj, mp_obj_t b_obj) {
    // Only accept integer or floating-point arguments. The actual addition
    // is delegated to MicroPython so large integers and mixed int/float input
    // keep normal Python addition semantics.
    bool a_is_number = mp_obj_is_int(a_obj) || mp_obj_is_float(a_obj);
    bool b_is_number = mp_obj_is_int(b_obj) || mp_obj_is_float(b_obj);
    if (!a_is_number || !b_is_number) {
        mp_raise_TypeError(MP_ERROR_TEXT("add arguments must be numbers"));
    }

    return mp_binary_op(MP_BINARY_OP_ADD, a_obj, b_obj);
}
static MP_DEFINE_CONST_FUN_OBJ_2(test_add_obj, test_add);

// Objects exposed by the test module.
static const mp_rom_map_elem_t test_module_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR_test) },
    { MP_ROM_QSTR(MP_QSTR_add), MP_ROM_PTR(&test_add_obj) },
};
static MP_DEFINE_CONST_DICT(test_module_globals, test_module_globals_table);

// Define the module object.
const mp_obj_module_t test_user_cmodule = {
    .base = { &mp_type_module },
    .globals = (mp_obj_dict_t *)&test_module_globals,
};

// Register it so Python can execute: import test
MP_REGISTER_MODULE(MP_QSTR_test, test_user_cmodule);
