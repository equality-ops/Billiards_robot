from pathlib import Path
p=Path('/mnt/d/Users/billiards_robot/firmware-V15.0/tests/test_tof_c_mock.py')
s=p.read_text().replace('actual V13 C functions','actual V15 C functions')
s=s.replace('(?:int|void|bool)', '(?:int|void|bool|mp_obj_t)')
s=s.replace('#include <stdio.h>', '#include <stdio.h>\n#include <setjmp.h>')
s=s.replace('#define MP_OBJ_NULL NULL','#define MP_OBJ_NULL NULL\n#define mp_const_none NULL\nstatic jmp_buf error_jump;\nstatic int raised_errno;\nstatic void tof_foreground(void) {}\nstatic void mp_raise_OSError(int e) {raised_errno=e;longjmp(error_jump,1);}')
s=s.replace('static int transaction, fail_at, closes, close_failures, select_error;', 'static int transaction, fail_at, closes, close_failures, select_error, selects, i2c_error;')
a=s.index('static int tof_session_begin(tof_obj_t *s) {'); b=s.index('#define I2C_ISR_NACKF',a)
s=s[:a]+'''static int tof_i2c_init(void) {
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
'''+s[b:]
s=s.replace("names=['tof_write_u8'", "names=['tof_has_direct_owner','tof_slot_available','tof_session_close','tof_session_begin','tof_write_u8'")
s=s.replace("'smartcar_tof_deinit_all','tof_wait']", "'smartcar_tof_deinit_all','tof_deinit','tof_wait']")
s=s.replace('transaction=fail_at=closes=close_failures=select_error=0;', 'transaction=fail_at=closes=close_failures=select_error=selects=i2c_error=raised_errno=0;\n    tof_i2c_ready=false;')
anchor='    fake_i2c.ISR=0x100|I2C_ISR_NACKF;'
extra=r'''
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
'''
assert s.count(anchor)==1;s=s.replace(anchor,extra+'\n'+anchor)
s=s.replace("prefix='v13-tof-tests-'", "prefix='v15-tof-tests-'")
p.write_text(s)
