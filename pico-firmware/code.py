import board
import digitalio
import supervisor
import time
import usb_hid

import config

# Map physical Pico header pin numbers (1-40) to CircuitPython board GPIO pins
HEADER_PIN_MAP = {
    1: "GP0", 2: "GP1", 4: "GP2", 5: "GP3", 6: "GP4", 7: "GP5",
    9: "GP6", 10: "GP7", 11: "GP8", 12: "GP9", 14: "GP10", 15: "GP11",
    16: "GP12", 17: "GP13", 19: "GP14", 20: "GP15", 21: "GP16", 22: "GP17",
    24: "GP18", 25: "GP19", 26: "GP20", 27: "GP21", 29: "GP22",
    31: "GP26", 32: "GP27", 34: "GP28",
}


def init_led(header_pin):
    """Initialize a DigitalInOut LED from a physical Pico header pin number."""
    if header_pin not in HEADER_PIN_MAP:
        raise ValueError(f"Header pin {header_pin} is not a valid GPIO pin")
    led = digitalio.DigitalInOut(getattr(board, HEADER_PIN_MAP[header_pin]))
    led.direction = digitalio.Direction.OUTPUT
    led.value = False
    return led


leds = {
    "R": init_led(config.RED_LED),
    "Y": init_led(config.YELLOW_LED),
    "G": init_led(config.GREEN_LED),
}


def set_ryg(r=False, y=False, g=False):
    """Drive Red, Yellow, and Green LEDs uniformly."""
    leds["R"].value = r
    leds["Y"].value = y
    leds["G"].value = g


# USB HID Discovery
busylight_dev = None
for dev in usb_hid.devices:
    if dev.usage_page == 0xFF00 and dev.usage == 0x01:
        busylight_dev = dev
        break

print("\n==============================================")
print(f"  {config.PRODUCT_NAME} Online")
print("==============================================")

if busylight_dev:
    print("[SUCCESS] Custom USB HID Busylight device bound!")
else:
    print("[WARNING] USB HID Busylight device not found in usb_hid.devices")

print(f"RYG Pins -> R: Pin {config.RED_LED}, Y: Pin {config.YELLOW_LED}, G: Pin {config.GREEN_LED}")
print("Listening for HID signals...\n")

# Startup indicator: sequential R -> Y -> G self-test
for color in ("R", "Y", "G"):
    set_ryg(r=(color == "R"), y=(color == "Y"), g=(color == "G"))
    time.sleep(0.2)
set_ryg()

STATUS_PATTERNS = (
    ("AWAY", bytes(config.AWAY)),
    ("BUSY", bytes(config.BUSY)),
    ("AVAILABLE", bytes(config.AVAILABLE)),
)

STATUS_MAP = {
    "BUSY": (True, False, False),
    "AWAY": (False, True, False),
    "AVAILABLE": (False, False, True),
    "OFF": (False, False, False),
}


def match_status(report):
    """Match an incoming HID report against configured status byte prefixes."""
    for status, pattern in STATUS_PATTERNS:
        if len(report) >= len(pattern) and bytes(report[:len(pattern)]) == pattern:
            return status
    return "OFF"


current_status = "OFF"
last_packet_time = time.monotonic()

while True:
    now = time.monotonic()

    if not supervisor.runtime.usb_connected or not busylight_dev:
        if current_status != "OFF":
            current_status = "OFF"
            set_ryg(*STATUS_MAP[current_status])
            print("[USB DISCONNECTED] LEDs OFF")
    else:
        report = busylight_dev.get_last_received_report(0)

        if report is not None:
            last_packet_time = now
            current_status = match_status(report)
            set_ryg(*STATUS_MAP[current_status])

            payload_hex = " ".join(f"{byte:02x}" for byte in report[:12])
            print(f"[HID PACKET] [{payload_hex}] => Status: {current_status}")
        elif (
            config.HEARTBEAT_TIMEOUT
            and current_status != "AWAY"
            and (now - last_packet_time) > config.HEARTBEAT_TIMEOUT
        ):
            current_status = "AWAY"
            set_ryg(*STATUS_MAP[current_status])
            print("[HID TIMEOUT] No packets received => Status: AWAY")

    time.sleep(0.02)
