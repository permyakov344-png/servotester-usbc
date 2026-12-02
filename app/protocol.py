"""Протокол обмена с прошивкой сервотестера.

Формат: строки ASCII, разделитель — перевод строки.
Команды и ответы описаны в docs/PROTOCOL.md.

Модуль намеренно не зависит от GUI, чтобы его можно было тестировать
и использовать из скриптов.
"""

from __future__ import annotations

import re
import time

BAUD = 115200
CENTER_DEFAULT = (1000, 1500, 2000)


class ProtocolError(Exception):
    """Ответ устройства не соответствует протоколу."""


def parse_status(line: str) -> dict:
    """Разбирает строку STATUS в словарь с числами.

    >>> parse_status("STATUS us=1500 target=1500 min=1000 ctr=1500 max=2000 sweep=0 fs=0")
    {'us': 1500, 'target': 1500, 'min': 1000, 'ctr': 1500, 'max': 2000, 'sweep': 0, 'fs': 0}
    """
    if not line.startswith("STATUS"):
        raise ProtocolError(f"ожидалась строка STATUS, пришло: {line!r}")
    out = {}
    for key, value in re.findall(r"(\w+)=(-?\d+)", line):
        out[key] = int(value)
    for required in ("us", "target", "min", "ctr", "max"):
        if required not in out:
            raise ProtocolError(f"в STATUS нет поля {required}: {line!r}")
    if not (out["min"] < out["ctr"] < out["max"]):
        raise ProtocolError(f"нарушен порядок калибровки: {line!r}")
    return out


def validate_calibration(min_us: int, center_us: int, max_us: int) -> tuple:
    """Проверяет калибровку до отправки на устройство."""
    min_us, center_us, max_us = int(min_us), int(center_us), int(max_us)
    if not (400 <= min_us < center_us < max_us <= 2600):
        raise ValueError(
            "нужно 400 <= MIN < CENTR < MAX <= 2600, получено "
            f"{min_us} / {center_us} / {max_us}"
        )
    return min_us, center_us, max_us


class ServoTester:
    """Клиент протокола поверх последовательного порта.

    Любой объект с методами write(bytes), readline() и свойством
    in_waiting подойдёт вместо pyserial — это упрощает тесты.
    """

    def __init__(self, port, timeout: float = 1.0):
        self.port = port
        self._buf = b""
        self._prev_timeout = getattr(port, "timeout", None)
        try:
            port.timeout = timeout
        except Exception:
            pass
        # сбрасываем возможный мусор в буфере
        try:
            port.reset_input_buffer()
        except Exception:
            pass

    # ---------- низкий уровень ----------
    def send(self, cmd: str) -> None:
        self.port.write((cmd.strip() + "\n").encode("ascii"))

    def read_line(self, timeout: float | None = None) -> str:
        deadline = None if timeout is None else time.monotonic() + timeout
        while b"\n" not in self._buf:
            chunk = self.port.readline()
            if not chunk:
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("устройство не ответило")
                if deadline is None:
                    raise TimeoutError("устройство закрыло порт")
                continue
            self._buf += chunk
        line, _, rest = self._buf.partition(b"\n")
        self._buf = rest
        return line.decode("ascii", "replace").strip()

    def command(self, cmd: str, timeout: float = 1.0) -> str:
        self.send(cmd)
        line = self.read_line(timeout)
        if line.startswith("ERR"):
            raise ProtocolError(line)
        return line

    # ---------- высокий уровень ----------
    def ping(self) -> bool:
        return self.command("PING").startswith("PONG")

    def identify(self) -> str:
        return self.command("ID")

    def status(self) -> dict:
        return parse_status(self.command("GET"))

    def set_pulse(self, us: int) -> int:
        line = self.command(f"SET {int(us)}")
        return int(line.split()[1])

    def stop(self) -> None:
        self.command("STOP")

    def set_calibration(self, min_us: int, center_us: int, max_us: int) -> tuple:
        min_us, center_us, max_us = validate_calibration(min_us, center_us, max_us)
        line = self.command(f"CAL {min_us} {center_us} {max_us}")
        parts = line.split()
        if len(parts) != 5:
            raise ProtocolError(f"неожиданный ответ на CAL: {line!r}")
        return int(parts[2]), int(parts[3]), int(parts[4])

    def save(self) -> None:
        self.command("SAVE")

    def reset(self) -> None:
        self.command("RESET")

    def sweep(self, from_us: int, to_us: int, period_ms: int) -> None:
        if period_ms < 200:
            raise ValueError("период свипа не меньше 200 мс")
        self.command(f"SWEEP {int(from_us)} {int(to_us)} {int(period_ms)}")

    def attach(self) -> None:
        self.command("ATTACH")

    def detach(self) -> None:
        self.command("DETACH")


def open_port(port: str, baud: int = BAUD) -> "serial.Serial":
    """Открывает порт; импорт pyserial отложен, чтобы модуль жил без него."""
    import serial

    return serial.Serial(port, baud, timeout=0.2)
