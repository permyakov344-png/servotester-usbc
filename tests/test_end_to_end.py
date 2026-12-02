"""Сквозной тест: настоящий протокол через эмулятор, без железа.

Эмулятор (tools/simulator.py) запускается как процесс, клиент
говорит с ним через stdin/stdout. Так проверяется вся цепочка:
клиент -> строки ASCII -> разбор команд -> ответ -> разбор клиентом.
"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import protocol  # noqa: E402


class PipePort:
    """Порт поверх stdin/stdout процесса-эмулятора."""

    def __init__(self, proc):
        self.proc = proc
        self.timeout = 0.5

    def write(self, data: bytes) -> int:
        self.proc.stdin.write(data)
        self.proc.stdin.flush()
        return len(data)

    def readline(self) -> bytes:
        return self.proc.stdout.readline()

    def reset_input_buffer(self) -> None:
        pass


def start_simulator():
    return subprocess.Popen(
        [sys.executable, str(ROOT / "tools" / "simulator.py"), "--stdio"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(ROOT),
    )


class EndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = start_simulator()
        cls.link = protocol.ServoTester(PipePort(cls.proc))
        cls.banner = cls.link.read_line(timeout=10)   # READY ...
        cls.first_status = cls.link.read_line(timeout=10)

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.stdin.close()
        except Exception:
            pass
        cls.proc.wait(timeout=5)

    def test_banner(self):
        self.assertIn("READY", self.banner)
        self.assertIn("servotester-usbc", self.banner)

    def test_initial_status_is_center(self):
        st = protocol.parse_status(self.first_status)
        self.assertEqual(st["us"], 1500)

    def test_ping_through_pipe(self):
        self.assertTrue(self.link.ping())

    def test_set_then_status(self):
        self.assertEqual(self.link.set_pulse(1750), 1750)
        self.assertEqual(self.link.status()["us"], 1750)

    def test_calibration_persists_in_session(self):
        self.assertEqual(self.link.set_calibration(950, 1500, 2050), (950, 1500, 2050))
        st = self.link.status()
        self.assertEqual((st["min"], st["ctr"], st["max"]), (950, 1500, 2050))

    def test_sweep_marks_status(self):
        self.link.sweep(1000, 2000, 2000)
        self.assertEqual(self.link.status()["sweep"], 1)
        self.link.stop()
        self.assertEqual(self.link.status()["sweep"], 0)

    def test_reset_restores_defaults(self):
        self.link.reset()
        st = self.link.status()
        self.assertEqual((st["min"], st["ctr"], st["max"]), (1000, 1500, 2000))

    def test_unknown_command_reported(self):
        with self.assertRaises(protocol.ProtocolError):
            self.link.command("BOGUS")

    def test_set_is_clamped_in_firmware(self):
        self.assertEqual(self.link.set_pulse(9999), 2600)


if __name__ == "__main__":
    unittest.main(verbosity=2)
