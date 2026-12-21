from pathlib import Path
r=Path(r'D:\Users\billiards_robot\firmware-V14.0')
p=r/'API_COMPATIBILITY.txt'
p.write_text('''V14新增/行为变化：
ticker.callback(fn, *, hard=False, max_pending=64)
- 原来的callback(fn)语法保持兼容，但默认从硬中断改为VM延后回调。
- hard=True才是原有实时上下文，不能分配堆；max_pending在硬模式不生效。
- 回调仍接收ticker对象，capture_list始终在C硬中断执行。
- max_pending是通知次数上限，不是数据帧队列；范围1..65535。
- 每次start()/callback()建立新会话并清零回调统计。ticks只在start清零。
- stop()/callback(None)/替换回调/重启会取消旧pending，不保证排空，正在执行的回调不被强制中止。
- stop之后仍可stats；旧queued项可能尚未从VM调度队列消费，但不会运行用户回调。
- stats()新建dict，请在前台或soft回调调用，不适用于hard=True回调。

stats字段（整数）：
ticks：本次start后的硬中断计数（沿用32位，可回绕）。
pending：当前会话尚未开始的通知数，不含正在执行的回调。
executed：开始执行的回调次数，包含最后抛出异常的那一次。
dropped：max_pending已满而丢弃的新通知数。
cancelled：当前会话中因stop/异常等取消的待处理通知数。
schedule_full：全局调度队列满的尝试次数，不等于丢失次数。
errors：默认soft用户回调的未捕获异常次数；出现后禁用该回调，C采集继续。
max_pending：配置上限。
hard / queued / running / callback_enabled：0或1，queued包含正在执行或尚未消费的旧调度项。
除ticks外统计计数器达到UINT32_MAX后饱和。
只要持续启用回调、没有换会话且ticks未回绕，可用ticks、executed、pending、dropped、cancelled
核对通知处理。配置切换、异常后禁用等场景不能机械套用同一计数等式。

兼容性边界：默认soft Python回调延迟/抖动，不是PID硬实时保证；多Python回调不并行；
可以分配对象不代表允许无限耗时。短关键控制需使用受限hard代码或单独C实现。
本次不更改V13 TOF和其他外围API。

---- 以下继承V13及更早版本的外围API说明 ----
''' + p.read_text(encoding='utf-8-sig'),encoding='utf-8',newline='\n')
p=r/'PIN_ASSIGNMENT.txt'
p.write_text('V14.0：不改变V13引脚/定时器分配。ticker(0/1/2/3)仍为TIM12/13/14/6。\n\n'+p.read_text(encoding='utf-8-sig'),encoding='utf-8',newline='\n')
p=r/'examples/README.txt'
p.write_text('V14新增：18_ticker_soft_alloc.py；19_ticker_soft_lifecycle.py；20_ticker_hard_explicit.py。\n以下旧例中的callback(fn)在V14默认成为soft回调，采集仍在C硬中断。\n\n'+p.read_text(encoding='utf-8-sig'),encoding='utf-8',newline='\n')
# Explicit static invariants; actual behavior covered by C mock, not these token checks.
p=r/'tests/check_source.py'
s=p.read_text(encoding='utf-8-sig')
s+='''\nassert "init_args[9] = mp_const_true" in mod  # C capture stays hard
assert "MP_QSTR_hard, MP_ARG_KW_ONLY | MP_ARG_BOOL, {.u_bool = false}" in mod
assert "MP_QSTR_max_pending" in mod and "MP_QSTR_stats" in mod
assert "self->dispatch == job" in mod
assert "mp_sched_schedule" in mod and "smartcar_ticker_counter_inc(&job->dropped)" in mod
assert "gc_unlock(" not in mod and "gc_lock(" not in mod
cfg=(board / "mpconfigboard.h").read_text()
assert "smartcar_ticker_deinit_all(), smartcar_extra_deinit_all(), boardctrl_start_soft_reset(state)" in cfg
print("PASS: V14 deferred default, bounded notification accounting, preserved hard capture and cleanup chain")
'''
p.write_text(s,encoding='utf-8',newline='\n')
