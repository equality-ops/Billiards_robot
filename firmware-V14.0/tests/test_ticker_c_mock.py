"""Run actual V14 C dispatch functions against a bounded mock scheduler.
No STM32 interrupt, MicroPython GC, USB, or hardware timing emulation.
"""
from pathlib import Path
import re, subprocess, tempfile
root = Path(__file__).resolve().parents[1]
s = (root/'source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/modsmartcar.c').read_text()
def function(name):
    m = re.search(r'^(?:static )?(?:void|bool|mp_obj_t) '+name+r'\([^\n]*\) \{', s, re.M)
    assert m, name
    i = m.end(); depth = 1
    while depth:
        depth += (s[i] == '{') - (s[i] == '}'); i += 1
    return s[m.start():i] + '\n'
structs = s[s.index('typedef struct _smartcar_ticker_dispatch_t'):s.index('static const uint8_t smartcar_ticker_timer_ids')]
head = r'''
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <assert.h>
#include <setjmp.h>
#include <string.h>
typedef void *mp_obj_t;
typedef struct { void *type; } mp_obj_base_t;
#define SMARTCAR_CAPTURE_MAX 8
#define SMARTCAR_TICKER_COUNT 4
#define MP_OBJ_NULL NULL
#define mp_const_none NULL
#define MP_OBJ_TO_PTR(x) (x)
#define MP_OBJ_FROM_PTR(x) ((void *)(x))
#define MP_STATE_PORT(x) (x)
#define MP_DEFINE_CONST_FUN_OBJ_1(obj, fn) const int obj = 1
static mp_obj_t smartcar_ticker_obj[4];
static int atomic_depth;
static uint32_t begin_atomic(void) { return atomic_depth++; }
static void end_atomic(uint32_t n) { assert(atomic_depth == (int)n+1); atomic_depth=n; }
#define MICROPY_BEGIN_ATOMIC_SECTION() begin_atomic()
#define MICROPY_END_ATOMIC_SECTION(n) end_atomic(n)
typedef struct _nlr_buf_t { jmp_buf jb; void *ret_val; struct _nlr_buf_t *prev; } nlr_buf_t;
static nlr_buf_t *nlr_top;
#define nlr_push(n) (((n)->prev=nlr_top), (nlr_top=(n)), setjmp((n)->jb))
static void nlr_pop(void) { nlr_top=nlr_top->prev; }
static void nlr_jump(void *err) {
    assert(nlr_top); nlr_buf_t *n=nlr_top; nlr_top=n->prev; n->ret_val=err; longjmp(n->jb,1);
}
static void *queue[8];
static unsigned qhead, qsize, qcapacity=8;
static bool mp_sched_schedule(mp_obj_t fn, mp_obj_t arg) {
    (void)fn; assert(atomic_depth>0);
    if(qsize==qcapacity) return false;
    queue[(qhead+qsize)%8]=arg; ++qsize; return true;
}
static void mp_call_function_1(mp_obj_t cb, mp_obj_t owner);
static unsigned deinit_calls;
#define MP_QSTR_deinit 0
static void smartcar_call_method_0(mp_obj_t obj, int method) { (void)obj; (void)method; ++deinit_calls; }
static void smartcar_timer_owner_release(unsigned id, mp_obj_t obj) { (void)id; (void)obj; }
'''
code = head + structs
code += 'static mp_obj_t smartcar_ticker_dispatch(mp_obj_t job_in);\nstatic MP_DEFINE_CONST_FUN_OBJ_1(smartcar_ticker_dispatch_obj, smartcar_ticker_dispatch);\n'
for name in ['smartcar_ticker_counter_inc','smartcar_ticker_cancel','smartcar_ticker_job_active','smartcar_ticker_enqueue','smartcar_ticker_notify','smartcar_ticker_dispatch','smartcar_ticker_stop','smartcar_ticker_deinit_all']:
    code += function(name)
