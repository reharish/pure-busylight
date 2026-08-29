# Pure Busylight Configuration
# Edit these values to customize USB identity, HID packet matching, and LED pins.

# --- USB Identity ---
VENDOR_ID = 0x27BB
PRODUCT_ID = 0x3BCD
MANUFACTURER = "reharish"
PRODUCT_NAME = "Pure Busylight"

# Physical header pin to ground on boot to show CIRCUITPY USB drive (Pin 20 = GP15)
DRIVE_OVERRIDE_PIN = 20

# --- HID Status Packet Prefixes ---
# Leading bytes of the 64-byte HID output report used to match each status.
BUSY = (0x10, 0x00, 0x0F, 0x00)
AWAY = (0x10, 0x00, 0x0F, 0x0F)
AVAILABLE = (0x10, 0x00, 0x00, 0x0F)

# Seconds without an HID packet before falling back to AWAY (set to 0 or None to disable)
HEARTBEAT_TIMEOUT = 0

# --- LED Hardware Pins (Raspberry Pi Pico physical header pin numbers) ---
RED_LED = 16     # GP12
YELLOW_LED = 17  # GP13
GREEN_LED = 19   # GP14
