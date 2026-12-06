# Pure Busylight Firmware

CircuitPython firmware that turns a Raspberry Pi Pico (or any native-USB CircuitPython board) into a configurable 64-byte USB HID busylight.

By default it emulates a Kuando Busylight (`0x27BB:0x3BCD`), so any WebHID or desktop app that supports standard busylights can drive it without custom drivers. Everything—USB identity, packet patterns, timeouts, and LED pins—lives in [`config.py`](config.py).

## Files

- [`config.py`](config.py) — Edit this to change `VENDOR_ID`, `PRODUCT_ID`, `PRODUCT_NAME`, status byte prefixes (`BUSY`, `AWAY`, `AVAILABLE`), `HEARTBEAT_TIMEOUT`, and physical LED pin numbers.
- [`boot.py`](boot.py) — Applies the USB identity from `config.py`, exposes the 64-byte HID descriptor (Report ID 0), and hides the `CIRCUITPY` drive on normal boots.
- [`code.py`](code.py) — Reads incoming HID output reports, matches them against `config.py`, and drives the Red, Yellow, and Green LEDs.

---

## Setup

1. Install CircuitPython on your Pico and copy `config.py`, `boot.py`, and `code.py` onto the `CIRCUITPY` drive.
2. Adjust [`config.py`](config.py) if your app uses different VID/PID values, packet prefixes, or GPIO pins.
3. Unplug and replug the USB cable so `boot.py` re-enumerates the device with the new USB identity.

### Linux Permissions (WebHID)

Linux restricts `/dev/hidraw*` devices to root by default. To let browsers access the device, create `/etc/udev/rules.d/99-busylight.rules`:

```udev
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="27bb", ATTRS{idProduct}=="3bcd", MODE="0666", TAG+="uaccess"
```

Then reload udev rules and replug the Pico:

```bash
sudo udevadm control --reload-rules && sudo udevadm trigger
```

---

## Accessing `CIRCUITPY` Again

`boot.py` disables the USB mass-storage drive by default so `CIRCUITPY` doesn't pop up every time you plug it in.

- **Hardware jumper**: Connect **Pin 20 (`GP15`)** to **GND** (e.g., Pin 18) while plugging in USB to mount `CIRCUITPY`.
- **Serial REPL**: Connect to `/dev/ttyACM0` at `115200` baud to inspect `[HID PACKET]` logs or update files directly.

---

## Testing Without Hardware

If you want to test HID traffic before flashing a board, run [`../simulate.py`](../simulate.py) on Linux with USB/IP (`vhci_hcd`).
