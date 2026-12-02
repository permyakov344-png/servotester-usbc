"""CLI для сервотестера — удобно скриптовать и проверять без GUI.

Примеры:
    python tools/cli.py --port COM5 ping
    python tools/cli.py --port COM5 status
    python tools/cli.py --port COM5 set 1750
    python tools/cli.py --port COM5 cal 900 1500 2100 --save
    python tools/cli.py --port COM5 sweep 1000 2000 3000
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import protocol  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Управление сервотестером по USB-C")
    ap.add_argument("--port", required=True, help="например COM5 или /dev/ttyACM0")
    ap.add_argument("--baud", type=int, default=protocol.BAUD)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ping", help="проверить связь")
    sub.add_parser("id", help="версия прошивки")
    sub.add_parser("status", help="текущее состояние")
    sub.add_parser("stop", help="остановить свип, вернуть в центр")
    sub.add_parser("save", help="сохранить калибровку в плату")
    sub.add_parser("reset", help="сбросить калибровку")
    sub.add_parser("attach", help="включить ШИМ")
    sub.add_parser("detach", help="снять ШИМ (серва отпущена)")

    p = sub.add_parser("set", help="задать импульс, мкс")
    p.add_argument("us", type=int)

    p = sub.add_parser("cal", help="задать калибровку min ctr max")
    p.add_argument("values", type=int, nargs=3)
    p.add_argument("--save", action="store_true", help="сразу записать в память")

    p = sub.add_parser("sweep", help="качать серву между крайними точками")
    p.add_argument("from_us", type=int)
    p.add_argument("to_us", type=int)
    p.add_argument("period_ms", type=int)
    return ap


def run(args) -> int:
    port = protocol.open_port(args.port, args.baud)
    link = protocol.ServoTester(port)
    try:
        if args.cmd == "ping":
            print("pong" if link.ping() else "нет ответа")
        elif args.cmd == "id":
            print(link.identify())
        elif args.cmd == "status":
            for key, value in link.status().items():
                print(f"{key:>7} = {value}")
        elif args.cmd == "set":
            print("импульс:", link.set_pulse(args.us), "мкс")
        elif args.cmd == "cal":
            lo, mid, hi = link.set_calibration(*args.values)
            print(f"калибровка: {lo} / {mid} / {hi}")
            if args.save:
                link.save()
                print("сохранено")
        elif args.cmd == "sweep":
            link.sweep(args.from_us, args.to_us, args.period_ms)
            print("свип запущен")
        elif args.cmd == "stop":
            link.stop()
            print("остановлено")
        elif args.cmd == "save":
            link.save()
            print("сохранено")
        elif args.cmd == "reset":
            link.reset()
            print("сброшено")
        elif args.cmd == "attach":
            link.attach()
            print("ШИМ включён")
        elif args.cmd == "detach":
            link.detach()
            print("ШИМ снят")
        return 0
    finally:
        port.close()


def main() -> int:
    args = build_parser().parse_args()
    try:
        return run(args)
    except (TimeoutError, protocol.ProtocolError) as exc:
        print(f"ошибка: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
