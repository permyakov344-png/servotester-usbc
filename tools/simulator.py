"""Эмулятор сервотестера: поднимает виртуальный COM-порт и отвечает
на протокол так же, как прошивка.

Нужен, чтобы проверить приложение и CLI без платы.

    pip install pyserial
    python tools/simulator.py --port COM11

Затем в приложении выберите COM11 (или тот порт, что создала пара).
Если нет пары виртуальных портов (com0com), можно работать напрямую
через stdin/stdout:

    python tools/simulator.py --stdio
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import protocol  # noqa: E402


class DeviceState:
    """Повторяет логику прошивки, но без ШИМ."""

    def __init__(self):
        self.min_us, self.center_us, self.max_us = 1000, 1500, 2000
        self.us = 1500
        self.target = 1500
        self.sweeping = False
        self.failsafe = 0

    def clamp(self, us: int) -> int:
        return max(400, min(2600, int(us)))

    def handle(self, line: str) -> str:
        line = line.strip()
        if not line:
            return ""
        parts = line.split()
        cmd = parts[0].upper()
        args = parts[1:]

        if cmd == "PING":
            return "PONG servotester-usbc 1.0"
        if cmd == "ID":
            return "ID servotester-usbc 1.0 pin=9 freq=50"
        if cmd == "GET":
            return self.status()
        if cmd == "SET" and args:
            self.us = self.target = self.clamp(args[0])
            self.sweeping = False
            return f"OK {self.us}"
        if cmd == "STOP":
            self.sweeping = False
            self.us = self.target = self.center_us
            return "OK STOP"
        if cmd == "CAL" and len(args) == 3:
            a, b, c = (self.clamp(v) for v in args)
            if a < b < c:
                self.min_us, self.center_us, self.max_us = a, b, c
                return f"OK CAL {a} {b} {c}"
            return "ERR CAL_ORDER"
        if cmd == "SAVE":
            return "OK SAVED"
        if cmd == "RESET":
            self.min_us, self.center_us, self.max_us = 1000, 1500, 2000
            self.us = self.target = 1500
            self.sweeping = False
            return "OK RESET"
        if cmd == "SWEEP" and len(args) == 3:
            a, b = self.clamp(args[0]), self.clamp(args[1])
            p = max(200, min(60000, int(args[2])))
            self.sweeping = True
            self.target = a
            return f"OK SWEEP {a} {b} {p}"
        if cmd == "ATTACH":
            return "OK ATTACH"
        if cmd == "DETACH":
            return "OK DETACH"
        return "ERR UNKNOWN_CMD"

    def status(self) -> str:
        return (
            f"STATUS us={self.us} target={self.target} min={self.min_us} "
            f"ctr={self.center_us} max={self.max_us} "
            f"sweep={1 if self.sweeping else 0} fs={self.failsafe}"
        )


def serve_stdio() -> None:
    state = DeviceState()
    print("READY servotester-usbc 1.0 (simulator)", flush=True)
    print(state.status(), flush=True)
    for line in sys.stdin:
        answer = state.handle(line)
        if answer:
            print(answer, flush=True)


def serve_port(port: str, baud: int) -> None:
    import serial

    state = DeviceState()
    with serial.Serial(port, baud, timeout=0.2) as ser:
        print(f"simulator на {port} @ {baud}", flush=True)
        while True:
            raw = ser.readline()
            if not raw:
                continue
            answer = state.handle(raw.decode("ascii", "replace"))
            if answer:
                ser.write((answer + "\n").encode("ascii"))


def main() -> int:
    ap = argparse.ArgumentParser(description="Эмулятор сервотестера")
    ap.add_argument("--port", help="виртуальный COM-порт (нужна пара com0com)")
    ap.add_argument("--baud", type=int, default=protocol.BAUD)
    ap.add_argument("--stdio", action="store_true", help="работать через stdin/stdout")
    args = ap.parse_args()
    if args.stdio or not args.port:
        serve_stdio()
    else:
        serve_port(args.port, args.baud)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
