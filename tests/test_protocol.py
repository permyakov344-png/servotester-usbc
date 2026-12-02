"""Тесты протокола без железа — только стандартная библиотека.

Последовательный порт подменяется заглушкой, поэтому тесты идут
на любом компьютере без платы.

Запуск:
    python -m unittest discover -s tests -v
или
    python tests/test_protocol.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import protocol  # noqa: E402

STATUS = "STATUS us=1500 target=1500 min=1000 ctr=1500 max=2000 sweep=0 fs=0"


class FakePort:
    """Минимальная замена pyserial.Serial.

    Отвечает по сценарию: словарь «команда -> ответ». Команда — первое слово.
    """

    def __init__(self, replies=None, timeout=0.2):
        self.replies = replies or {}
        self.timeout = timeout
        self._out = b""
        self.written = []
        self.closed = False

    def write(self, data: bytes) -> int:
        text = data.decode("ascii").strip()
        self.written.append(text)
        cmd = text.split()[0] if text else ""
        answer = self.replies.get(cmd, "ERR UNKNOWN_CMD")
        self._out += (answer + "\n").encode("ascii")
        return len(data)

    def readline(self) -> bytes:
        if b"\n" not in self._out:
            return b""
        line, _, rest = self._out.partition(b"\n")
        self._out = rest
        return line + b"\n"

    def reset_input_buffer(self) -> None:
        self._out = b""

    def close(self) -> None:
        self.closed = True


class SilentPort(FakePort):
    def readline(self) -> bytes:
        return b""


def make(replies=None):
    port = FakePort(replies)
    return protocol.ServoTester(port), port


class StatusParsing(unittest.TestCase):
    def test_ok(self):
        st = protocol.parse_status(STATUS)
        self.assertEqual(
            st,
            {"us": 1500, "target": 1500, "min": 1000, "ctr": 1500,
             "max": 2000, "sweep": 0, "fs": 0},
        )

    def test_rejects_non_status(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol.parse_status("OK 1500")

    def test_rejects_broken_calibration(self):
        with self.assertRaises(protocol.ProtocolError):
            protocol.parse_status(
                "STATUS us=1500 target=1500 min=2000 ctr=1500 max=1000"
            )


class Commands(unittest.TestCase):
    def test_ping(self):
        link, port = make({"PING": "PONG servotester-usbc 1.0"})
        self.assertTrue(link.ping())
        self.assertEqual(port.written, ["PING"])

    def test_status_roundtrip(self):
        link, _ = make({"GET": STATUS})
        st = link.status()
        self.assertEqual(st["us"], 1500)
        self.assertEqual(st["max"], 2000)

    def test_set_pulse_returns_actual_value(self):
        link, port = make({"SET": "OK 1750"})
        self.assertEqual(link.set_pulse(1750), 1750)
        self.assertEqual(port.written, ["SET 1750"])

    def test_error_reply_raises(self):
        link, _ = make({"SET": "ERR UNKNOWN_CMD"})
        with self.assertRaises(protocol.ProtocolError):
            link.set_pulse(1500)

    def test_calibration_validates_locally(self):
        for bad in ((2000, 1500, 1000), (300, 1500, 2000), (1000, 1500, 3000)):
            with self.assertRaises(ValueError):
                protocol.validate_calibration(*bad)
        self.assertEqual(protocol.validate_calibration(900, 1500, 2100), (900, 1500, 2100))

    def test_calibration_sends_and_parses(self):
        link, port = make({"CAL": "OK CAL 900 1500 2100"})
        self.assertEqual(link.set_calibration(900, 1500, 2100), (900, 1500, 2100))
        self.assertEqual(port.written, ["CAL 900 1500 2100"])

    def test_sweep_rejects_too_fast_period(self):
        link, _ = make({"SWEEP": "OK SWEEP 1000 2000 2000"})
        with self.assertRaises(ValueError):
            link.sweep(1000, 2000, 50)
        link.sweep(1000, 2000, 2000)

    def test_timeout_raises(self):
        link = protocol.ServoTester(SilentPort(), timeout=0.05)
        with self.assertRaises(TimeoutError):
            link.command("PING", timeout=0.05)

    def test_two_lines_not_glued(self):
        port = FakePort({"GET": STATUS, "PING": "PONG x"})
        link = protocol.ServoTester(port)
        port.write(b"PING\n")
        self.assertTrue(link.read_line().startswith("PONG"))
        port.write(b"GET\n")
        self.assertTrue(link.read_line().startswith("STATUS"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
