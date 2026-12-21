from pathlib import Path
root=Path('/mnt/d/Users/billiards_robot/firmware-V15.0')
p=root/'source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c'
s=p.read_text()
def replace(a,b,n=1):
    global s
    assert s.count(a)==n, (a[:100],s.count(a),n)
    s=s.replace(a,b)
replace('STM32H743 adaptation: 2026-09-30; V13 lifecycle/diagnostics.', 'STM32H743 adaptation: V13 lifecycle/diagnostics; V15 direct I2C2 routing.')
replace('    int channel;\n', '    int channel; // -1 for direct I2C2 (no TCA channel)\n    bool direct;\n')
replace('    uint8_t channel;\n', '    uint8_t channel; // owner slot; direct mode always uses slot 0\n    bool direct;\n')
anchor='static int tof_session_begin(tof_obj_t *self) {'
helpers='''// A direct sensor is always visible on I2C2. Do not mix it with multiplexed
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

'''
replace(anchor,helpers+anchor)
replace('    tof_trace = (tof_diag_t){.stage = "select", .channel = self->channel, .reg = 0xffff};', '''    tof_trace = (tof_diag_t){.stage = self->direct ? "i2c-init" : "select",
        .channel = self->direct ? -1 : self->channel, .direct = self->direct,
        .address = self->sensor_addr, .reg = 0xffff};''')
replace('    if (ret == 0) {\n        ret = tca_write(self->mux_addr, 1u << self->channel);', '    if (ret == 0 && !self->direct) {\n        ret = tca_write(self->mux_addr, 1u << self->channel);')
replace('    tof_trace.stage = "mux-disable";\n    tof_trace.reg = 0xffff;\n    int close_ret = tca_write(self->mux_addr, 0);','    int close_ret = tof_session_close(self);')
replace('            close_ret = tca_write(self->mux_addr, 0);','            close_ret = tof_session_close(self);')
replace('ARG_start, ARG_freq };','ARG_start, ARG_freq, ARG_direct };')
replace('{MP_QSTR_channel, MP_ARG_REQUIRED | MP_ARG_INT, {.u_int = 0}}','{MP_QSTR_channel, MP_ARG_INT, {.u_int = 0}}')
# Add only to DL1X argument list, not to TCA9548A.
replace('        {MP_QSTR_start, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = true}},','''        {MP_QSTR_start, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = true}},
        {MP_QSTR_direct, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false}},''')
replace('    if (v[ARG_capture_div].u_int < 1', '''    if (v[ARG_direct].u_bool && v[ARG_channel].u_int != 0) {
        mp_raise_ValueError(MP_ERROR_TEXT("direct TOF has no mux channel; omit channel or use 0"));
    }
    if (v[ARG_capture_div].u_int < 1''')
replace('''    if (MP_STATE_PORT(smartcar_tof_owner)[channel] != MP_OBJ_NULL) {
        mp_raise_ValueError(MP_ERROR_TEXT("TCA channel already owned by DL1X"));
    }''','''    if (!tof_slot_available(v[ARG_direct].u_bool, channel)) {
        mp_raise_ValueError(MP_ERROR_TEXT("DL1X resource busy: direct mode is exclusive; mux channels must be unique"));
    }''')
replace('    self->channel = channel;','    self->channel = channel;\n    self->direct = v[ARG_direct].u_bool;')
replace('''    mp_printf(&mp_plat_print, "DL1X VL53L4CD I2C2 PB10/PB11 TCA=0x%02x channel=%u sensor=0x%02x timing=%u inter=%u div=%u active=%d\\n",
        self->mux_addr, self->channel, self->sensor_addr, self->timing_budget_ms,
        self->inter_measurement_ms, self->capture_div, self->active);''','''    if (self->direct) {
        mp_printf(&mp_plat_print, "DL1X VL53L4CD I2C2 PB10/PB11 DIRECT sensor=0x%02x timing=%u inter=%u div=%u active=%d\\n",
            self->sensor_addr, self->timing_budget_ms, self->inter_measurement_ms, self->capture_div, self->active);
    } else {
        mp_printf(&mp_plat_print, "DL1X VL53L4CD I2C2 PB10/PB11 TCA=0x%02x channel=%u sensor=0x%02x timing=%u inter=%u div=%u active=%d\\n",
            self->mux_addr, self->channel, self->sensor_addr, self->timing_budget_ms,
            self->inter_measurement_ms, self->capture_div, self->active);
    }''')
replace('DL1X(channel, *, capture_div=1,','DL1X(channel=0, *, direct=False, capture_div=1,')
replace('        "Use one TCA9548A channel per identical VL53L4CD. status()', '        "DL1X(direct=True): one sensor directly on I2C2, no TCA transactions. Do not mix direct and mux devices.\\n"\n        "Use one TCA9548A channel per identical VL53L4CD. status()')
replace('    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_channel), mp_obj_new_int(d.channel));','    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_channel), mp_obj_new_int(d.channel));\n    mp_obj_dict_store(dict, MP_OBJ_NEW_QSTR(MP_QSTR_direct), mp_obj_new_bool(d.direct));')
# Guard even previously constructed TCA objects: they must not open channels
# behind an active direct sensor. No I2C operations occur before these checks.
for sig in ['static mp_obj_t tca_make_new(const mp_obj_type_t *type, size_t n_args, size_t n_kw, const mp_obj_t *args) {', 'static mp_obj_t tca_select(mp_obj_t obj, mp_obj_t channel_in) {', 'static mp_obj_t tca_disable(mp_obj_t obj) {']:
    replace(sig,sig+'\n    if (tof_has_direct_owner()) {\n        mp_raise_OSError(MP_EBUSY);\n    }')
p.write_text(s)
# Keep the manual build's strict source/dependency checks and independent output dir.
p=root/'build_firmware.sh'; p.write_text(p.read_text().replace('V14','V15'))
# Static validation is useful before the build, so make artifact checks optional.
p=root/'tests/check_source.py'; t=p.read_text().replace('V14','V15'); t=t.replace('import ast','import sys\nimport ast',1)
a=t.index('for name in ["firmware.bin"'); b=t.index('for name in ["README.txt"',a)
t=t[:a]+'''if "--source-only" not in sys.argv:
    for name in ["firmware.bin", "firmware.hex", "firmware.dfu", "firmware.elf", "firmware.map"]:
        path = release / name
        assert path.is_file() and path.stat().st_size > 0, name
    print("PASS: V15 firmware artifact set present and non-empty")

'''+t[b:]
t+='''
assert "MP_QSTR_direct, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false}" in tof
assert "MP_QSTR_channel, MP_ARG_INT, {.u_int = 0}" in tof
assert "tof_slot_available(v[ARG_direct].u_bool, channel)" in tof
assert "self->direct = v[ARG_direct].u_bool" in tof
assert "ret == 0 && !self->direct" in tof
assert "int close_ret = tof_session_close(self)" in tof
assert tof.count("if (tof_has_direct_owner())") == 3
assert "mp_obj_new_bool(d.direct)" in tof
assert "self->direct ? -1 : self->channel" in tof
print("PASS: V15 direct API, routing, exclusive ownership, TCA guards and diagnostic mode")
'''
p.write_text(t)