code += r'''
static smartcar_ticker_obj_t owner;
static smartcar_ticker_dispatch_t job, replacement;
static int cb_token, cb_token2;
static unsigned calls, caught, mode;
static void install(smartcar_ticker_dispatch_t *j, mp_obj_t cb, unsigned cap) {
    memset(j,0,sizeof(*j)); j->owner=&owner; j->callback=cb; j->max_pending=cap;
    owner.dispatch=j; owner.running=true; smartcar_ticker_obj[0]=&owner;
}
static void reset(void) {
    memset(&owner,0,sizeof(owner)); memset(smartcar_ticker_obj,0,sizeof(smartcar_ticker_obj));
    qsize=qhead=0; qcapacity=8; calls=caught=mode=0; atomic_depth=0; nlr_top=NULL;
    install(&job,&cb_token,64);
}
static void mp_call_function_1(mp_obj_t cb, mp_obj_t obj) {
    assert(atomic_depth==0); assert(cb==&cb_token || cb==&cb_token2); assert(obj==&owner);
    ++calls;
    if(mode==1) { // timer interrupts while callback is executing
        mode=0; smartcar_ticker_notify(&job); smartcar_ticker_notify(&job);
        assert(qsize==0); // queued remains true throughout execution
    } else if(mode==2) { mode=0; nlr_jump(&cb_token); }
    else if(mode==3) { // replace callback from inside callback
        mode=0; smartcar_ticker_stop(&owner); install(&replacement,&cb_token2,64);
        smartcar_ticker_notify(&replacement);
    } else if(mode==4) { // replacement must survive exception from previous callback
        mode=0; smartcar_ticker_stop(&owner); install(&replacement,&cb_token2,64);
        smartcar_ticker_notify(&replacement); nlr_jump(&cb_token);
    }
}
static void run_one(void) {
    assert(qsize); void *j=queue[qhead]; qhead=(qhead+1)%8; --qsize;
    nlr_buf_t outer;
    if(nlr_push(&outer)==0) { smartcar_ticker_dispatch(j); nlr_pop(); }
    else { ++caught; }
    assert(atomic_depth==0);
}
static void drain(void) { unsigned n=0; while(qsize){ assert(++n<1000); run_one(); } }
int main(void) {
    reset(); for(int i=0;i<10;i++) smartcar_ticker_notify(&job);
    assert(qsize==1 && job.pending==10); drain();
    assert(calls==10 && job.executed==10 && job.pending==0 && !job.queued);
    puts("PASS: ten interrupts => ten callbacks; one scheduler slot per session");

    reset(); job.max_pending=2;
    for(int i=0;i<5;i++) smartcar_ticker_notify(&job);
    assert(job.pending==2 && job.dropped==3); drain(); assert(calls==2);
    puts("PASS: bounded backlog, drop-newest and exact overflow accounting");

    reset(); qcapacity=0;
    for(int i=0;i<4;i++) smartcar_ticker_notify(&job);
    assert(!job.queued && job.pending==4 && job.schedule_full==4 && !job.dropped);
    qcapacity=8; smartcar_ticker_notify(&job); drain(); assert(calls==5);
    puts("PASS: full global queue preserves notifications, next IRQ retries");

    reset(); mode=1; smartcar_ticker_notify(&job); run_one();
    assert(calls==1 && qsize==1 && job.pending==2); drain(); assert(calls==3);
    puts("PASS: IRQ arrivals during running callback retained without duplicate scheduling");

    reset(); smartcar_ticker_notify(&job); smartcar_ticker_notify(&job);
    smartcar_ticker_stop(&owner); assert(job.cancelled==2); drain(); assert(!calls);
    assert(!owner.running && smartcar_ticker_obj[0]==NULL);
    puts("PASS: actual stop invalidates pending work and releases ticker root");

    reset(); smartcar_ticker_notify(&job); smartcar_ticker_stop(&owner);
    install(&replacement,&cb_token2,64); smartcar_ticker_notify(&replacement);
    run_one(); assert(!calls); drain(); assert(calls==1 && job.cancelled==1);
    puts("PASS: old queued session cannot run after same-object restart/replacement");

    reset(); smartcar_ticker_notify(&job); smartcar_ticker_obj[0]=NULL;
    drain(); assert(!calls && job.cancelled==1);
    puts("PASS: stale VM ownership rejects queued jobs");

    reset(); mode=2; smartcar_ticker_notify(&job); smartcar_ticker_notify(&job);
    drain(); assert(caught==1 && calls==1 && job.errors==1 && job.cancelled==1);
    assert(job.callback==NULL && owner.running && !job.queued);
    puts("PASS: callback exception disables callback only, leaves C capture running");

    reset(); mode=3; smartcar_ticker_notify(&job); smartcar_ticker_notify(&job);
    drain(); assert(calls==2 && !caught && job.cancelled==1);
    reset(); mode=4; smartcar_ticker_notify(&job); smartcar_ticker_notify(&job);
    drain(); assert(calls==2 && caught==1 && replacement.callback==&cb_token2);
    puts("PASS: self-replacement/restart, including exception, preserves new callback");

    reset(); smartcar_ticker_notify(&job); smartcar_ticker_deinit_all(); drain();
    assert(!calls && !owner.running && job.cancelled==1 && deinit_calls);
    puts("PASS: soft-reset ticker cleanup invalidates queued work before peripheral cleanup");

    reset(); job.dropped=UINT32_MAX; job.max_pending=1;
    smartcar_ticker_notify(&job); smartcar_ticker_notify(&job);
    assert(job.dropped==UINT32_MAX); job.cancelled=UINT32_MAX;
    smartcar_ticker_stop(&owner); assert(job.cancelled==UINT32_MAX); drain();
    puts("PASS: diagnostic counters saturate, never wrap");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='ticker_v14_') as d:
    c=Path(d)/'test.c'; exe=Path(d)/'test'; c.write_text(code)
    subprocess.run(['gcc','-std=c11','-O1','-Wall','-Wextra','-Werror','-fsanitize=undefined','-o',str(exe),str(c)],check=True)
    subprocess.run([str(exe)],check=True)
