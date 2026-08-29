# Raspberry Pi Pico H DIY Busylight for Zoho Cliq

This folder contains the complete, ready-to-flash CircuitPython firmware for the **Raspberry Pi Pico H** DIY Busylight.

---

## 📁 Maintained Firmware Files

- 📄 [`pico-firmware/boot.py`](file:///home/harish/Harish/temp/pure-busylight/pico-firmware/boot.py): Sets USB VID/PID (`0x27BB:0x3BCD`), configures 64-byte HID descriptors, and disables USB mass storage auto-mounting (`CIRCUITPY`).
- 📄 [`pico-firmware/code.py`](file:///home/harish/Harish/temp/pure-busylight/pico-firmware/code.py): Decodes Zoho Cliq raw payloads and controls LED behavior:
  - **Available for Collab**: Solid ON
  - **Busy / Engaged**: Blinks every 0.5s (0.25s ON, 0.25s OFF)
  - **Away / Offline**: OFF

---

## 🔌 USB Drive Auto-Mount Control & Failsafe

To keep your system clean, `CIRCUITPY` mass storage drive **will not auto-mount** when connected to USB.

### How to re-enable `CIRCUITPY` drive for editing:
- **Option 1 (Hardware Pin)**: Connect **GP15** pin to **GND** while plugging into USB. The `CIRCUITPY` drive will mount for editing.
- **Option 2 (Safe Mode)**: Press the Pico H reset button twice quickly (or double-tap `BOOTSEL`) to force Safe Mode.

---

## 🛡️ WebHID Linux Permissions Rule

Ensure `/etc/udev/rules.d/99-busylight.rules` contains:
```udev
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="27bb", ATTRS{idProduct}=="3bcd", MODE="0666", TAG+="uaccess"
```
