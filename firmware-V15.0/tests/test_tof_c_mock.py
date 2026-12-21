"""Compile selected *actual V15 C functions* against deterministic bus mocks.
Not a sensor emulator or STM32 HAL/IRQ test. Run under WSL with host gcc.
"""
from pathlib import Path
import re, subprocess, tempfile
p=Path(__file__).resolve().parents[1]/'source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c'
s=p.read_text()
def fn(name):
    m=re.search(r'^(?:static )?(?:int|void|bool|mp_obj_t) '+name+r'\([^\n]*\) \{',s,re.M)
    assert m,name
    a=m.start();i=m.end();depth=1
    while depth:
        if s[i]=='{':depth+=1
        if s[i]=='}':depth-=1
        i+=1
    return s[a:i]+'\n'
def typedef(name):
    return re.search(r'typedef struct \{[^}]*\} '+name+r';',s).group()
constants='\n'.join(x for x in s.splitlines() if x.startswith('#define TOF_'))
arrays='\n'.join(re.findall(r'static const uint8_t tof_(?:init_sequence|status_map)[\s\S]*?\n\};',s))
head=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#include <setjmp.h>
#define MP_ENODEV 19
#define MP_EIO 5
#define MP_EINVAL 22
#define MP_EBUSY 16
#define MP_ETIMEDOUT 110
typedef struct {void *type;} mp_obj_base_t;
typedef void *mp_obj_t;
#define MP_OBJ_NULL NULL
#define mp_const_none NULL
static jmp_buf error_jump;
static int raised_errno;
static void tof_foreground(void) {}
static void mp_raise_OSError(int e) {raised_errno=e;longjmp(error_jump,1);}
#define MP_OBJ_TO_PTR(x) (x)
#define MP_STATE_PORT(x) (x)
#define MICROPY_BEGIN_ATOMIC_SECTION() 0
#define MICROPY_END_ATOMIC_SECTION(x) ((void)(x))
'''+constants+'\n'+typedef('tof_obj_t')+'\n'+typedef('tof_diag_t')+'\n'+arrays+r'''
static tof_diag_t tof_trace, tof_last_failure;
static mp_obj_t smartcar_tof_owner[TOF_COUNT];
static bool tof_i2c_ready, locked;
static int transaction, fail_at, closes, close_failures, select_error, selects, i2c_error;
static int vhv_starts, continuous_starts, stops, config_writes, delays;
static bool not_ready, wrong_model;
static uint32_t inter_raw;
static int touch(uint16_t reg) {
    tof_trace.reg=reg; tof_trace.address=0x29;
    if (++transaction==fail_at) {tof_trace.isr=0x20;return -MP_EIO;}
    return 0;
}
static int tof_reg_write(tof_obj_t *s,uint16_t reg,const uint8_t *p,size_t n) {
    (void)s; int r=touch(reg); if(r)return r;
    if(reg>=0x2d && reg<=0x87 && n==1 && !strcmp(tof_trace.stage,"configuration"))config_writes++;
    if(reg==TOF_REG_SYSTEM_START) {
        if(p[0]==0x40)vhv_starts++;
        if(p[0]==0x21)continuous_starts++;
        if(p[0]==0)stops++;
    }
    if(reg==TOF_REG_INTERMEASUREMENT_MS && n==4)inter_raw=((uint32_t)p[0]<<24)|((uint32_t)p[1]<<16)|((uint32_t)p[2]<<8)|p[3];
    return 0;
}
static int tof_reg_read(tof_obj_t *s,uint16_t reg,uint8_t *p,size_t n) {
    (void)s;int r=touch(reg);if(r)return r;memset(p,0,n);
    if(reg==TOF_REG_MODEL_ID) {p[0]=wrong_model?0:0xeb;p[1]=0xaa;}
    if(reg==TOF_REG_FIRMWARE_STATUS)p[0]=3;
    if(reg==TOF_REG_GPIO_HV_MUX_CTRL)p[0]=0x10;
    if(reg==TOF_REG_RESULT_RANGE_STATUS) {p[0]=9;p[13]=0x01;p[14]=0x23;}
    return 0;
}
static int tof_read_u16(tof_obj_t *s,uint16_t reg,uint16_t *p) {
    (void)s;int r=touch(reg);*p=(reg==0x0006)?0xa000:1023;return r;
}
static int tof_ready_locked(tof_obj_t *s,bool *ready) {
    (void)s;int r=touch(0x0031);*ready=!not_ready;return r;
}
static void mp_hal_delay_us(int n) {(void)n;delays++;}
static bool tof_lock(void) {if(locked)return false;locked=true;return true;}
static void tof_unlock(void) {locked=false;}
static int tof_i2c_init(void) {
    if(i2c_error)return i2c_error;
    tof_i2c_ready=true;return 0;
}
static int tca_write(uint8_t addr,uint8_t mask) {
    assert(addr>=0x70 && addr<=0x77);tof_trace.address=addr;
    if(mask) {selects++;return select_error;}
    closes++;
    if(close_failures) {close_failures--;tof_trace.isr=0x20;return -MP_ENODEV;}
    return 0;
}
#define I2C_ISR_NACKF 2u
#define I2C_ISR_BERR 4u
#define I2C_ISR_ARLO 8u
#define I2C_ISR_OVR 16u
#define I2C_ISR_TIMEOUT 32u
static struct {uint32_t ISR;} fake_i2c;
#define I2C2 (&fake_i2c)
static bool tof_deadline_expired(uint32_t a,uint32_t b) {(void)a;(void)b;return true;}
'''
names=['tof_has_direct_owner','tof_slot_available','tof_session_close','tof_session_begin','tof_write_u8','tof_write_u16','tof_set_inter_locked','tof_set_timing_locked','tof_start_locked','tof_stop_locked','tof_session_end','tof_wait_ready_locked','tof_sensor_init_locked','tof_capture_internal','smartcar_tof_deinit_all','tof_deinit','tof_wait']
body='\n'.join(fn(n) for n in names)
tests=r'''
static tof_obj_t obj(void) {tof_obj_t s={0};s.channel=0;s.mux_addr=0x70;s.sensor_addr=0x29;s.capture_div=1;return s;}
static void reset(void) {
    transaction=fail_at=closes=close_failures=select_error=selects=i2c_error=raised_errno=0;
    tof_i2c_ready=false;
    vhv_starts=continuous_starts=stops=config_writes=delays=0;
    not_ready=wrong_model=locked=false;
    memset(smartcar_tof_owner,0,sizeof(smartcar_tof_owner));
    tof_trace=(tof_diag_t){.stage="none"};tof_last_failure=tof_trace;
}
int main(void) {
    reset();tof_obj_t s=obj();
    assert(tof_sensor_init_locked(&s,20,0)==0);
    int init_steps=transaction;
    assert(s.identified && !s.ranging && s.timing_budget_ms==20);
    assert(vhv_starts==1 && continuous_starts==0 && stops==3 && config_writes==91);
    // One stop is the default config's final SYSTEM_START=0 byte.
    assert(tof_start_locked(&s)==0 && s.ranging && continuous_starts==1);
    puts("PASS: actual C init uses VHV 0x40 and leaves sensor stopped until start");
    for(int n=1;n<=init_steps;n++) {
        reset();s=obj();fail_at=n;
        int r=tof_sensor_init_locked(&s,20,0);assert(r==-MP_EIO);
        uint16_t reg=tof_trace.reg;const char *stage=tof_trace.stage;
        assert(tof_session_end(&s,r,true)==r);
        assert(tof_last_failure.error==MP_EIO && tof_last_failure.reg==reg);
        assert(!strcmp(stage,tof_last_failure.stage));assert(closes==1);
        assert(tof_last_failure.cleanup_error==0);
    }
    printf("PASS: %d actual C init transaction failure/rollback cases\n",init_steps);
    reset();s=obj();wrong_model=true;
    assert(tof_sensor_init_locked(&s,20,0)==-MP_ENODEV && !s.identified && stops==0);
    puts("PASS: wrong model never gets configuration writes");
    reset();s=obj();not_ready=true;
    assert(tof_sensor_init_locked(&s,20,0)==-MP_ETIMEDOUT);
    assert(!strcmp(tof_trace.stage,"vhv-calibration") && delays==1001);
    puts("PASS: VHV readiness timeout is bounded");
    reset();s=obj();s.identified=true;s.ranging=true;close_failures=1;
    assert(tof_session_end(&s,0,true)==-MP_ENODEV);
    assert(!s.ranging && stops==1 && closes==2);
    assert(!strcmp(tof_last_failure.stage,"mux-disable"));
    assert(tof_last_failure.cleanup_error==0);
    puts("PASS: final mux-close failure also rolls back started sensor");
    reset();s=obj();s.identified=true;close_failures=1;select_error=-MP_EBUSY;
    tof_trace.stage="configuration";
    assert(tof_session_end(&s,-MP_EIO,true)==-MP_EIO);
    assert(tof_last_failure.cleanup_error==MP_EBUSY && tof_last_failure.error==MP_EIO);
    puts("PASS: primary errno survives cleanup failure");
    reset();s=obj();s.active=s.ranging=true;close_failures=1;
    assert(tof_capture_internal(&s,true)==-MP_ENODEV);
    assert(s.samples==0 && !s.valid && !locked);
    assert(tof_capture_internal(&s,true)==1 && s.samples==1 && s.distance_mm==0x123 && !locked);
    puts("PASS: failed mux-close cannot publish a successful sample");
    reset();s=obj();tof_obj_t other=obj();other.channel=1;
    s.active=other.active=s.ranging=other.ranging=true;
    smartcar_tof_owner[0]=&s;smartcar_tof_owner[1]=&other;tof_i2c_ready=true;
    smartcar_tof_deinit_all();
    assert(stops==2 && closes==2 && !s.active && !other.active && !s.ranging && !other.ranging);
    assert(!smartcar_tof_owner[0] && !smartcar_tof_owner[1] && !tof_i2c_ready && !locked);
    puts("PASS: soft reset stops both sensors before roots are released");
    reset();s=obj();assert(tof_set_inter_locked(&s,65535)==0);
    assert(inter_raw==(uint32_t)(1055ULL*65535*1023/1000));
    puts("PASS: inter-measurement math uses a non-overflowing 64-bit product");

    reset();s=obj();s.direct=true;
    assert(tof_session_begin(&s)==0);
    assert(tof_trace.direct && tof_trace.channel==-1);
    assert(tof_sensor_init_locked(&s,20,0)==0);
    int direct_steps=transaction;
    assert(tof_start_locked(&s)==0 && s.ranging);
    assert(tof_session_end(&s,0,true)==0);
    s.active=true;smartcar_tof_owner[0]=&s;
    assert(tof_capture_internal(&s,true)==1 && s.distance_mm==0x123);
    assert(tof_capture_internal(&s,false)==1 && s.samples==2);
    assert(tof_has_direct_owner());
    assert(!tof_slot_available(true,0) && !tof_slot_available(false,0));
    for(int ch=1;ch<TOF_COUNT;ch++)assert(!tof_slot_available(false,ch));
    tof_deinit(&s);
    assert(!s.active && !s.ranging && !smartcar_tof_owner[0]);
    assert(tof_slot_available(true,0) && tof_slot_available(false,0));
    assert(!selects && !closes && !locked);
    assert(tof_deinit(&s)==mp_const_none);
    puts("PASS: direct init/start/read/C-capture/deinit: zero mux transactions; duplicate and mixed modes rejected");

    for(int n=1;n<=direct_steps;n++) {
        reset();s=obj();s.direct=true;
        assert(tof_session_begin(&s)==0);fail_at=n;
        int r=tof_sensor_init_locked(&s,20,0);assert(r==-MP_EIO);
        uint16_t reg=tof_trace.reg;const char *stage=tof_trace.stage;
        assert(tof_session_end(&s,r,true)==r);
        assert(tof_last_failure.direct && tof_last_failure.channel==-1);
        assert(tof_last_failure.address==0x29 && tof_last_failure.error==MP_EIO);
        assert(tof_last_failure.reg==reg && !strcmp(tof_last_failure.stage,stage));
        assert(!tof_last_failure.cleanup_error && !selects && !closes && !s.ranging);
    }
    printf("PASS: %d direct init fault/rollback cases, original diagnostics preserved, zero mux transactions\n",direct_steps);

    reset();s=obj();s.direct=true;i2c_error=-MP_EBUSY;
    int r=tof_session_begin(&s);assert(r==-MP_EBUSY);
    assert(tof_session_end(&s,r,true)==r);
    assert(!strcmp(tof_last_failure.stage,"i2c-init") && tof_last_failure.channel==-1);
    assert(!transaction && !selects && !closes);
    reset();s=obj();s.direct=true;wrong_model=true;
    assert(tof_session_begin(&s)==0);
    r=tof_sensor_init_locked(&s,20,0);assert(r==-MP_ENODEV);
    assert(tof_session_end(&s,r,true)==r);
    assert(!stops && !config_writes && !selects && !closes);
    puts("PASS: direct bus-init failure and wrong model have no mux/configuration side effects");

    reset();s=obj();s.direct=true;s.active=s.ranging=true;s.capture_div=2;
    assert(tof_capture_internal(&s,false)==0 && transaction==0);
    assert(tof_capture_internal(&s,false)==1 && s.samples==1);
    not_ready=true;assert(tof_capture_internal(&s,true)==0 && s.samples==1);
    not_ready=false;fail_at=transaction+1;
    assert(tof_capture_internal(&s,true)==-MP_EIO && s.errors==1 && s.samples==1);
    assert(tof_last_failure.direct && !locked && !selects && !closes);
    puts("PASS: direct capture divider/no-ready/I2C fault retain bounded C path and release lock");

    reset();s=obj();s.direct=true;s.active=s.ranging=true;
    smartcar_tof_owner[0]=&s;tof_i2c_ready=true;
    smartcar_tof_deinit_all();
    assert(stops==1 && !s.active && !s.ranging && !smartcar_tof_owner[0] && !tof_i2c_ready);
    assert(!selects && !closes && !locked && tof_slot_available(false,0));
    puts("PASS: direct soft reset stops sensor, clears roots and never touches TCA");

    reset();s=obj();s.direct=true;s.active=s.ranging=true;
    smartcar_tof_owner[0]=&s;fail_at=1;
    if(setjmp(error_jump)==0) {tof_deinit(&s);assert(0);}
    assert(raised_errno==MP_EIO && !smartcar_tof_owner[0] && !locked);
    assert(!selects && !closes && tof_last_failure.direct);
    puts("PASS: failed direct deinit releases ownership/lock and reports cleanup error");

    reset();s=obj();s.channel=7;smartcar_tof_owner[7]=&s;
    assert(!tof_slot_available(true,0) && !tof_slot_available(false,7));
    assert(tof_slot_available(false,0));
    assert(tof_session_begin(&s)==0 && selects==1 && !tof_trace.direct && tof_trace.channel==7);
    assert(tof_session_end(&s,0,false)==0 && closes==1);
    puts("PASS: legacy mux route still selects/closes; any mux owner excludes direct mode");

    fake_i2c.ISR=0x100|I2C_ISR_NACKF;
    assert(tof_wait(0x100,0,1)==-MP_ENODEV);
    fake_i2c.ISR=0x100;assert(tof_wait(0x100,0,1)==0);
    fake_i2c.ISR=0;assert(tof_wait(0x100,0,1)==-MP_ETIMEDOUT);
    puts("PASS: NACK wins over simultaneous STOP; successful STOP and timeout differentiated");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='v15-tof-tests-') as d:
    c=Path(d)/'test.c'; exe=Path(d)/'test';c.write_text(head+body+tests)
    subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-fsanitize=undefined','-g',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)