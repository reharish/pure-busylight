# Pure Busylight: Technical Architecture & Walkthrough

A complete technical guide and development post-mortem for **Pure Busylight** — a configurable, platform-agnostic USB HID presence indicator built on the **Raspberry Pi Pico H (RP2040)** running **CircuitPython**, plus a matching USB/IP simulator (`simulate.py`).

---

## Table of Contents

1. [Executive Summary & Hardware Overview](#1-executive-summary--hardware-overview)
2. [Deep-Dive: USB Protocol Architecture](#2-deep-dive-usb-protocol-architecture)
3. [Deep-Dive: USB HID & Report Descriptors](#3-deep-dive-usb-hid--report-descriptors)
4. [Deep-Dive: WebHID API & Linux Kernel OS Layer](#4-deep-dive-webhid-api--linux-kernel-os-layer)
5. [Pure Busylight System Architecture](#5-pure-busylight-system-architecture)
6. [Firmware & Simulator Walkthrough](#6-firmware--simulator-walkthrough)
7. [Payload Protocol & Hex Byte Mapping](#7-payload-protocol--hex-byte-mapping)
8. [Chronological Post-Mortem: Hurdles & Fixes](#8-chronological-post-mortem-hurdles--fixes)
9. [Hardware Expansion Guide (RGB & NeoPixel)](#9-hardware-expansion-guide-rgb--neopixel)

---

## 1. Executive Summary & Hardware Overview

### 1.1 Project Objective
**Pure Busylight** turns an inexpensive **Raspberry Pi Pico H** (or any native-USB CircuitPython board) into a driverless USB HID busylight. By default it emulates a **Kuando Busylight UC** (`VID: 0x27BB`, `PID: 0x3BCD`), allowing any WebHID-capable browser app or desktop client (tested with Zoho Cliq) to drive physical status LEDs directly.

All USB identity values, HID packet byte prefixes, heartbeat timeout, and physical header pin mappings live in a single [`pico-firmware/config.py`](../pico-firmware/config.py) file (with matching top-level constants in [`simulate.py`](../simulate.py)).

### 1.2 Hardware Specifications: Raspberry Pi Pico H
- **Microcontroller**: RP2040 (Dual-core ARM Cortex-M0+ @ 133 MHz, 264 KB SRAM, 2 MB Flash)
- **USB Controller**: Native USB 1.1 Full-Speed (12 Mbps) Device Controller
- **External RYG LED Wiring**:
  - **Pin 16 (`GP12`)**: Red LED (`BUSY`)
  - **Pin 17 (`GP13`)**: Yellow LED (`AWAY`)
  - **Pin 18**: `GND`
  - **Pin 19 (`GP14`)**: Green LED (`AVAILABLE`)
  - **Pin 20 (`GP15`)**: Drive Override (ground on boot to mount `CIRCUITPY`)

---

## 2. Deep-Dive: USB Protocol Architecture

```mermaid
graph TD
    subgraph Host_Computer
        HostApp[Browser or Desktop App]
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

### 2.1 Physical & Data Link Layers
- **Differential Signaling**: USB 2.0 Full-Speed uses `D+` and `D-` differentially.
- **NRZI Encoding & Bit Stuffing**: Data is NRZI-encoded with automatic bit stuffing after six consecutive `1` bits to keep receiver clocks synchronized.

### 2.2 USB Enumeration Sequence
```mermaid
sequenceDiagram
    autonumber
    participant Host as Host USB Controller
    participant Pico as RP2040 (Pico H)

    Pico->>Host: Pull D+ high (1.5kΩ) to signal Full-Speed attachment
    Host->>Pico: Reset Signal (SE0 > 10ms)
    Host->>Pico: GET_DESCRIPTOR (Device Descriptor) on EP0
    Pico-->>Host: 18-byte Device Descriptor (VID=0x27BB, PID=0x3BCD)
    Host->>Pico: SET_ADDRESS
    Host->>Pico: GET_DESCRIPTOR (Configuration & HID Report Descriptors)
    Pico-->>Host: Config, Interface, HID & Endpoint Descriptors
    Host->>Pico: SET_CONFIGURATION (Config 1)
    Note over Host,Pico: Device is CONFIGURED and ready for HID transfers
```

### 2.3 USB Descriptor Structure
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

USB HID devices use built-in OS class drivers—no custom kernel driver is needed. Everything about packet format and payload size is defined by the binary **HID Report Descriptor**.

### 3.1 Pure Busylight 64-Byte Report Descriptor (Report ID 0)

```text
Item Byte Sequence                     HID Item Function                        Description
-----------------------------------------------------------------------------------------------------------------------
0x06, 0x00, 0xFF                       Usage Page (Vendor Defined 0xFF00)       Vendor-specific usage page
0x09, 0x01                             Usage (Vendor Usage 1)                   Vendor Usage 0x01
0xA1, 0x01                             Collection (Application)                 Main application collection
0x09, 0x02                             Usage (Vendor Usage 2)                   Input usage
0x15, 0x00, 0x26, 0xFF, 0x00           Logical Min (0), Max (255)               Byte range 0..255
0x75, 0x08, 0x95, 0x40                 Report Size (8), Count (64)              64-byte Input Report
0x81, 0x02                             Input (Data, Var, Abs)
0x09, 0x03                             Usage (Vendor Usage 3)                   Output usage
0x15, 0x00, 0x26, 0xFF, 0x00           Logical Min (0), Max (255)
0x75, 0x08, 0x95, 0x40                 Report Size (8), Count (64)              64-byte Output Report
0x91, 0x02                             Output (Data, Var, Abs)
0x09, 0x04                             Usage (Vendor Usage 4)                   Feature usage
0x15, 0x00, 0x26, 0xFF, 0x00           Logical Min (0), Max (255)
0x75, 0x08, 0x95, 0x40                 Report Size (8), Count (64)              64-byte Feature Report
0xB1, 0x02                             Feature (Data, Var, Abs)
0xC0                                   End Collection
```

> [!NOTE]
> **Why `Report Count: 64` (`0x95, 0x40`) and Report ID 0 matter**:
> WebHID clients call `device.sendReport(0, Uint8Array(64))`. If `Report Count` is `8` (`0x95, 0x08`), Chromium rejects the write with `Output report buffer too long (65 > 9)`. If an explicit `0x85, 0x01` Report ID tag is added, Chromium rejects Report ID `0` with `Invalid output report ID`.

---

## 4. Deep-Dive: WebHID API & Linux Kernel OS Layer

### 4.1 WebHID Architecture in Chromium
```mermaid
graph LR
    WebApp[WebHID Client App] --> WebHID[Blink WebHID Module]
    WebHID --> BrowserProc[Chromium Browser Process]
    BrowserProc --> Hidraw[Linux Kernel /dev/hidrawX]
    Hidraw --> Hardware[RP2040 Pico H]
```

### 4.2 Linux `/dev/hidraw` Permissions (`udev`)
By default `/dev/hidraw*` nodes are owned by `root:root` (`0600`). To allow unprivileged browser access for `0x27BB:0x3BCD`, create `/etc/udev/rules.d/99-busylight.rules`:

```udev
SUBSYSTEM=="hidraw", ATTRS{idVendor}=="27bb", ATTRS{idProduct}=="3bcd", MODE="0666", TAG+="uaccess"
```

---

## 5. Pure Busylight System Architecture

```mermaid
graph LR
    subgraph Host_App
        Client[WebHID or Desktop Client]
    end

    subgraph Kernel_Space
        Hidraw[/dev/hidrawX Node]
    end

    subgraph RP2040_Firmware
        Config[config.py - IDs, Packets, Pins]
        CPBoot[boot.py - USB & HID Setup]
        CPCode[code.py - Packet Matcher]
        RYG[RYG LEDs on Pins 16, 17, 19]
    end

    Client --> Hidraw
    Hidraw --> CPBoot
    Config --> CPBoot
    Config --> CPCode
    CPBoot --> CPCode
    CPCode --> RYG
```

---

## 6. Firmware & Simulator Walkthrough

### 6.1 [`pico-firmware/config.py`](../pico-firmware/config.py)
Central configuration imported by both `boot.py` and `code.py`:
- `VENDOR_ID`, `PRODUCT_ID`, `MANUFACTURER`, `PRODUCT_NAME`
- `DRIVE_OVERRIDE_PIN` (header Pin `20` / `GP15`)
- `BUSY`, `AWAY`, `AVAILABLE` byte-prefix tuples
- `HEARTBEAT_TIMEOUT` (`0` = disabled by default)
- `RED_LED = 16` (`GP12`), `YELLOW_LED = 17` (`GP13`), `GREEN_LED = 19` (`GP14`)

### 6.2 [`pico-firmware/boot.py`](../pico-firmware/boot.py)
1. Applies USB `vid`, `pid`, `manufacturer`, and `product` from `config.py` via `supervisor.set_usb_identification(...)`.
2. Checks `DRIVE_OVERRIDE_PIN` (with internal pull-up): if not grounded, calls `storage.disable_usb_drive()` so `CIRCUITPY` stays hidden during normal use (and mounts read-write internally for REPL flashing over `/dev/ttyACM0`).
3. Registers the 64-byte Report ID `0` HID device via `usb_hid.enable(...)`.

### 6.3 [`pico-firmware/code.py`](../pico-firmware/code.py)
1. Maps physical header pin numbers (`RED_LED`, `YELLOW_LED`, `GREEN_LED`) to CircuitPython GPIO objects via `HEADER_PIN_MAP`.
2. Runs a startup `R → Y → G` self-test (`0.2s` each) to confirm wiring.
3. Polls `busylight_dev.get_last_received_report(0)` and matches leading bytes against `AWAY`, `BUSY`, and `AVAILABLE` from `config.py` (falling back to `OFF` if unmatched or if USB disconnects, and optionally to `AWAY` if `HEARTBEAT_TIMEOUT > 0` expires).

### 6.4 [`simulate.py`](../simulate.py)
USB/IP + `vhci_hcd` virtual device simulator for Linux:
- Mirrors `config.py`'s top-level variables (`VENDOR_ID`, `PRODUCT_ID`, `MANUFACTURER`, `PRODUCT_NAME`, `BUSY`, `AWAY`, `AVAILABLE`, `HEARTBEAT_TIMEOUT`) with CLI flag overrides.
- Uses the exact same 64-byte Report ID `0` HID descriptor and `wMaxPacketSize = 64`.
- Logs decoded status transitions for both control `SET_REPORT` and interrupt `OUT` transfers.

---

## 7. Payload Protocol & Hex Byte Mapping

From live USB packet captures (Kuando 64-byte HID output reports):

| Status | Leading Bytes (Hex) | `config.py` Prefix | RYG LED Output |
| --- | --- | --- | --- |
| **Available** | `10 00 00 0f 00 01 00 80 00 00 00 00` | `(0x10, 0x00, 0x00, 0x0F)` | **Green** ON (Pin 19 / `GP14`) |
| **Busy / Engaged** | `10 00 0f 00 00 01 00 80 00 00 00 00` | `(0x10, 0x00, 0x0F, 0x00)` | **Red** ON (Pin 16 / `GP12`) |
| **Away** | `10 00 0f 0f 00 01 00 80 00 00 00 00` | `(0x10, 0x00, 0x0F, 0x0F)` | **Yellow** ON (Pin 17 / `GP13`) |
| **Offline / Unmatched** | `00 00 00 00 00 00 00 00 00 00 00 00` | *(no match)* | **All OFF** |

---

## 8. Chronological Post-Mortem: Hurdles & Fixes

```mermaid
graph TD
    subgraph Phase_1_Hardware_Identity
        H1[Hurdle 1: Adafruit VID/PID 239a:80f4 to Kuando 27bb:3bcd]
    end

    subgraph Phase_2_Code_and_Protocol
        H2[Hurdle 2: NoneType get_last_received_report Crash]
        H3[Hurdle 3: Kuando 0x10 Heartbeat False Trigger]
    end

    subgraph Phase_3_OS_and_Permissions
        H4[Hurdle 4: FAT Read-Only Filesystem Recovery]
        H5[Hurdle 5: WebHID /dev/hidraw Permissions 0666 uaccess]
    end

    subgraph Phase_4_Descriptor_and_WebHID
        H6[Hurdle 6: 64-byte Buffer Overflow 65 > 9]
        H7[Hurdle 7: Invalid Report ID 0 vs ID 1]
        H8[Hurdle 8: WebHID Unopened State opened false]
        H9[Hurdle 9: USB Drive Auto-Mount Disable GP15 Jumper]
    end

    subgraph Phase_5_RYG_and_Config
        H10[Hurdle 10: Heartbeat Timeout Alternating Yellow and Green]
        H11[Hurdle 11: Migration to RYG Pins and config.py]
    end

    H1 --> H2
    H2 --> H3
    H3 --> H4
    H4 --> H5
    H5 --> H6
    H6 --> H7
    H7 --> H8
    H8 --> H9
    H9 --> H10
    H10 --> H11
```

1. **VID/PID Mismatch**: CircuitPython defaulted to `239a:80f4` (Adafruit Pico). Fixed via `supervisor.set_usb_identification(vid=0x27BB, pid=0x3BCD, ...)` in `boot.py`.
2. **`NoneType` Crash on Idle Reads**: `get_last_received_report()` returns `None` when no packet is queued; added `if report is not None:`.
3. **Heartbeat `0x10` False Trigger**: Byte index `1` carries keepalive header `0x10`, not color data; color intensities are at indices `2` (Red) and `3` (Green).
4. **Read-Only `CIRCUITPY` Filesystem**: Dirty FAT bit from mid-write unplug fixed via `storage.erase_filesystem()` in REPL.
5. **WebHID `NotAllowedError`**: `/dev/hidraw*` lacked user write permissions; fixed with `/etc/udev/rules.d/99-busylight.rules`.
6. **Buffer Overflow (`65 > 9`)**: Descriptor had `Report Count = 8` (`0x95, 0x08`); fixed by setting `0x95, 0x40` (64 bytes).
7. **Invalid Report ID**: Adding `0x85, 0x01` broke `sendReport(0, ...)`; fixed by using Report ID `0` (no `0x85` tag).
8. **WebHID `opened: false`**: Browser app called `sendReport()` before `device.open()` completed; resolved by toggling the device connection in settings.
9. **USB Drive Auto-Mount Clutter**: Disabled mass-storage auto-mount via `storage.disable_usb_drive()` with Pin 20 (`GP15`) grounded as a hardware override.
10. **Heartbeat Timeout Alternating LEDs**: A `15s` packet timeout alternated Yellow and Green because the client's keepalive interval exceeded `15s`. Fixed by setting `HEARTBEAT_TIMEOUT = 0` by default (configurable in `config.py`).
11. **Onboard LED to RYG + `config.py`**: Dropped `board.LED` and centralized USB IDs, packet prefixes, timeout, and physical header pins (`16`, `17`, `19`, with `18` GND) in `config.py` and `simulate.py`.

---

## 9. Hardware Expansion Guide (RGB & NeoPixel)

If you later swap the discrete RYG module for a 4-pin common-cathode RGB LED or WS2812B NeoPixel strip:
- **PWM RGB**: Replace `digitalio.DigitalInOut` in `code.py` with `pwmio.PWMOut` and scale `0..255` byte values to `0..65535` duty cycles.
- **WS2812B / NeoPixel**: Use `neopixel.NeoPixel` on a single GPIO data pin (powered from `VBUS` Pin 40 and `GND` Pin 38) and write `(r, g, b)` tuples directly.
