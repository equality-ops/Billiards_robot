from pathlib import Path
import shutil
root=Path(r'D:\Users\billiards_robot')
src=root/'firmware-V13.0'; dst=root/'firmware-V14.0'
assert not dst.exists(), 'V14 already exists; do not overwrite'
dst.mkdir()
for d in ('source','examples','tests'):
    shutil.copytree(src/d,dst/d)
for f in ('DEPENDENCIES.txt','PIN_ASSIGNMENT.txt','STM32H743_引脚复用功能汇总.txt','API_COMPATIBILITY.txt','REFERENCES.txt'):
    shutil.copy2(src/f,dst/f)
for f in ('build_firmware.sh','tests/check_source.py'):
    p=dst/f
    text=(src/f).read_text(encoding='utf-8').replace('V13','V14')
    p.write_text(text,encoding='utf-8',newline='\n')
p=dst/'source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/modsmartcar.c'
s=p.read_text()
s=s.replace('#include "py/mperrno.h"', '#include "py/mperrno.h"\n#include "py/nlr.h"')
a=s.index('typedef struct _smartcar_ticker_obj_t {'); b=s.index('static mp_obj_t smartcar_ticker_irq(',a)
s=s[:a]+'''// Each start/callback replacement creates a fresh, GC-traced session in the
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

''' +s[b:]
s=s.replace('''        if (self->callback != mp_const_none && self->callback != MP_OBJ_NULL) {
            mp_call_function_1(self->callback, owner);
        }''','''        smartcar_ticker_dispatch_t *job = self->dispatch;
        if (job != NULL && job->callback != mp_const_none) {
            if (job->hard) {
                // Explicit legacy mode: heap allocations remain forbidden.
                smartcar_ticker_counter_inc(&job->executed);
                mp_call_function_1(job->callback, owner);
            } else {
                smartcar_ticker_notify(job);
            }
        }''')
s=s.replace('self->callback = mp_const_none;', 'self->dispatch = NULL;')
a=s.index('static mp_obj_t smartcar_ticker_callback('); b=s.index('static mp_obj_t smartcar_ticker_capture_list(',a)
s=s[:a]+'''static mp_obj_t smartcar_ticker_callback(size_t n_args, const mp_obj_t *args, mp_map_t *kw_args) {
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

''' + s[b:]
s=s.replace('static mp_obj_t smartcar_ticker_start(mp_obj_t self_in, mp_obj_t period_in) {','static mp_obj_t smartcar_ticker_stop(mp_obj_t self_in);\n\nstatic mp_obj_t smartcar_ticker_start(mp_obj_t self_in, mp_obj_t period_in) {')
a=s.index('    self->tick_count = 0;',s.index('static mp_obj_t smartcar_ticker_start(')); b=s.index('    return mp_const_none;',a)
s=s[:a]+'''    // Prepare anything that may allocate BEFORE changing the running timer.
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

''' + s[b:]
a=s.index('    if (self->running) {',s.index('static mp_obj_t smartcar_ticker_stop(mp_obj_t self_in) {')); b=s.index('    if (MP_STATE_PORT',a)
s=s[:a]+'''    uint32_t state = MICROPY_BEGIN_ATOMIC_SECTION();
    bool was_running = self->running;
    self->running = false;
    smartcar_ticker_cancel(self->dispatch);
    MICROPY_END_ATOMIC_SECTION(state);
    if (was_running) {
        smartcar_call_method_0(self->timer_obj, MP_QSTR_deinit);
    }
''' + s[b:]
a=s.index('static mp_obj_t smartcar_ticker_ticks(')
s=s[:a]+'''// Invalidate deferred jobs before peripheral cleanup or filesystem flush can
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

''' + s[a:]
s=s.replace('static const mp_rom_map_elem_t smartcar_ticker_locals_table[] = {','static const mp_rom_map_elem_t smartcar_ticker_locals_table[] = {\n    { MP_ROM_QSTR(MP_QSTR_stats), MP_ROM_PTR(&smartcar_ticker_stats_obj) },')
assert 'self->callback' not in s
p.write_text(s,encoding='utf-8',newline='\n')
p=dst/'source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/mpconfigboard.h'
s=p.read_text().replace('void smartcar_extra_deinit_all(void);','void smartcar_extra_deinit_all(void);\nvoid smartcar_ticker_deinit_all(void);')
s=s.replace('(smartcar_extra_deinit_all(), boardctrl_start_soft_reset(state))','(smartcar_ticker_deinit_all(), smartcar_extra_deinit_all(), boardctrl_start_soft_reset(state))')
p.write_text(s,encoding='utf-8',newline='\n')
print('Created V14 source, examples and tests, WITHOUT old binaries/logs.')
