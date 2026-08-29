import board
import digitalio
import storage
import supervisor
import usb_hid

import config

# Map physical Pico header pin numbers to GPIO names
HEADER_PIN_MAP = {
    1: "GP0", 2: "GP1", 4: "GP2", 5: "GP3", 6: "GP4", 7: "GP5",
    9: "GP6", 10: "GP7", 11: "GP8", 12: "GP9", 14: "GP10", 15: "GP11",
    16: "GP12", 17: "GP13", 19: "GP14", 20: "GP15", 21: "GP16", 22: "GP17",
    24: "GP18", 25: "GP19", 26: "GP20", 27: "GP21", 29: "GP22",
    31: "GP26", 32: "GP27", 34: "GP28",
}

# Override USB Vendor ID and Product ID
supervisor.set_usb_identification(
    vid=config.VENDOR_ID,
    pid=config.PRODUCT_ID,
    manufacturer=config.MANUFACTURER,
    product=config.PRODUCT_NAME,
)

# USB Drive Auto-Mount Control:
# Ground DRIVE_OVERRIDE_PIN on boot to show CIRCUITPY for editing.
override_gpio = getattr(board, HEADER_PIN_MAP[config.DRIVE_OVERRIDE_PIN])
drive_override_pin = digitalio.DigitalInOut(override_gpio)
drive_override_pin.direction = digitalio.Direction.INPUT
drive_override_pin.pull = digitalio.Pull.UP

if drive_override_pin.value:
    storage.disable_usb_drive()

# 64-byte USB HID Report Descriptor (Report ID 0)
BUSYLIGHT_REPORT_DESC = bytes([
    0x06, 0x00, 0xFF,  # Usage Page (Vendor Defined 0xFF00)
    0x09, 0x01,        # Usage 1
    0xA1, 0x01,        # Collection (Application)

    # Input Data (64 bytes)
    0x09, 0x02,
    0x15, 0x00, 0x26, 0xFF, 0x00,
    0x75, 0x08, 0x95, 0x40,
    0x81, 0x02,

    # Output Data (64 bytes)
    0x09, 0x03,
    0x15, 0x00, 0x26, 0xFF, 0x00,
    0x75, 0x08, 0x95, 0x40,
    0x91, 0x02,

    # Feature Data (64 bytes)
    0x09, 0x04,
    0x15, 0x00, 0x26, 0xFF, 0x00,
    0x75, 0x08, 0x95, 0x40,
    0xB1, 0x02,

    0xC0,              # End Collection
])

busylight_device = usb_hid.Device(
    report_descriptor=BUSYLIGHT_REPORT_DESC,
    usage_page=0xFF00,
    usage=0x01,
    in_report_lengths=(64,),
    out_report_lengths=(64,),
    report_ids=(0,),
)

usb_hid.enable((busylight_device,))
