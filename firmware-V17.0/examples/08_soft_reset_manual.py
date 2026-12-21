# MANUAL TEST ONLY: no automatic reset, no motion. Disconnect motor power.
# Run once, press Ctrl+D at REPL or Thonny Stop/Restart, then run again.
# Both runs should recreate ticker(1) / motor0 without 'already running'.
# This intentionally leaves objects active on returning to REPL.
from smartcar import ticker, MOTOR_CONTROLLER

motor = MOTOR_CONTROLLER(0, 13000, duty=0)
pit = ticker(1)
pit.start(10)
print("Zero-duty motor0 and ticker(1) active. Soft-reset now, then rerun.")
print("To stop without reset: pit.stop(); motor.deinit()")
