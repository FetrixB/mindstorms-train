"""Upload and run programs using the Robot Inventor serial JSON protocol."""

from __future__ import annotations

import argparse
import base64
from collections import deque
import json
import os
import re
import select
import subprocess
import tempfile
import secrets
import sys
import time
from pathlib import Path

import serial


class HubError(Exception):
    """The hub could not complete a request."""


class BluetoothConnection:
    """Use macOS Bluetooth Classic directly, without the LEGO app."""

    def __init__(self, address: str, timeout: float):
        self.directory = tempfile.TemporaryDirectory(prefix="train-hub-")
        binary = Path(self.directory.name) / "bluetooth"
        source = Path(__file__).with_name("bluetooth.m")
        try:
            subprocess.run(["clang", "-fobjc-arc", "-framework", "Foundation", "-framework",
                            "IOBluetooth", str(source), "-o", str(binary)],
                           check=True, capture_output=True, text=True, timeout=60)
            self.process = subprocess.Popen([str(binary), address.replace(":", "-")], stdin=subprocess.PIPE,
                                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
            ready = bytearray()
            deadline = time.monotonic() + timeout
            while b"\r" not in ready:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([self.process.stdout], [], [], remaining)[0]:
                    raise HubError("Bluetooth discovery timed out. Check that the hub is awake and paired, and close other hub apps.")
                chunk = os.read(self.process.stdout.fileno(), 1)
                if not chunk:
                    detail = self.process.stderr.read().decode(errors="replace").strip()
                    raise HubError(detail or "Bluetooth connection closed.")
                ready.extend(chunk)
            if ready != b"TRAIN_HUB_READY\r":
                raise HubError("Unexpected Bluetooth connection response.")
        except subprocess.CalledProcessError as exc:
            self.directory.cleanup()
            raise HubError(f"Could not compile macOS Bluetooth helper: {exc.stderr.strip()}") from exc
        except Exception:
            if hasattr(self, "process"):
                self.process.kill()
                self.process.wait()
            self.directory.cleanup()
            raise

    def write(self, data: bytes) -> int:
        self.process.stdin.write(data)
        return len(data)

    @property
    def in_waiting(self) -> int:
        return 0

    def read(self, size: int) -> bytes:
        if not select.select([self.process.stdout], [], [], 0.2)[0]:
            return b""
        data = os.read(self.process.stdout.fileno(), max(1024, size))
        if not data:
            detail = self.process.stderr.read().decode(errors="replace").strip()
            raise HubError(detail or "Hub Bluetooth connection closed.")
        return data

    def close(self) -> None:
        self.process.stdin.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait()
        self.process.stdout.close()
        self.process.stderr.close()
        self.directory.cleanup()


def find_address() -> str:
    names = list(Path("/dev").glob("cu.LEGOHub*"))
    addresses = [m.group(1) for name in names if (m := re.fullmatch(r"cu\.LEGOHub([0-9A-Fa-f]{12})", name.name))]
    if len(addresses) != 1:
        raise HubError(f"Expected one paired LEGO hub, found {len(addresses)}. Specify --address explicitly.")
    address = addresses[0]
    return "-".join(address[i:i+2] for i in range(0, 12, 2))


def format_telemetry(payload: list) -> str:
    def motor(port_index: int, label: str) -> str:
        try:
            values = payload[port_index][1]
            speed, relative_degrees, pwm = values[0], values[1], values[3]
            return f"{label} speed={speed}% angle={relative_degrees}deg pwm={pwm}%"
        except (IndexError, TypeError):
            return f"{label}=unavailable"

    try:
        reflected = payload[2][1][0]
        sensor = f"C reflected={reflected}"
    except (IndexError, TypeError):
        sensor = "C=unavailable"
    return f"{motor(0, 'A')}; {motor(1, 'B')}; {sensor}"


def monitor(hub: "Hub", duration: float, interval: float) -> bool:
    """Log runtime errors and port telemetry after a program starts."""
    duration_text = "until Ctrl-C" if duration == 0 else f"for {duration:g}s"
    print(f"Monitoring hub telemetry {duration_text} (Ctrl-C stops monitoring; program keeps running).")
    deadline = None if duration == 0 else time.monotonic() + duration
    last_sample = float("-inf")
    sample_count = 0
    state_seen = False
    try:
        while deadline is None or time.monotonic() < deadline:
            now = time.monotonic()
            wait = 0.25 if deadline is None else min(0.25, max(0, deadline - now))
            event = hub.next_event(wait)
            if event is None:
                continue
            method = event.get("m")
            payload = event.get("p", [])
            if method == "user_program_error":
                print("Hub reported a program error:", file=sys.stderr)
                if len(payload) > 3:
                    try:
                        print(base64.b64decode(payload[3]).decode(errors="replace"), file=sys.stderr)
                    except (ValueError, TypeError):
                        print(payload[3], file=sys.stderr)
                else:
                    print(json.dumps(event), file=sys.stderr)
                if len(payload) > 4:
                    try:
                        print("Program source context:", file=sys.stderr)
                        print(base64.b64decode(payload[4]).decode(errors="replace"), file=sys.stderr)
                    except (ValueError, TypeError):
                        pass
                return False
            if method == 12:
                print(f"Hub program state: {json.dumps(payload)}")
                state_seen = True
                continue
            if method != 0 or not isinstance(payload, list):
                continue
            if now - last_sample >= interval:
                sample_count += 1
                print(f"Telemetry {sample_count}: {format_telemetry(payload)}")
                last_sample = now
    except KeyboardInterrupt:
        print("Monitoring stopped; hub program keeps running.")
    if sample_count == 0:
        print("No port telemetry received during the monitor window.")
    elif not state_seen:
        print("No explicit program state event received; port telemetry was still observed.")
    return True


class Hub:
    def __init__(self, port: str | None, timeout: float = 10, address: str | None = None):
        self.connection = (serial.Serial(port, baudrate=115200, timeout=0.2, write_timeout=timeout)
                           if port else BluetoothConnection(address or find_address(), timeout))
        self.timeout = timeout
        self._buffer = bytearray()
        self._events: deque[dict] = deque(maxlen=256)

    def close(self) -> None:
        self.connection.close()

    def request(self, method: str, params: dict | None = None):
        message_id = secrets.token_hex(4)
        message = {"m": method, "p": params or {}, "i": message_id}
        self.connection.write((json.dumps(message) + "\r").encode())
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            line = self._read_line(deadline)
            start = line.find(b"{")
            if start < 0:
                continue
            try:
                response = json.loads(line[start:])
            except (ValueError, UnicodeDecodeError):
                continue
            if not isinstance(response, dict) or response.get("i") != message_id:
                if isinstance(response, dict):
                    self._events.append(response)
                continue
            if "e" in response:
                try:
                    detail = base64.b64decode(response["e"]).decode()
                except (ValueError, TypeError, UnicodeDecodeError):
                    detail = str(response["e"])
                raise HubError(f"{method}: {detail}")
            if "r" in response:
                return response["r"]
            raise HubError(f"Unexpected response to {method}: {response}")
        raise HubError(f"Timed out waiting for {method}. Check that the hub is on, uses LEGO firmware, and is not connected to another app.")

    def next_event(self, timeout: float) -> dict | None:
        """Return the next unsolicited hub event, or None when the wait expires."""
        if self._events:
            return self._events.popleft()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            line = self._read_line(deadline)
            start = line.find(b"{")
            if start < 0:
                continue
            try:
                event = json.loads(line[start:])
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(event, dict):
                return event
        return None

    def _read_line(self, deadline: float) -> bytes:
        while time.monotonic() < deadline:
            end = self._buffer.find(b"\r")
            if end >= 0:
                line = bytes(self._buffer[:end])
                del self._buffer[:end + 1]
                return line
            self._buffer.extend(self.connection.read(max(1, self.connection.in_waiting)))
        return b""

    def upload(self, path: Path, slot: int, force: bool) -> None:
        data = path.read_bytes()
        if not data:
            raise HubError("Program is empty.")
        status = self.request("get_storage_status")
        if str(slot) in status["slots"] and not force:
            raise HubError(f"Slot {slot} is occupied. Choose another slot or pass --force to replace it.")
        now = int(time.time() * 1000)
        meta = {"created": now, "modified": now,
                "name": base64.b64encode(path.stem.encode()).decode(),
                "type": "python", "project_id": secrets.token_hex(6)}
        transfer = self.request("start_write_program", {"slotid": slot, "size": len(data), "meta": meta, "filename": "__init__.py"})
        blocksize = transfer["blocksize"]
        if not isinstance(blocksize, int) or blocksize <= 0:
            raise HubError("Hub returned an invalid upload block size.")
        for offset in range(0, len(data), blocksize):
            chunk = base64.b64encode(data[offset:offset + blocksize]).decode()
            self.request("write_package", {"data": chunk, "transferid": transfer["transferid"]})


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="Use a serial port instead of macOS Bluetooth")
    parser.add_argument("--address", help="Paired hub Bluetooth address (default: auto-detect)")
    parser.add_argument("--timeout", type=float, default=10, help="Seconds to wait for each response")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("info", help="Show hub firmware information")
    commands.add_parser("list", help="Show stored program slots")
    run = commands.add_parser("run", help="Upload a Python file and start it")
    run.add_argument("file", type=Path, nargs="?", default=Path("programs/main.py"), help="Hub program (default: programs/main.py)")
    run.add_argument("--slot", type=int, required=True, choices=range(20))
    run.add_argument("--force", action="store_true", help="Replace an occupied slot")
    run.add_argument("--monitor-seconds", type=float, default=10,
                     help="Seconds to log hub telemetry after starting (0 means until Ctrl-C; default: 10)")
    run.add_argument("--monitor-interval", type=float, default=1,
                     help="Seconds between telemetry log lines (default: 1)")
    commands.add_parser("stop", help="Stop the running hub program")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.command == "run" and args.monitor_seconds < 0:
        parser.error("--monitor-seconds cannot be negative")
    if args.command == "run" and args.monitor_interval <= 0:
        parser.error("--monitor-interval must be positive")
    try:
        if args.command == "run" and args.file.suffix.lower() != ".py":
            raise HubError("The program must be a .py file.")
        hub = Hub(args.port, args.timeout, args.address)
        try:
            if args.command == "info":
                print(json.dumps(hub.request("get_hub_info"), indent=2))
            elif args.command == "list":
                print(json.dumps(hub.request("get_storage_status"), indent=2))
            elif args.command == "stop":
                hub.request("program_terminate")
                print("Stop requested.")
            else:
                hub.upload(args.file, args.slot, args.force)
                hub.request("program_execute", {"slotid": args.slot})
                print(f"Uploaded {args.file} and started slot {args.slot}.")
                if not monitor(hub, args.monitor_seconds, args.monitor_interval):
                    return 1
        finally:
            hub.close()
    except (HubError, OSError, serial.SerialException, KeyError, TimeoutError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
