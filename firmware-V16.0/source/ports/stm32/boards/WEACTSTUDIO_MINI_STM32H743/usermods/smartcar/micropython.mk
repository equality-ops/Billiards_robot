SMARTCAR_MOD_DIR := $(USERMOD_DIR)

# Build the smartcar C extension into the STM32 firmware.
SRC_USERMOD_C += $(SMARTCAR_MOD_DIR)/modsmartcar.c
SRC_USERMOD_C += $(SMARTCAR_MOD_DIR)/smartcar_extra.c
SRC_USERMOD_C += $(SMARTCAR_MOD_DIR)/smartcar_imu.c
SRC_USERMOD_C += $(SMARTCAR_MOD_DIR)/smartcar_wireless.c
SRC_USERMOD_C += $(SMARTCAR_MOD_DIR)/smartcar_tof.c
