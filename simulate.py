#!/usr/bin/env python3
"""
Virtual Busylight over USB/IP + vhci_hcd.

Emulates a 64-byte USB HID Busylight so Chromium/WebHID (and any app that uses
it) can see it as a real device. Configurable variables below mirror the Pico
firmware's config.py and can also be overridden via CLI flags.
"""

import argparse
import socket
import struct
import sys

# ==============================================================================
# Configurable Variables (edit directly or override via CLI flags)
# ==============================================================================
VENDOR_ID = 0x27BB
PRODUCT_ID = 0x3BCD
MANUFACTURER = "reharish"
PRODUCT_NAME = "Pure Busylight"

# HID Status Packet Prefixes (leading bytes of the 64-byte HID output report)
BUSY = (0x10, 0x00, 0x0F, 0x00)
AWAY = (0x10, 0x00, 0x0F, 0x0F)
AVAILABLE = (0x10, 0x00, 0x00, 0x0F)

# Seconds without an HID packet before falling back to AWAY (0 or None to disable)
HEARTBEAT_TIMEOUT = 0
# ==============================================================================

USBIP_VERSION = 0x0111
USBIP_CMD_SUBMIT = 0x0001
USBIP_RET_SUBMIT = 0x0003

STATUS_PATTERNS = (
    ("AWAY", bytes(AWAY)),
    ("BUSY", bytes(BUSY)),
    ("AVAILABLE", bytes(AVAILABLE)),
)


def match_status(report):
    """Match an incoming HID report against configured status byte prefixes."""
    for status, pattern in STATUS_PATTERNS:
        if len(report) >= len(pattern) and bytes(report[:len(pattern)]) == pattern:
            return status
    return "OFF"


def make_string_descriptor(s):
    utf16 = s.encode('utf-16-le')
    return struct.pack('<BB', 2 + len(utf16), 3) + utf16


