"""Tkinter-приложение для сервотестера по USB-C.

Запуск:
    python app/servotester_app.py

Требуется pyserial:  pip install pyserial
"""

from __future__ import annotations

import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

sys.path.insert(0, str(Path(__file__).resolve().parent))

import protocol  # noqa: E402

CENTER = 1500


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.link: protocol.ServoTester | None = None
        self.port_name: str | None = None
        self._syncing = False

        root.title("Сервотестер USB-C")
        root.geometry("520x600")
        root.minsize(460, 560)

        self._build_ui()
        self.refresh_ports()
        self.root.after(400, self.poll_status)

    # ---------- интерфейс ----------
    def _build_ui(self) -> None:
        pad = {"padx": 12, "pady": 6}

        top = ttk.LabelFrame(self.root, text="Подключение")
        top.pack(fill="x", **pad)

        self.port_var = tk.StringVar()
        self.port_box = ttk.Combobox(top, textvariable=self.port_var, state="readonly", width=24)
        self.port_box.grid(row=0, column=0, padx=8, pady=8, sticky="w")

        ttk.Button(top, text="Обновить", command=self.refresh_ports).grid(row=0, column=1, padx=4)
        self.connect_btn = ttk.Button(top, text="Подключить", command=self.toggle_connect)
        self.connect_btn.grid(row=0, column=2, padx=4)

        self.link_label = ttk.Label(top, text="не подключено", foreground="#b00")
        self.link_label.grid(row=1, column=0, columnspan=3, padx=8, pady=(0, 8), sticky="w")

        pulse = ttk.LabelFrame(self.root, text="Импульс")
        pulse.pack(fill="x", **pad)

        self.pulse_label = tk.Label(pulse, text=f"{CENTER} мкс", font=("Segoe UI", 30, "bold"))
        self.pulse_label.pack(pady=(10, 0))

        self.pulse_scale = ttk.Scale(
            pulse, from_=1000, to=2000, orient="horizontal", command=self.on_scale
        )
        self.pulse_scale.set(CENTER)
        self.pulse_scale.pack(fill="x", padx=12, pady=8)

        btns = ttk.Frame(pulse)
        btns.pack(fill="x", padx=12, pady=(0, 10))
        for text, value in (("MIN", "min"), ("ЦЕНТР", "ctr"), ("MAX", "max")):
            ttk.Button(btns, text=text, command=lambda v=value: self.goto(v)).pack(
                side="left", expand=True, fill="x", padx=2
            )
        step = ttk.Frame(pulse)
        step.pack(fill="x", padx=12, pady=(0, 12))
        ttk.Button(step, text="− 10", command=lambda: self.nudge(-10)).pack(
            side="left", expand=True, fill="x", padx=2
        )
        ttk.Button(step, text="− 1", command=lambda: self.nudge(-1)).pack(
            side="left", expand=True, fill="x", padx=2
        )
        ttk.Button(step, text="+ 1", command=lambda: self.nudge(1)).pack(
            side="left", expand=True, fill="x", padx=2
        )
        ttk.Button(step, text="+ 10", command=lambda: self.nudge(10)).pack(
            side="left", expand=True, fill="x", padx=2
        )

        cal = ttk.LabelFrame(self.root, text="Калибровка (запоминается в плате)")
        cal.pack(fill="x", **pad)
        self.cal_vars = {}
        for row, (key, title) in enumerate((("min", "MIN"), ("ctr", "ЦЕНТР"), ("max", "MAX"))):
            ttk.Label(cal, text=f"{title}, мкс").grid(row=row, column=0, padx=8, pady=4, sticky="w")
            var = tk.IntVar(value={"min": 1000, "ctr": 1500, "max": 2000}[key])
            self.cal_vars[key] = var
            ttk.Entry(cal, textvariable=var, width=10).grid(row=row, column=1, padx=8, pady=4)

        row_btn = ttk.Frame(cal)
        row_btn.grid(row=3, column=0, columnspan=2, padx=8, pady=(4, 10), sticky="ew")
        ttk.Button(row_btn, text="Применить", command=self.apply_cal).pack(
            side="left", expand=True, fill="x", padx=2
        )
        ttk.Button(row_btn, text="Сохранить в плату", command=self.save_cal).pack(
            side="left", expand=True, fill="x", padx=2
        )
        ttk.Button(row_btn, text="Сброс", command=self.reset_cal).pack(
            side="left", expand=True, fill="x", padx=2
        )

        sw = ttk.LabelFrame(self.root, text="Свип (проверка на износ и нагрев)")
        sw.pack(fill="x", **pad)
        self.sweep_period = tk.IntVar(value=2000)
        ttk.Label(sw, text="Период, мс").grid(row=0, column=0, padx=8, pady=6, sticky="w")
        ttk.Entry(sw, textvariable=self.sweep_period, width=8).grid(row=0, column=1, padx=8)
        ttk.Button(sw, text="Старт", command=self.start_sweep).grid(row=0, column=2, padx=4)
        ttk.Button(sw, text="Стоп", command=self.stop_sweep).grid(row=0, column=3, padx=4)

        self.log = tk.Text(self.root, height=5, state="disabled", wrap="none")
        self.log.pack(fill="both", expand=True, padx=12, pady=(0, 12))

    # ---------- порт ----------
    def refresh_ports(self) -> None:
        try:
            from serial.tools import list_ports
        except ImportError:
            self.port_box["values"] = []
            self.write_log("pyserial не установлен: pip install pyserial")
            return
        names = [p.device for p in list_ports.comports()]
        self.port_box["values"] = names
        if names and not self.port_var.get():
            self.port_var.set(names[0])

    def toggle_connect(self) -> None:
        if self.link:
            self.disconnect()
        else:
            self.connect()

    def connect(self) -> None:
        name = self.port_var.get()
        if not name:
            messagebox.showwarning("Порт", "Выберите последовательный порт")
            return
        try:
            port = protocol.open_port(name)
            link = protocol.ServoTester(port)
            ident = link.identify()
        except Exception as exc:
            messagebox.showerror("Подключение", f"Не удалось подключиться:\n{exc}")
            return
        self.link = link
        self.port_name = name
        self.connect_btn.config(text="Отключить")
        self.link_label.config(text=f"подключено: {name}", foreground="#070")
        self.write_log(ident)
        self.pull_status()

    def disconnect(self) -> None:
        if not self.link:
            return
        try:
            self.link.port.close()
        except Exception:
            pass
        self.link = None
        self.connect_btn.config(text="Подключить")
        self.link_label.config(text="не подключено", foreground="#b00")

    # ---------- действия ----------
    def _require_link(self) -> bool:
        if not self.link:
            messagebox.showinfo("Нет связи", "Сначала подключите плату")
            return False
        return True

    def on_scale(self, value) -> None:
        if self._syncing:
            return
        us = int(float(value))
        self.pulse_label.config(text=f"{us} мкс")
        if self.link:
            try:
                self.link.set_pulse(us)
            except Exception as exc:
                self.write_log(f"SET: {exc}")

    def goto(self, which: str) -> None:
        value = {"min": self.cal_vars["min"].get(),
                 "ctr": self.cal_vars["ctr"].get(),
                 "max": self.cal_vars["max"].get()}[which]
        self._move_to(value)

    def nudge(self, delta: int) -> None:
        self._move_to(int(self.pulse_scale.get()) + delta)

    def _move_to(self, us: int) -> None:
        us = max(HARD_MIN, min(HARD_MAX, us))
        self._syncing = True
        self.pulse_scale.set(us)
        self._syncing = False
        self.pulse_label.config(text=f"{us} мкс")
        if self.link:
            try:
                self.link.set_pulse(us)
            except Exception as exc:
                self.write_log(f"SET: {exc}")

    def apply_cal(self) -> None:
        if not self._require_link():
            return
        try:
            lo, mid, hi = protocol.validate_calibration(
                self.cal_vars["min"].get(),
                self.cal_vars["ctr"].get(),
                self.cal_vars["max"].get(),
            )
        except ValueError as exc:
            messagebox.showerror("Калибровка", str(exc))
            return
        try:
            self.link.set_calibration(lo, mid, hi)
            self.pulse_scale.config(from_=lo, to=hi)
            self.write_log(f"калибровка: {lo} / {mid} / {hi}")
        except Exception as exc:
            messagebox.showerror("Калибровка", str(exc))

    def save_cal(self) -> None:
        if not self._require_link():
            return
        try:
            self.link.set_calibration(
                self.cal_vars["min"].get(),
                self.cal_vars["ctr"].get(),
                self.cal_vars["max"].get(),
            )
            self.link.save()
            self.write_log("калибровка сохранена в память платы")
        except Exception as exc:
            messagebox.showerror("Сохранение", str(exc))

    def reset_cal(self) -> None:
        for key, value in (("min", 1000), ("ctr", 1500), ("max", 2000)):
            self.cal_vars[key].set(value)
        if self.link:
            try:
                self.link.reset()
                self.write_log("калибровка сброшена")
            except Exception as exc:
                self.write_log(f"RESET: {exc}")

    def start_sweep(self) -> None:
        if not self._require_link():
            return
        try:
            period = int(self.sweep_period.get())
            self.link.sweep(self.cal_vars["min"].get(), self.cal_vars["max"].get(), period)
            self.write_log(f"свип {period} мс")
        except Exception as exc:
            messagebox.showerror("Свип", str(exc))

    def stop_sweep(self) -> None:
        if self.link:
            try:
                self.link.stop()
                self.write_log("свип остановлен")
            except Exception as exc:
                self.write_log(f"STOP: {exc}")

    # ---------- опрос ----------
    def poll_status(self) -> None:
        if self.link:
            self.pull_status()
        self.root.after(400, self.poll_status)

    def pull_status(self) -> None:
        try:
            st = self.link.status()
        except Exception as exc:
            self.write_log(f"GET: {exc}")
            return
        self._syncing = True
        self.pulse_scale.set(st["us"])
        self._syncing = False
        self.pulse_label.config(text=f"{st['us']} мкс")
        self.cal_vars["min"].set(st["min"])
        self.cal_vars["ctr"].set(st["ctr"])
        self.cal_vars["max"].set(st["max"])
        self.pulse_scale.config(from_=st["min"], to=st["max"])
        if st.get("fs"):
            self.link_label.config(text="потеряна связь — ШИМ снят", foreground="#b00")

    def write_log(self, text: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")


HARD_MIN = 400
HARD_MAX = 2600


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
