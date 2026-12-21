"""Instrument actual V17 transport C MMIO reads/writes with a deterministic model.
Tests control flow and register sequencing, NOT silicon timing/electrical behavior.
Requires WSL gcc; no hardware. STM32 register constants come from pinned CMSIS.
"""
from pathlib import Path
import os, re, subprocess, tempfile, resource
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
release = Path(__file__).resolve().parents[1]
src = Path(os.environ.get('MICROPYTHON_SRC', str(Path.home()/'src/micropython')))
s = (release/'source/ports/stm32/boards/WEACTSTUDIO_MINI_STM32H743/usermods/smartcar/smartcar_tof.c').read_text()
def fn(name):
    m = re.search(r'^(?:static )?(?:int|void|bool) '+name+r'\([^{}]*\) \{', s, re.M)
    assert m, name
    i=m.end(); depth=1
    while depth:
        depth += (s[i]=='{')-(s[i]=='}'); i+=1
    return s[m.start():i]+'\n'
functions = '\n'.join(fn(n) for n in ['tof_deadline_expired','tof_wait','tof_i2c_recover','tof_i2c_address','tof_i2c_txrx'])
# Only MMIO operations are substituted; production branch/loop/error logic is unchanged.
def write(m):
    reg, op, rhs = m.groups()
    if op == '=': return f'reg_write(R_{reg}, {rhs});'
    return f'reg_write(R_{reg}, reg_read(R_{reg}) {op[0]} ({rhs}));'
functions = re.sub(r'I2C2->(\w+)\s*(\|=|&=|=)\s*([^;]+);', write, functions)
functions = re.sub(r'I2C2->(\w+)', r'reg_read(R_\1)', functions)
if os.environ.get('TOF_TEST_BROKEN_RELOAD') == '1':
    functions = functions.replace('len > 1 ? I2C_CR2_RELOAD : 0', 'len > 1 ? 0u : 0u')
