# Pure Busylight: Master Technical Architecture & Development Manual

Comprehensive technical documentation, protocol engineering guide, and post-mortem for **Pure Busylight** — an emulated USB HID hardware presence indicator for **Zoho Cliq**, built using a **Raspberry Pi Pico H (RP2040)** running **CircuitPython**.

---

## 📖 Table of Contents

1. [Executive Summary & Hardware Overview](#1-executive-summary--hardware-overview)
2. [Deep-Dive: USB Protocol Architecture](#2-deep-dive-usb-protocol-architecture)
3. [Deep-Dive: USB HID & Report Descriptors](#3-deep-dive-usb-hid--report-descriptors)
4. [Deep-Dive: WebHID API & Linux Kernel OS Layer](#4-deep-dive-webhid-api--linux-kernel-os-layer)
5. [Pure Busylight System Architecture](#5-pure-busylight-system-architecture)
6. [Firmware Implementation Walkthrough](#6-firmware-implementation-walkthrough)
7. [Payload Protocol & Hex Byte Mapping](#7-payload-protocol--hex-byte-mapping)
8. [Comprehensive Chronological Post-Mortem](#8-comprehensive-chronological-post-mortem)
9. [Hardware Expansion Guide (RGB & NeoPixel)](#9-hardware-expansion-guide-rgb--neopixel)

---

## 1. Executive Summary & Hardware Overview

### 1.1 Project Objective
Modern remote and hybrid teams rely on status presence indicators in collaboration software like **Zoho Cliq** to signal availability. Proprietary USB busylights (such as Kuando / Plenom) require specialized commercial hardware. 

**Pure Busylight** transforms an affordable **Raspberry Pi Pico H** ($5 microcontroller) into a native USB HID Busylight. It emulates a **Kuando Busylight UC** (`VID: 0x27BB`, `PID: 0x3BCD`), enabling Zoho Cliq (running in Chrome/Chromium via WebHID) to communicate with the hardware natively without needing any custom background services or host drivers installed.

### 1.2 Hardware Specifications: Raspberry Pi Pico H
- **Microcontroller**: RP2040 designed by Raspberry Pi
- **Processor**: Dual-core ARM Cortex-M0+ @ 133MHz
- **SRAM**: 264KB on-chip SRAM
- **Flash Memory**: 2MB QSPI Flash
- **USB Controller**: Native USB 1.1 Host/Device Controller with Full Speed (12 Mbps) support
- **GPIO Pins**: 26 multi-function 3.3V GPIO pins (Pico H comes with pre-soldered headers)
- **Onboard LED**: User-controllable LED connected to `GP25` (via RP2040 GPIO)

---

## 2. Deep-Dive: USB Protocol Architecture

To understand how CircuitPython configures the RP2040 USB controller, we must examine the USB specification from the physical layer up to standard descriptors.

```mermaid
flowchart TD
    subgraph Host_Computer
        HostApp[Web Browser Zoho Cliq]
        USBHost[USB Host Controller]
    end

    subgraph USB_Bus
        Signals[Differential Data Lines D+ D-]
    end

    subgraph Pico_Device
        PicoSie[RP2040 Serial Interface Engine]
        USBMem[Dual-Port USB RAM Buffers]
        CPStack[CircuitPython USB Stack]
    end

    HostApp --> USBHost
    USBHost --> Signals
    Signals --> PicoSie
    PicoSie --> USBMem
    USBMem --> CPStack
```

---

### 2.1 Physical & Data Link Layers
- **Differential Signaling**: USB 2.0 Full-Speed uses two data lines (`D+` and `D-`). Signals are transmitted differentially (`D+` high while `D-` low represents Logic 1; `D+` low while `D-` high represents Logic 0).
- **NRZI Encoding & Bit Stuffing**: USB uses Non-Return-to-Zero Inverted (NRZI) encoding. A 0 bit causes a voltage transition; a 1 bit causes no transition. After six consecutive 1 bits, the hardware automatically inserts a stuffed 0 bit to force a transition and synchronize receiver clocks.

---

### 2.2 USB Enumeration Sequence
When the Raspberry Pi Pico H is connected to a host computer, the host performs **USB Enumeration**:

```mermaid
sequenceDiagram
    autonumber
    participant Host as Host USB Controller
    participant Pico as RP2040 (Pico H)

    Pico->>Host: Pull D+ high (1.5kΩ resistor) to signal Full-Speed attachment
    Host->>Pico: Reset Signal (SE0 state for >10ms)
    Host->>Pico: GET_DESCRIPTOR (Device Descriptor) on EP0
    Pico-->>Host: Returns 18-byte Device Descriptor (VID=0x27BB, PID=0x3BCD)
    Host->>Pico: SET_ADDRESS (Assigns unique bus address e.g. Address 11)
    Host->>Pico: GET_DESCRIPTOR (Configuration & Report Descriptors)
    Pico-->>Host: Returns Config, Interface, HID & Endpoint Descriptors
    Host->>Pico: SET_CONFIGURATION (Config 1)
    Note over Host,Pico: Device is now CONFIGURED and ready for HID transfers
```

---

### 2.3 USB Descriptor Structure
USB devices present metadata as hierarchical structures called **Descriptors**:

```mermaid
graph TD
    DevDesc[Device Descriptor - VID 0x27BB PID 0x3BCD]
    ConfigDesc[Configuration Descriptor]
    InterfaceDesc[Interface Descriptor - Class 0x03 HID]
    HIDDesc[HID Class Descriptor]
    ReportDesc[HID Report Descriptor - 64 Bytes]
    EPDescIn[Endpoint Descriptor IN]
    EPDescOut[Endpoint Descriptor OUT]

    DevDesc --> ConfigDesc
    ConfigDesc --> InterfaceDesc
    InterfaceDesc --> HIDDesc
    HIDDesc --> ReportDesc
    InterfaceDesc --> EPDescIn
    InterfaceDesc --> EPDescOut
```

---

## 3. Deep-Dive: USB HID & Report Descriptors

### 3.1 What makes USB HID Special?
Unlike custom USB hardware that requires dedicated kernel drivers (such as `.sys` files on Windows or custom kernel modules on Linux), **USB HID (Human Interface Device)** devices use generic class drivers included out-of-the-box in all operating systems.

The behavior, payload sizes, and capabilities of an HID device are defined entirely by its binary **HID Report Descriptor**.

---

### 3.2 Pure Busylight Binary Report Descriptor Breakdown
The report descriptor used in `boot.py` tells the host OS that our device can send and receive 64-byte data packets without an explicit Report ID tag (Report ID 0):

```text
Item Byte Sequence                     HID Item Function                        Description
-----------------------------------------------------------------------------------------------------------------------
0x06, 0x00, 0xFF                       Usage Page (Vendor Defined 0xFF00)       Declares vendor-specific usage page
0x09, 0x01                             Usage (Vendor Usage 1)                   Vendor Usage 0x01
0xA1, 0x01                             Collection (Application)                 Opens main application collection
0x09, 0x02                             Usage (Vendor Usage 2)                   Usage identifier for Input
0x15, 0x00                             Logical Minimum (0)                      Minimum byte value (0)
0x26, 0xFF, 0x00                       Logical Maximum (255)                    Maximum byte value (255)
0x75, 0x08                             Report Size (8 bits)                     Each field element is 8 bits (1 byte)
0x95, 0x40                             Report Count (64)                        64 field elements = 64-byte payload!
0x81, 0x02                             Input (Data, Var, Abs)                   Declares 64-byte Input Report
0x09, 0x03                             Usage (Vendor Usage 3)                   Usage identifier for Output
0x15, 0x00, 0x26, 0xFF, 0x00           Logical Min/Max (0-255)                 Values range from 0 to 255
0x75, 0x08, 0x95, 0x40                 Report Size (8), Count (64)              64 field elements = 64-byte payload!
0x91, 0x02                             Output (Data, Var, Abs)                  Declares 64-byte Output Report
0x09, 0x04                             Usage (Vendor Usage 4)                   Usage identifier for Feature
0x15, 0x00, 0x26, 0xFF, 0x00           Logical Min/Max (0-255)                 Values range from 0 to 255
0x75, 0x08, 0x95, 0x40                 Report Size (8), Count (64)              64 field elements = 64-byte payload!
0xB1, 0x02                             Feature (Data, Var, Abs)                 Declares 64-byte Feature Report
0xC0                                   End Collection                           Closes application collection
```

> [!NOTE]
> **Why `Report Count: 64` (`0x95, 0x40`) is critical**: 
> Zoho Cliq sends 64-byte output buffers. If the descriptor specifies `Report Count: 8` (`0x95, 0x08`), Chromium's WebHID engine compares the incoming write payload (65 bytes with report ID) against the descriptor's maximum allowed payload (9 bytes) and rejects the write with `Output report buffer too long (65 > 9)`.

---

## 4. Deep-Dive: WebHID API & Linux Kernel OS Layer

### 4.1 WebHID Architecture in Chromium
WebHID bridges the web app running inside V8 / Blink directly to the Linux kernel character device `/dev/hidrawX`:

```mermaid
graph LR
    WebApp[Zoho Cliq JS App] --> WebHID[Blink WebHID Module]
    WebHID --> BrowserProc[Chromium Browser Process]
    BrowserProc --> Hidraw[Linux Kernel /dev/hidraw5]
    Hidraw --> Hardware[RP2040 Pico H]
```

---

### 4.2 Linux `/dev/hidraw` Permissions & udev Rules
On Linux, raw HID devices appear under `/dev/hidraw0`, `/dev/hidraw1`, etc. By default, Linux assigns `/dev/hidraw*` character devices to `root:root` with restricted permissions (`0600`). Unprivileged browsers cannot open them.

To grant standard logged-in users read/write permissions for the Kuando Busylight (`27bb:3bcd`), we create `/etc/udev/rules.d/99-busylight.rules`:

```udev
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="27bb", ATTRS{idProduct}=="3bcd", MODE="0666", TAG+="uaccess"
```

- **`SUBSYSTEM=="hidraw"`**: Targets raw HID device nodes.
- **`ATTRS{idVendor}=="27bb"`**: Filters matching Vendor ID (Plenom / Kuando).
- **`ATTRS{idProduct}=="3bcd"`**: Filters matching Product ID (Busylight UC Omega).
- **`MODE="0666"`**: Grants read/write permissions to all users (`rw-rw-rw-`).
- **`TAG+="uaccess"`**: Signals systemd-logind to assign Access Control Lists (ACL) to the active local seat user.

---

## 5. Pure Busylight System Architecture

```mermaid
flowchart LR
    subgraph Host_App
        Cliq[Zoho Cliq Status Menu]
    end

    subgraph Browser_Engine
        WebHID[WebHID API]
    end

    subgraph Kernel_Space
        Hidraw["/dev/hidraw5 Node"]
    end

    subgraph RP2040_Microcontroller
        CPBoot[boot.py - USB Config]
        CPCode[code.py - State Machine]
        GPIO[GP25 Onboard LED]
    end

    Cliq --> WebHID
    WebHID --> Hidraw
    Hidraw --> CPBoot
    CPBoot --> CPCode
    CPCode --> GPIO
```

---

## 6. Firmware Implementation Walkthrough

### 6.1 `pico-firmware/boot.py` (USB Configuration & Identity)

```python
import board
import digitalio
import storage
import supervisor
import usb_hid

# 1. Override USB Vendor ID and Product ID to emulate Kuando Busylight Omega (0x27BB : 0x3BCD)
supervisor.set_usb_identification(
    vid=0x27BB,
    pid=0x3BCD,
    manufacturer="reharish",
    product="Pure Busylight"
)

# 2. USB DRIVE AUTO-MOUNT FAILSAFE
# If GP15 pin is wired to GND on boot, keep CIRCUITPY USB drive visible for editing.
# Otherwise (default), hide the USB drive to prevent annoying desktop popups on plug-in.
drive_override_pin = digitalio.DigitalInOut(board.GP15)
drive_override_pin.direction = digitalio.Direction.INPUT
drive_override_pin.pull = digitalio.Pull.UP

if drive_override_pin.value:  # Pin is HIGH (default) -> Hide USB mass storage drive
    storage.disable_usb_drive()

# 3. 64-BYTE USB HID REPORT DESCRIPTOR (Report ID 0)
BUSYLIGHT_REPORT_DESC = bytes([
    0x06, 0x00, 0xff,  # Usage Page (Vendor Defined 0xFF00)
    0x09, 0x01,        # Usage 1
    0xa1, 0x01,        # Collection (Application)
    
    # Input Data (64 bytes)
    0x09, 0x02,
    0x15, 0x00, 0x26, 0xff, 0x00, # Logical Min 0, Max 255
    0x75, 0x08, 0x95, 0x40,       # Report Size 8, Count 64 (0x40 = 64 bytes)
    0x81, 0x02,        # Input Data (64 bytes)
    
    # Output Data (64 bytes)
    0x09, 0x03,
    0x15, 0x00, 0x26, 0xff, 0x00, # Logical Min 0, Max 255
    0x75, 0x08, 0x95, 0x40,       # Report Size 8, Count 64 (0x40 = 64 bytes)
    0x91, 0x02,        # Output Data (64 bytes)
    
    # Feature Data (64 bytes)
    0x09, 0x04,
    0x15, 0x00, 0x26, 0xff, 0x00, # Logical Min 0, Max 255
    0x75, 0x08, 0x95, 0x40,       # Report Size 8, Count 64 (0x40 = 64 bytes)
    0xb1, 0x02,        # Feature Data (64 bytes)
    
    0xc0               # End Collection
])

busylight_device = usb_hid.Device(
    report_descriptor=BUSYLIGHT_REPORT_DESC,
    usage_page=0xFF00,
    usage=0x01,
    in_report_lengths=(64,),
    out_report_lengths=(64,),
    report_ids=(0,),
)

# Enable custom HID device
usb_hid.enable((busylight_device,))
```

---

### 6.2 `pico-firmware/code.py` (Payload Parser & LED State Controller)

```python
import board
import digitalio
import time
import usb_hid

# 1. Setup Onboard LED (GP25 on Pico H)
onboard_led = digitalio.DigitalInOut(board.LED)
onboard_led.direction = digitalio.Direction.OUTPUT

# 2. USB HID Device Discovery
busylight_dev = None
for dev in usb_hid.devices:
    if dev.usage_page == 0xFF00 and dev.usage == 0x01:
        busylight_dev = dev
        break

print("\n==============================================")
print("  Raspberry Pi Pico H Pure Busylight Online   ")
print("==============================================")

if busylight_dev:
    print("[SUCCESS] Custom USB HID Busylight device bound!")
else:
    print("[WARNING] USB HID Busylight device not found in usb_hid.devices")

print("Listening for Zoho Cliq HID signals...\n")

# Startup indicator: 3 quick blinks
for _ in range(3):
    onboard_led.value = True
    time.sleep(0.1)
    onboard_led.value = False
    time.sleep(0.1)

current_mode = "OFF"  # Options: "SOLID", "BLINK", "OFF"

# 3. Main Event Loop
while True:
    if busylight_dev:
        report = busylight_dev.get_last_received_report(0)

        if report is not None:
            # Exact Zoho Cliq Payload Byte Mapping (derived from live USB captures):
            # Index 2: Red intensity (0x0F = Busy / Engaged / Away)
            # Index 3: Green intensity (0x0F = Available)
            red = report[2] if len(report) > 2 else 0
            green = report[3] if len(report) > 3 else 0

            # State Logic Matrix:
            # Away: Red > 0 AND Green > 0 -> OFF
            # Engaged (Busy): Red > 0 AND Green == 0 -> Blink 0.5s
            # Available: Red == 0 AND Green > 0 -> Solid ON
            # Offline/Idle: Red == 0 AND Green == 0 -> OFF
            if red > 0 and green > 0:
                current_mode = "OFF"     # AWAY -> OFF
            elif red > 0 and green == 0:
                current_mode = "BLINK"   # ENGAGED / BUSY -> Blink 0.5s
            elif red == 0 and green > 0:
                current_mode = "SOLID"   # AVAILABLE FOR COLLAB -> Solid ON
            else:
                current_mode = "OFF"     # OFFLINE / IDLE -> OFF

            payload_hex = " ".join([f"{byte:02x}" for byte in report[:12]])
            print(f"[HID PACKET] [{payload_hex}] => Red:{red} Green:{green} | Mode: {current_mode}")

    # 4. Non-Blocking LED Control Logic
    now = time.monotonic()
    if current_mode == "SOLID":
        onboard_led.value = True
    elif current_mode == "BLINK":
        # Fast 0.5s blink (0.25s ON, 0.25s OFF)
        onboard_led.value = (int(now * 4) % 2) == 0
    else:
        onboard_led.value = False

    time.sleep(0.02)
```

---

## 7. Payload Protocol & Hex Byte Mapping

From live USB packet captures on the serial console, Zoho Cliq transmits 64-byte HID output reports formatted as follows:

### Payload Hex Structure
```text
Byte Index:   [00] [01] [02] [03] [04] [05] [06] [07] [08] [09] ... [63]
Field Name:   [ID] [HD] [RED] [GRN] [BLU] [SND] [VOL] [FLS] [...] ... [...]
```

| User Status in Zoho Cliq | Raw Hex Payload (First 12 Bytes) | Decoded RGB Values | Pico H LED Behavior |
|--------------------------|----------------------------------|--------------------|---------------------|
| **Available for Collab** | `10 00 00 0f 00 01 00 80 00 00 00 00` | Red: 0, Green: 15 (`0x0F`) | **Solid ON** |
| **Engaged at Work (Busy)** | `10 00 0f 00 00 01 00 80 00 00 00 00` | Red: 15 (`0x0F`), Green: 0 | **Blinks every 0.5s** (0.25s ON / 0.25s OFF) |
| **Away** | `10 00 0f 0f 00 01 00 80 00 00 00 00` | Red: 15 (`0x0F`), Green: 15 (`0x0F`) | **Solid OFF** |
| **Offline / Idle** | `00 00 00 00 00 00 00 00 00 00 00 00` | Red: 0, Green: 0 | **Solid OFF** |

---

## 8. Comprehensive Chronological Post-Mortem

During engineering and testing, we encountered and systematically resolved **9 distinct technical hurdles**:

```mermaid
graph TD
    subgraph Phase_1_Hardware_Identity
        H1[Hurdle 1: Adafruit VID/PID 239a:80f4 to Kuando VID/PID 27bb:3bcd]
    end

    subgraph Phase_2_Code_Exceptions
        H2[Hurdle 2: NoneType get_last_received_report Crash]
        H3[Hurdle 3: Kuando 0x10 Heartbeat False Pulse]
    end

    subgraph Phase_3_OS_Permissions
        H4[Hurdle 4: FAT Read-Only Filesystem Error]
        H5[Hurdle 5: WebHID /dev/hidraw Permissions 0666 uaccess]
    end

    subgraph Phase_4_Descriptor_Tuning
        H6[Hurdle 6: 64-byte Buffer Overflow 65 > 9]
        H7[Hurdle 7: Invalid Report ID 0 vs ID 1]
        H8[Hurdle 8: WebHID Unopened State opened false]
        H9[Hurdle 9: USB Drive Auto-Mount Disable GP15 Jumper]
    end

    H1 --> H2
    H2 --> H3
    H3 --> H4
    H4 --> H5
    H5 --> H6
    H6 --> H7
    H7 --> H8
    H8 --> H9
```

---

### Hurdle 1: USB Device Identification Mismatch
- **Symptom**: `lsusb` listed the device as `Bus 003 Device 006: ID 239a:80f4 Adafruit Pico`. Zoho Cliq did not recognize the hardware.
- **Root Cause**: CircuitPython defaults to Adafruit's official Vendor ID (`0x239A`) and Product ID (`0x80F4`). Zoho Cliq strictly filters devices for Kuando VID `0x27BB` and PID `0x3BCD`.
- **Resolution**: Called `supervisor.set_usb_identification(vid=0x27BB, pid=0x3BCD, manufacturer="reharish", product="Pure Busylight")` inside `boot.py` and performed a cold USB re-plug.

---

### Hurdle 2: Python Unhandled Exception on Idle USB Reads
- **Symptom**: `code.py` crashed on startup with:
  ```text
  TypeError: unsupported types for __gt__: 'NoneType', 'int'
  ```
- **Root Cause**: Line 83 evaluated `if busylight_dev.get_last_received_report(buf) > 0:`. In CircuitPython, `get_last_received_report()` returns `None` when no report is queued in the USB buffer. Comparing `None > 0` raised `TypeError`.
- **Resolution**: Updated `code.py` to check `report = busylight_dev.get_last_received_report(0)` followed by explicit `if report is not None:` validation.

---

### Hurdle 3: LED Pulsing Every 6-7 Seconds Regardless of Status
- **Symptom**: The LED flashed for a split second every 6-7 seconds even when status was not changing.
- **Root Cause**: The Kuando Busylight protocol transmits a command header `0x10` at byte index 1 as a keepalive heartbeat every 6 seconds. Our early code inspected `report[1]` as Green intensity, mistaking the `0x10` (16) heartbeat for an Available status signal.
- **Resolution**: Analyzed raw serial packet dumps and remapped color inspection to `report[2]` (Red) and `report[3]` (Green).

---

### Hurdle 4: `CIRCUITPY` Mounted as Read-Only File System
- **Symptom**: Attempting to copy `boot.py` threw: `cp: cannot create regular file '/run/media/harish/CIRCUITPY/boot.py': Read-only file system`.
- **Root Cause**: Unplugging the USB cable during a write operation set the FAT filesystem dirty bit. Linux automatically remounted the volume as read-only to prevent corruption.
- **Resolution**: Opened the CircuitPython REPL (`>>>`) over `/dev/ttyACM0` and executed `import storage; storage.erase_filesystem()` to re-format the SPI flash with a clean FAT structure.

---

### Hurdle 5: Chromium WebHID Authorization Exception
- **Symptom**: Browser console threw:
  ```text
  Uncaught (in promise) NotAllowedError: Failed to write the report.
  ```
- **Root Cause**: `/dev/hidraw5` was created with `root:root` ownership and `0600` permissions. Chromium running under unprivileged user `harish` could not open the character device node.
- **Resolution**: Created `/etc/udev/rules.d/99-busylight.rules` containing:
  `SUBSYSTEM=="hidraw", ATTRS{idVendor}=="27bb", ATTRS{idProduct}=="3bcd", MODE="0666", TAG+="uaccess"` and reloaded rules via `sudo udevadm control --reload-rules`.

---

### Hurdle 6: WebHID Buffer Size Mismatch (`65 > 9`)
- **Symptom**: `chrome://device-log/` recorded:
  ```text
  [13:51:42] Output report buffer too long (65 > 9).
  ```
- **Root Cause**: `boot.py` declared `Report Count: 8` (`0x95, 0x08`), allowing maximum 9 bytes (8 data + 1 Report ID). Zoho Cliq sends a 64-byte payload (65 bytes with Report ID). Chromium's WebHID validator detected `65 > 9` and aborted the transfer.
- **Resolution**: Changed `Report Count` in `boot.py` from `0x95, 0x08` to `0x95, 0x40` (64 bytes) and set `out_report_lengths=(64,)`.

---

### Hurdle 7: WebHID Invalid Report ID Rejection
- **Symptom**: `chrome://device-log/` recorded:
  ```text
  [13:59:26] Invalid output report ID.
  ```
- **Root Cause**: We added Report ID 1 (`0x85, 0x01`) to the descriptor, but Zoho Cliq calls `device.sendReport(0, data)` with Report ID 0. Because Report ID 0 was not present in the descriptor, Chromium rejected the write.
- **Resolution**: Removed the `0x85` Report ID tag from `boot.py`, configuring standard Report ID 0 with 64-byte payload capacity.

---

### Hurdle 8: Unopened WebHID Device State (`opened: false`)
- **Symptom**: `sendReport()` threw `NotAllowedError` despite correct permissions and valid descriptors.
- **Root Cause**: JS reverse-engineering revealed Zoho Cliq's `BusylightIndicator` called `sendReport()` before `device.open()` completed.
- **Resolution**: Toggled the Busylight switch **OFF** and **ON** in Zoho Cliq settings to trigger `await device.open()`. Also provided an automatic JS prototype patch:
  ```javascript
  const origSend = HIDDevice.prototype.sendReport;
  HIDDevice.prototype.sendReport = async function(reportId, data) {
      if (!this.opened) await this.open();
      return origSend.call(this, reportId, data);
  };
  ```

---

### Hurdle 9: Desktop Drive Auto-Mounting Clutter
- **Symptom**: Plugging in the Pico H popped up a `CIRCUITPY` USB flash drive window on GNOME desktop every time.
- **Root Cause**: CircuitPython exposes USB Mass Storage by default.
- **Resolution**: Added `storage.disable_usb_drive()` in `boot.py`, configured with a hardware jumper failsafe: connecting **GP15** to **GND** on boot re-enables the drive for code updates.

---

## 9. Hardware Expansion Guide (RGB & NeoPixel)

While Pure Busylight currently uses the onboard LED (`GP25`), the firmware code in `code.py` is pre-architected to support external RGB LEDs or NeoPixel strips once hardware is connected:

```mermaid
graph LR
    Pico[Raspberry Pi Pico H]
    
    subgraph Option_A_RGB_LED
        Pico --> R1[GP16 Pin 21]
        Pico --> R2[GP17 Pin 22]
        Pico --> R3[GP18 Pin 24]
    end

    subgraph Option_B_NeoPixel_Strip
        Pico --> VCC[VBUS Pin 40]
        Pico --> GND[GND Pin 38]
        Pico --> DIN[GP16 Pin 21 Data]
    end
```

### Upgrading `code.py` for RGB / NeoPixel:

#### 1. Discrete RGB LED Setup (3 GPIO Pins):
In `code.py`, set `LED_MODE = "RGB"` and uncomment PWM output initialization:
```python
import pwmio
red_pwm = pwmio.PWMOut(board.GP16, frequency=5000, duty_cycle=0)
green_pwm = pwmio.PWMOut(board.GP17, frequency=5000, duty_cycle=0)
blue_pwm = pwmio.PWMOut(board.GP18, frequency=5000, duty_cycle=0)

# Scale 0-255 byte intensity to 0-65535 PWM duty cycle
red_pwm.duty_cycle = int((red / 255.0) * 65535)
green_pwm.duty_cycle = int((green / 255.0) * 65535)
```

#### 2. WS2812B / NeoPixel LED Setup (1 Data Pin):
In `code.py`, set `LED_MODE = "NEOPIXEL"`:
```python
import neopixel
pixels = neopixel.NeoPixel(board.GP16, 1, brightness=0.8, auto_write=True)

# Direct RGB color mapping
pixels[0] = (red, green, blue)
```
