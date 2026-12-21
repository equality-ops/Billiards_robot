# V14 board acceptance: deferred callback lifecycle; no external peripherals.
from smartcar import ticker
import micropython
import time

micropython.alloc_emergency_exception_buf(256)
pit = ticker(0)
count = 0
new_count = 0


def counted(t):
    global count
    count += 1
    # Real allocations and GC inside a deferred callback.
    obj = {"n": count, "text": str(count), "data": [count]}
    assert obj["data"][0] == count
    if count % 20 == 0:
        import gc
        gc.collect()


def replacement(t):
    global new_count
    new_count += 1


def replace_from_callback(t):
    t.stop()
    t.callback(replacement)
    t.start(10)


def raises(t):
    raise ValueError("V14 intentional soft-callback test exception")


def deliberately_slow(t):
    # Deliberately overload a 5ms ticker to verify reported drops.
    # Do NOT copy this delay into production control callbacks.
    time.sleep_ms(40)


try:
    pit.callback(counted, max_pending=128)
    pit.start(10)
    time.sleep_ms(500)
    pit.stop()
    s = pit.stats()
    assert count == s["executed"] and count > 0
    assert s["ticks"] == s["executed"] + s["cancelled"] + s["dropped"]
    assert s["errors"] == 0
    before = count
    time.sleep_ms(50)
    assert count == before
    print("PASS allocations/GC/stop/accounting", s)

    pit.callback(replace_from_callback)
    pit.start(10)
    time.sleep_ms(200)
    pit.stop()
    assert new_count > 0
    print("PASS callback can stop/replace/restart ticker")

    pit.callback(raises)
    pit.start(10)
    time.sleep_ms(100)
    s = pit.stats()
    assert s["errors"] == 1 and s["callback_enabled"] == 0
    ticks = pit.ticks()
    time.sleep_ms(100)
    assert pit.ticks() > ticks  # hard capture interrupt still runs
    pit.stop()
    print("PASS exception disables only Python callback", s)

    pit.callback(deliberately_slow, max_pending=2)
    pit.start(5)
    time.sleep_ms(500)
    pit.stop()
    s = pit.stats()
    assert s["dropped"] > 0 and s["pending"] == 0
    assert s["ticks"] == s["executed"] + s["cancelled"] + s["dropped"]
    print("PASS intentional overload is visible", s)
finally:
    pit.stop()

# Finally, run example 18, Ctrl+D during activity, then rerun at least 20 times.
# Confirm no callback from the old VM and no 'ticker already running' error.
# This script alone does NOT perform true VM soft resets.