assert 'I2C2->' not in functions
cmsis = (src/'lib/stm32lib/CMSIS/STM32H7xx/Include/stm32h743xx.h').read_text()
macros='\n'.join(line for line in cmsis.splitlines() if re.match(r'#define I2C_(?:CR1|CR2|ISR|ICR)_',line))
diag=re.search(r'typedef struct \{[^}]*\} tof_diag_t;',s).group()
head=r'''
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#define MP_ENODEV 19
#define MP_EIO 5
#define MP_EINVAL 22
#define MP_EBUSY 16
#define MP_ETIMEDOUT 110
'''+macros+'\n'+diag+r'''
static tof_diag_t tof_trace;
static bool tof_i2c_ready=true;
static uint32_t tof_bus_frequency=100000;
static const uint32_t SystemCoreClock=1000000;
enum {R_ISR, R_CR1, R_CR2, R_ICR, R_TXDR, R_RXDR, REG_COUNT};
static uint32_t regs[REG_COUNT], cycles, calls;
static bool irq, masked, frozen, stuck_bus, stuck_stop, direction;
static size_t tx_expected, rx_expected, tx_count, rx_count, starts, stops, manual_stops;
static uint8_t tx_log[255];
static unsigned start_pending;
static int init_count, init_error;
static const char *fault_phase;
static int fault_index;
static uint32_t fault_flags;
static bool fault_fired;
static uint32_t __get_IPSR(void) { return irq; }
static uint32_t __get_PRIMASK(void) { return masked; }
static uint32_t mp_hal_ticks_cpu(void) { if (!frozen) cycles+=7; return cycles; }
static int tof_i2c_init(void) { init_count++;if(init_error)return init_error;tof_i2c_ready=true;return 0; }
static void completed_byte(void) {
    regs[R_ISR]=I2C_ISR_BUSY|I2C_ISR_TXE;
    if (regs[R_CR2]&I2C_CR2_RELOAD) regs[R_ISR]|=I2C_ISR_TCR;
    else if (regs[R_CR2]&I2C_CR2_AUTOEND) {regs[R_ISR]=I2C_ISR_STOPF|I2C_ISR_TXE;stops++;}
    else regs[R_ISR]|=I2C_ISR_TC;
}
static uint32_t reg_read(int r) {
    assert(++calls < 5000000);if(!frozen)cycles+=7;
    if(r==R_ISR && fault_phase && !strcmp(tof_trace.phase,fault_phase)
        && tof_trace.byte_index==fault_index) {
        fault_fired=true;
        // flags==0 represents a peripheral that never produces the awaited event.
        return regs[R_ISR]=I2C_ISR_BUSY|fault_flags;
    }
    if(r==R_CR2 && start_pending && !(fault_phase && fault_fired && fault_flags==0)) {
        if(--start_pending==0) {
            regs[R_CR2]&=~I2C_CR2_START;
            regs[R_ISR]=I2C_ISR_BUSY|I2C_ISR_TXE|(direction?I2C_ISR_RXNE:0);
        }
    }
    if(r==R_RXDR) {
        assert(regs[R_ISR]&I2C_ISR_RXNE);assert(rx_count<rx_expected);
        uint32_t data=(rx_count%2)?0xaa:0xeb;rx_count++;completed_byte();return data;
    }
    return regs[r];
}
static void reg_write(int r,uint32_t value) {
    uint32_t old=regs[r];regs[r]=value;
    if(r==R_ICR) {regs[R_ISR]&=~value;return;}
    if(r==R_CR1 && (old&I2C_CR1_PE) && !(value&I2C_CR1_PE)) {
        start_pending=0;
        if(!stuck_bus)regs[R_ISR]=I2C_ISR_TXE;
        return;
    }
    if(r==R_CR2) {
        if(value&I2C_CR2_STOP) {
            manual_stops++;
            if(!stuck_stop) {regs[R_ISR]=I2C_ISR_STOPF|I2C_ISR_TXE;regs[R_CR2]&=~I2C_CR2_STOP;}
            return;
        }
        if(value&I2C_CR2_START) {
            assert(regs[R_CR1]&I2C_CR1_PE);
            assert(((value&I2C_CR2_NBYTES)>>I2C_CR2_NBYTES_Pos)==1);
            assert((value&0x3ff)==(0x29<<1) || (value&0x3ff)==(0x70<<1));
            assert(!(value&I2C_CR2_AUTOEND));
            direction=(value&I2C_CR2_RD_WRN)!=0;
            size_t n=direction?rx_expected:tx_expected;assert(n);
            assert(((value&I2C_CR2_RELOAD)!=0)==(n>1));
            if(starts) {assert(tx_count==tx_expected && !stops);assert(regs[R_ISR]&I2C_ISR_TC);}
            starts++;start_pending=2;regs[R_ISR]=I2C_ISR_BUSY|I2C_ISR_TXE;return;
        }
        if(regs[R_ISR]&I2C_ISR_TCR) {
            assert(((value&I2C_CR2_NBYTES)>>I2C_CR2_NBYTES_Pos)==1);
            size_t remain=direction?rx_expected-rx_count:tx_expected-tx_count;
            assert(remain && (((value&I2C_CR2_RELOAD)!=0)==(remain>1)));
            regs[R_ISR]=I2C_ISR_BUSY|I2C_ISR_TXE|(direction?I2C_ISR_RXNE:0);
        }
    }
    if(r==R_TXDR) {
        assert(!direction && !start_pending && (regs[R_CR1]&I2C_CR1_PE));
        assert(regs[R_ISR]&I2C_ISR_TXE);assert(tx_count<tx_expected);
        tx_log[tx_count++]=value;completed_byte();
    }
}
'''
tests=r'''
static void reset(size_t tx,size_t rx) {
    memset(regs,0,sizeof(regs));regs[R_ISR]=I2C_ISR_TXE;
    cycles=calls=0;irq=masked=frozen=stuck_bus=stuck_stop=direction=false;
    tx_expected=tx;rx_expected=rx;tx_count=rx_count=starts=stops=manual_stops=0;
    start_pending=0;init_count=init_error=0;tof_i2c_ready=true;
    fault_phase=NULL;fault_index=-1;fault_flags=0;fault_fired=false;
    tof_trace=(tof_diag_t){.stage="model-id",.reg=0x010f,.byte_index=-1};
}
static uint8_t tx[255],rx[255];
static void successful(size_t n,size_t m) {
    int ret=tof_i2c_txrx(0x29,n?tx:NULL,n,m?rx:NULL,m);
    if(ret)fprintf(stderr,"unexpected %d %s %d ISR=%x\n",ret,tof_trace.phase,tof_trace.byte_index,tof_trace.isr);
    assert(ret==0 && tx_count==n && rx_count==m);
    assert(starts==(size_t)((n>0)+(m>0)) && stops==1 && !manual_stops);
    assert(!(regs[R_CR1]&I2C_CR1_PE));assert(!memcmp(tx,tx_log,n));
    for(size_t i=0;i<m;i++)assert(rx[i]==((i%2)?0xaa:0xeb));
    assert(!strcmp(tof_trace.phase,"done"));
}
int main(void) {
    for(size_t i=0;i<255;i++)tx[i]=(uint8_t)i;
    size_t shapes[][2]={{1,0},{2,0},{3,0},{93,0},{255,0},{0,1},{0,2},{0,255},{2,1},{2,2},{2,17},{255,255}};
    for(int freq=0;freq<2;freq++)for(int context=0;context<3;context++) {
        for(size_t k=0;k<sizeof(shapes)/sizeof(shapes[0]);k++) {
            size_t n=shapes[k][0],m=shapes[k][1];reset(n,m);
            tof_bus_frequency=freq?400000:100000;irq=context==1;masked=context==2;
            successful(n,m);
        }
    }
    puts("PASS: 72 actual-C transfer cases: 100k/400k, foreground/IRQ/masked, 1..255-byte write/read/repeated START");
    reset(1,0);assert(tof_i2c_txrx(0x70,tx,1,NULL,0)==0);
    assert(starts==1 && stops==1 && tx_count==1);
    puts("PASS: TCA single-byte transfer retained");
    struct {const char *phase;int index;} faults[]={{"write-address",-1},{"write-ready",0},{"write-byte",0},{"write-byte",1},{"read-address",-1},{"read-byte",0},{"read-reload",0},{"read-byte",1},{"stop",1}};
    uint32_t flags[]={I2C_ISR_NACKF|I2C_ISR_TXE,I2C_ISR_NACKF|I2C_ISR_STOPF,I2C_ISR_BERR,I2C_ISR_ARLO,I2C_ISR_OVR,I2C_ISR_TIMEOUT,0};
    for(size_t k=0;k<sizeof(faults)/sizeof(faults[0]);k++)for(size_t j=0;j<sizeof(flags)/sizeof(flags[0]);j++) {
        reset(2,2);fault_phase=faults[k].phase;fault_index=faults[k].index;fault_flags=flags[j];
        int ret=tof_i2c_txrx(0x29,tx,2,rx,2);
        int expected=(flags[j]&I2C_ISR_NACKF)?-MP_ENODEV:(flags[j]?-MP_EIO:-MP_ETIMEDOUT);
        if(!fault_fired || ret!=expected) {fprintf(stderr,"fault %s/%d flags=%x got=%d expected=%d fired=%d\n",faults[k].phase,faults[k].index,flags[j],ret,expected,fault_fired);} assert(fault_fired && ret==expected);
        assert(!strcmp(tof_trace.phase,faults[k].phase) && tof_trace.byte_index==faults[k].index);
        assert(tof_trace.isr==(I2C_ISR_BUSY|flags[j]) && tof_trace.cr2);
        assert(!(regs[R_CR1]&I2C_CR1_PE) && !regs[R_CR2]);
        if(flags[j]&I2C_ISR_ARLO)assert(!manual_stops);
        // Retry on the SAME simulated peripheral after recovery, not reset().
        fault_phase=NULL;tx_count=rx_count=starts=stops=manual_stops=0;
        successful(2,2);
    }
    puts("PASS: 63 fault/timeout cases, exact phase/index/ISR/CR2 preservation, NACK+STOP priority, retry after recovery, no STOP on ARLO");
    reset(2,2);fault_phase="write-byte";fault_index=0;fault_flags=I2C_ISR_STOPF;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_EIO);
    reset(2,2);stuck_bus=true;regs[R_ISR]=I2C_ISR_BUSY;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_EBUSY && !starts);
    assert(!strcmp(tof_trace.phase,"bus-idle"));
    reset(2,2);stuck_bus=stuck_stop=frozen=true;regs[R_ISR]=I2C_ISR_BUSY;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_EBUSY && calls<1500000);
    reset(2,2);frozen=stuck_stop=true;fault_phase="write-address";fault_index=-1;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_ETIMEDOUT && calls<2500000);
    puts("PASS: unexpected STOP, BUSY timeout, frozen-cycle-counter wait/recovery spin caps");
    reset(2,2);tof_i2c_ready=false;irq=true;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_ENODEV && !init_count && !starts);
    reset(2,2);tof_i2c_ready=false;masked=true;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_ENODEV && !init_count);
    reset(2,2);tof_i2c_ready=false;successful(2,2);assert(init_count==1);
    reset(2,2);tof_i2c_ready=false;init_error=-MP_EIO;
    assert(tof_i2c_txrx(0x29,tx,2,rx,2)==-MP_EIO && !starts);
    reset(2,2);cycles=UINT32_MAX-10;successful(2,2);
    reset(2,2);
    assert(tof_i2c_txrx(0x80,tx,2,rx,2)==-MP_EINVAL);
    assert(tof_i2c_txrx(0x29,NULL,2,rx,2)==-MP_EINVAL);
    assert(tof_i2c_txrx(0x29,tx,2,NULL,2)==-MP_EINVAL);
    assert(tof_i2c_txrx(0x29,tx,256,NULL,0)==-MP_EINVAL);
    assert(tof_i2c_txrx(0x29,NULL,0,NULL,0)==-MP_EINVAL);
    assert(!starts && !calls);
    puts("PASS: no lazy init in hard IRQ/masked context, init errors, cycle wraparound, invalid transfers have no MMIO side effects");
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='v17-transport-') as d:
    c=Path(d)/'test.c'; exe=Path(d)/'test';c.write_text(head+functions+tests)
    subprocess.run(['gcc','-std=c99','-Wall','-Wextra','-Werror','-fsanitize=undefined','-g',str(c),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)