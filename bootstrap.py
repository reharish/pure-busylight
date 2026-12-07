#!/usr/bin/env python3
"""
Flash all Pure Busylight CircuitPython firmware files to a Pico over serial REPL.

Works even when CIRCUITPY USB mass storage is disabled by boot.py.
"""

import argparse
import base64
from pathlib import Path
import sys
import time
import serial

FIRMWARE_DIR = Path(__file__).resolve().parent / "pico-firmware"
FILES = [
    (FIRMWARE_DIR / "config.py", "/config.py"),
    (FIRMWARE_DIR / "boot.py", "/boot.py"),
    (FIRMWARE_DIR / "code.py", "/code.py"),
]


def enter_repl(ser):
    """Interrupt running code.py and wait for the CircuitPython >>> prompt."""
    for _ in range(5):
        ser.write(b"\r\x03\x03\r\n")
        time.sleep(0.3)
        buf = ser.read(ser.in_waiting).decode("utf-8", errors="replace")
        if ">>>" in buf:
            return
    raise RuntimeError("Could not enter CircuitPython REPL (no >>> prompt)")


def send_cmd(ser, cmd, wait=0.08):
    """Send a single line to the REPL and return any output."""
    ser.write((cmd + "\r\n").encode("ascii"))
    time.sleep(wait)
    return ser.read(ser.in_waiting).decode("utf-8", errors="replace")


def flash_file(ser, local_path, remote_path):
    """Write a local file to the Pico filesystem over REPL and verify byte length."""
    data = local_path.read_bytes()
    b64 = base64.b64encode(data).decode("ascii")

    out = send_cmd(ser, f"f = open('{remote_path}', 'wb')", 0.15)
    if "Traceback" in out or "Error" in out:
        raise RuntimeError(f"Failed to open {remote_path}: {out.strip()}")

    chunk_size = 120  # multiple of 4 for valid base64 chunks
    for i in range(0, len(b64), chunk_size):
        chunk = b64[i:i + chunk_size]
        out = send_cmd(ser, f"f.write(binascii.a2b_base64('{chunk}'))", 0.06)
        if "Traceback" in out or "Error" in out:
            send_cmd(ser, "f.close()", 0.1)
            raise RuntimeError(f"Write failed for {remote_path}: {out.strip()}")

    send_cmd(ser, "f.close()", 0.2)

    verify_out = send_cmd(
        ser,
        f"print('LEN:', len(open('{remote_path}', 'rb').read()))",
        0.25,
    )
    expected = f"LEN: {len(data)}"
    if expected not in verify_out:
        raise RuntimeError(
            f"Size mismatch on {remote_path}: expected '{expected}', got: {verify_out.strip()}"
        )
    print(f"[OK] {local_path.name} -> {remote_path} ({len(data)} bytes)")


def main():
    parser = argparse.ArgumentParser(description="Flash Pure Busylight firmware over serial REPL")
    parser.add_argument("--port", default="/dev/ttyACM0", help="Serial port (default: /dev/ttyACM0)")
    parser.add_argument("--baud", type=int, default=115200, help="Baud rate (default: 115200)")
    args = parser.parse_args()

    for local_path, _ in FILES:
        if not local_path.is_file():
            print(f"[ERROR] Missing firmware file: {local_path}", file=sys.stderr)
            return 1

    print(f"Connecting to {args.port} at {args.baud} baud...")
    ser = serial.Serial(args.port, args.baud, timeout=0.5, write_timeout=1)
    ser.dtr = True
    ser.rts = True
    time.sleep(0.3)

    try:
        enter_repl(ser)
        send_cmd(ser, "import binascii", 0.15)

        for local_path, remote_path in FILES:
            flash_file(ser, local_path, remote_path)

        print("Soft-rebooting Pico...")
        ser.write(b"\x04")
        time.sleep(1.5)
        boot_out = ser.read(ser.in_waiting).decode("utf-8", errors="replace").strip()
        if boot_out:
            print("\n--- Boot Output ---")
            print(boot_out)
    finally:
        ser.close()

    print("\nDone. Note: unplug and replug USB if boot.py settings (VID/PID) changed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