def build_descriptors(vid, pid, manufacturer, product, serial=None):
    """Build all descriptors for a given device identity. USB descriptors are
    little-endian on the wire; every sub-descriptor's declared bLength below
    matches its actual packed size exactly — a mismatch there desyncs the
    kernel's descriptor walker for everything that follows it."""

    has_serial = serial is not None
    dev_desc = struct.pack(
        '<BBHBBBBHHHBBBB',
        18, 1, 0x0200,          # bLength, bDescriptorType, bcdUSB
        0, 0, 0,                 # class/subclass/protocol (defined at interface level)
        64,                      # bMaxPacketSize0
        vid, pid, 0x0100,        # idVendor, idProduct, bcdDevice
        1, 2, 3 if has_serial else 0,  # iManufacturer, iProduct, iSerialNumber
        1                        # bNumConfigurations
    )

    # 64-byte HID Report Descriptor (Report ID 0) matching pico-firmware/boot.py
    hid_report_desc = bytes([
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

    config_desc = struct.pack('<BBHBBBBB', 9, 2, 34, 1, 1, 0, 0x80, 50) + \
                  struct.pack('<BBBBBBBBB', 9, 4, 0, 0, 1, 3, 0, 0, 0) + \
                  struct.pack('<BBHBBBH',   9, 0x21, 0x0111, 0, 1, 0x22, len(hid_report_desc)) + \
                  struct.pack('<BBBBHB',    7, 5, 0x81, 3, 64, 10)

    strings = {
        1: make_string_descriptor(manufacturer),
        2: make_string_descriptor(product),
    }
    if has_serial:
        strings[3] = make_string_descriptor(serial)

    return {
        'device': dev_desc,
        'config': config_desc,
        'hid_report': hid_report_desc,
        'string_langids': struct.pack('<BBH', 4, 3, 0x0409),  # English (US)
        'strings': strings,
    }


def build_usbip_usb_device(vid, pid, bnum_interfaces=1):
    """
    Exact kernel layout of `struct usbip_usb_device` (usbip_common.h), tail only
    (path[256] + busid[32] are prepended by the caller):

        busnum(u32) devnum(u32) speed(u32)                          -> 3 x I = 12 bytes
        idVendor(u16) idProduct(u16) bcdDevice(u16)                 -> 3 x H = 6 bytes
        bDeviceClass bDeviceSubClass bDeviceProtocol
        bConfigurationValue bNumConfigurations bNumInterfaces (u8)  -> 6 x B = 6 bytes

    Total tail = 24 bytes.
    """
    return struct.pack(
        '!IIIHHHBBBBBB',
        3, 2, 3,                # busnum, devnum, speed (high-speed)
        vid, pid, 0x0100,       # idVendor, idProduct, bcdDevice
        0, 0, 0,                # bDeviceClass/SubClass/Protocol
        1, 1, bnum_interfaces   # bConfigurationValue, bNumConfigurations, bNumInterfaces
    )


def build_usbip_usb_interface():
    """struct usbip_usb_interface — 4 bytes, one per interface, DEVLIST only."""
    return struct.pack('!BBBB', 3, 0, 0, 0)  # bInterfaceClass=HID, SubClass, Protocol, padding


def recv_exact(sock, size):
    """TCP does not preserve message boundaries — always read exactly `size` bytes."""
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("USB/IP socket closed")
        data.extend(chunk)
    return bytes(data)


def send_ret_submit(conn, seqnum, devid, direction=0, ep=0,
                    status=0, actual_length=0, data=b""):
    """USBIP_RET_SUBMIT framing."""
    basic = struct.pack('!IIIII', USBIP_RET_SUBMIT, seqnum, devid, direction, ep)
    body = struct.pack('!iiiii', status, actual_length, 0, -1, 0)
    packet = basic + body + b'\x00' * 8
    conn.sendall(packet)
    if data:
        conn.sendall(data)


def log_hid_report(payload, source, log):
    status = match_status(payload)
    preview = payload[:12].hex(' ')
    log(f"[HID PACKET] ({source}, {len(payload)}B) [{preview}] => Status: {status}")


def handle_control_request(conn, seqnum, devid, direction, ep, setup, desc, log, log_verbose):
    bmRequestType, bRequest, wValue, wIndex, wLength = struct.unpack('<BBHHH', setup)

    if bRequest == 0x06:  # GET_DESCRIPTOR
        desc_type = wValue >> 8
        data = b""
        if desc_type == 1:
            data = desc['device'][:wLength]
        elif desc_type == 2:
            data = desc['config'][:wLength]
        elif desc_type == 0x22:
            data = desc['hid_report'][:wLength]
        elif desc_type == 3:
            idx = wValue & 0xFF
            data = (desc['string_langids'] if idx == 0 else desc['strings'].get(idx, b""))[:wLength]
        send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=len(data), data=data)
        return

    if bRequest == 0x09 and bmRequestType == 0x00:  # standard SET_CONFIGURATION
        send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=0)
        return

    if (bmRequestType & 0x60) == 0x20 and bRequest == 0x09:  # HID class SET_REPORT
        payload = recv_exact(conn, wLength) if wLength else b""
        if payload:
            log_hid_report(payload, "control", log)
            log_verbose(f"Full payload: {payload.hex(' ')}")
        send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=wLength)
        return

    if (bmRequestType & 0x60) == 0x20 and bRequest == 0x01:  # HID class GET_REPORT
        send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=0)
        return

    send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=0)


def run_urb_state_machine(conn, desc, log, log_verbose):
    log("Device mounted by kernel — awaiting HID traffic")
    if HEARTBEAT_TIMEOUT:
        conn.settimeout(HEARTBEAT_TIMEOUT)
    last_status = "OFF"

    while True:
        try:
            urb_header = recv_exact(conn, 48)
        except socket.timeout:
            if last_status != "AWAY":
                last_status = "AWAY"
                log("[HID TIMEOUT] No packets received => Status: AWAY")
            continue

        command, seqnum, devid, direction, ep = struct.unpack('!IIIII', urb_header[:20])
        _transfer_flags, transfer_len = struct.unpack('!II', urb_header[20:28])

        if command != USBIP_CMD_SUBMIT:
            continue

        if ep == 0:
            setup_bytes = urb_header[40:48]
            handle_control_request(conn, seqnum, devid, direction, ep, setup_bytes, desc, log, log_verbose)
            continue

        if direction == 0 and transfer_len > 0:
            payload = recv_exact(conn, transfer_len)
            last_status = match_status(payload)
            log_hid_report(payload, f"ep{ep}", log)
            log_verbose(f"Full payload: {payload.hex(' ')}")
            send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=transfer_len)
        else:
            send_ret_submit(conn, seqnum, devid, direction, ep, status=0, actual_length=0)


def start_virtual_busylight(host, port, busid, vid, pid, desc, log, log_verbose):
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    server.bind((host, port))
    server.listen(1)
    log(f"Virtual Busylight online on {host}:{port} — VID=0x{vid:04X} PID=0x{pid:04X} busid={busid}")

    busid_bytes = busid.encode().ljust(32, b'\x00')

    while True:
        conn, _addr = server.accept()
        try:
            while True:
                header = recv_exact(conn, 8)
                _version, code = struct.unpack('!HH', header[:4])

                if code == 0x8005:  # OP_REQ_DEVLIST
                    reply = struct.pack('!HHHI', USBIP_VERSION, 0x0005, 0, 1)
                    reply += b'/sys/devices/virtual/usbip/0'.ljust(256, b'\x00')
                    reply += busid_bytes
                    reply += build_usbip_usb_device(vid, pid, bnum_interfaces=1)
                    reply += build_usbip_usb_interface()
                    conn.sendall(reply)

                elif code == 0x8003:  # OP_REQ_IMPORT
                    _ = recv_exact(conn, 32)
                    reply = struct.pack('!HHI', USBIP_VERSION, 0x0003, 0)
                    reply += b'/sys/devices/virtual/usbip/0'.ljust(256, b'\x00')
                    reply += busid_bytes
                    reply += build_usbip_usb_device(vid, pid, bnum_interfaces=1)
                    conn.sendall(reply)

                    log("usbip attach accepted — starting URB pipeline")
                    run_urb_state_machine(conn, desc, log, log_verbose)
                    break
        except Exception as e:
            log(f"connection closed: {e}")
        finally:
            conn.close()


def parse_hex_or_int(value):
    return int(value, 0)


def main():
    parser = argparse.ArgumentParser(description="Virtual Busylight over USB/IP")
    parser.add_argument('--host', default='127.0.0.1', help='TCP host to bind (default: 127.0.0.1)')
    parser.add_argument('--port', type=int, default=3240, help='TCP port to bind (default: 3240)')
    parser.add_argument('--busid', default='0-0', help='USB/IP busid to expose (default: 0-0)')
    parser.add_argument('--vid', type=parse_hex_or_int, default=VENDOR_ID, help=f'USB vendor ID (default: 0x{VENDOR_ID:04X})')
    parser.add_argument('--pid', type=parse_hex_or_int, default=PRODUCT_ID, help=f'USB product ID (default: 0x{PRODUCT_ID:04X})')
    parser.add_argument('--manufacturer', default=MANUFACTURER, help='iManufacturer string')
    parser.add_argument('--product', default=PRODUCT_NAME, help='iProduct string')
    parser.add_argument('--serial', default=None, help='Optional iSerialNumber string')
    parser.add_argument('-v', '--verbose', action='store_true', help='Log every USB/IP packet (debug)')
    args = parser.parse_args()

    def log(msg):
        print(msg, flush=True)

    def log_verbose(msg):
        if args.verbose:
            print(msg, flush=True)

    desc = build_descriptors(args.vid, args.pid, args.manufacturer, args.product, args.serial)

    try:
        start_virtual_busylight(args.host, args.port, args.busid, args.vid, args.pid, desc, log, log_verbose)
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
