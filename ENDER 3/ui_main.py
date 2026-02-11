from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QTabWidget, QTextEdit, QLineEdit, QFileDialog, QListWidget,
    QMessageBox, QProgressBar, QSpinBox
)
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import QColorDialog
import serial.tools.list_ports
import time
import os
import json
import re


class MainUI(QMainWindow):
    def __init__(self, printer):
        super().__init__()
        self.printer = printer

        self.setWindowTitle("Ender 3 Controller Pro")
        self.resize(1000, 650)

        self.start_time = None
        
        self.current_file = None
        self.printing = False
        self.paused = False
        self._sd_collect_until = 0
        self._sd_collecting = False
        self._sd_buffer = []
        self.sd_total_bytes = 0
        self.sd_sent_bytes = 0
        # console log file (append serial console output here for testing)
        self.log_path = os.path.join(os.path.dirname(__file__), "console.log")
        try:
            open(self.log_path, "a", encoding="utf-8").close()
        except Exception:
            self.log_path = None


        # ================= DARK THEME =================
        # default theme -- may be overridden by user settings
        self.setStyleSheet("""
            QWidget { background-color: #1e1e1e; color: #dddddd; }
            QPushButton {
                background-color: #2d2d2d;
                border: 1px solid #444;
                padding: 6px;
                border-radius: 4px;
            }
            QPushButton:hover { background-color: #3a3a3a; }
            QProgressBar {
                border: 1px solid #444;
                height: 18px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #3daee9;
            }
            QLineEdit, QTextEdit, QSpinBox {
                background-color: #2a2a2a;
                border: 1px solid #444;
            }
        """)

        # settings file and values
        self.settings_path = os.path.join(os.path.dirname(__file__), "settings.json")
        self.settings = {"background": "#1e1e1e", "tabs": "#2d2d2d", "text": "#dddddd"}
        self.load_settings()
        self.apply_theme()

        # ================= TEMPERATURE DISPLAY =================
        self.hotend_label = QLabel("Hotend: 0.0 °C")
        self.bed_label = QLabel("Bed: 0.0 °C")

        for lbl in (self.hotend_label, self.bed_label):
            lbl.setStyleSheet("font-size: 16px; font-weight: bold;")

        temp_display = QHBoxLayout()
        temp_display.addWidget(self.hotend_label)
        temp_display.addStretch()
        temp_display.addWidget(self.bed_label)

        # ================= PROGRESS =================
        self.progress = QProgressBar()
        self.progress.setValue(0)

        self.time_label = QLabel("ETA: --:--")

        # ================= TABS =================
        tabs = QTabWidget()
        tabs.addTab(self.connection_tab(), "Connection")
        tabs.addTab(self.jog_tab(), "Jog")
        tabs.addTab(self.temperature_tab(), "Temperature")
        tabs.addTab(self.print_tab(), "Print")
        tabs.addTab(self.settings_tab(), "Settings")
        tabs.addTab(self.console_tab(), "Console")

        # ================= MAIN =================
        central = QWidget()
        layout = QVBoxLayout()
        layout.addLayout(temp_display)
        layout.addWidget(tabs)
        layout.addWidget(QLabel("Print Progress"))
        layout.addWidget(self.progress)
        layout.addWidget(self.time_label)

        central.setLayout(layout)
        self.setCentralWidget(central)

        # ================= TIMERS =================
        self.temp_timer = QTimer()
        self.temp_timer.timeout.connect(self.update_temperature)
        self.temp_timer.start(1000)

        self.eta_timer = QTimer()
        self.eta_timer.timeout.connect(self.update_eta)
        self.eta_timer.start(1000)

        # Poll printer messages from the printer's out_queue on the GUI thread
        self._serial_poll_timer = QTimer()
        self._serial_poll_timer.timeout.connect(self._poll_printer_messages)
        self._serial_poll_timer.start(100)

    def _poll_printer_messages(self):
        try:
            msgs = self.printer.read_messages()
            for m in msgs:
                try:
                    self.on_serial(m)
                except Exception:
                    pass
        except Exception:
            pass

    # =====================================================
    # CONNECTION
    # =====================================================
    def connection_tab(self):
        w = QWidget()
        l = QVBoxLayout()

        self.status = QLabel("Disconnected")
        self.connect_btn = QPushButton("Connect")
        self.home_btn = QPushButton("Auto Home (G28)")
        self.estop_btn = QPushButton("EMERGENCY STOP")

        self.home_btn.setEnabled(False)
        self.estop_btn.setStyleSheet("background-color:#aa2222;")

        self.connect_btn.clicked.connect(self.connect_printer)
        self.home_btn.clicked.connect(lambda: self.printer.send("G28"))
        self.estop_btn.clicked.connect(self.handle_emergency_stop)

        l.addWidget(self.status)
        l.addWidget(self.connect_btn)
        l.addWidget(self.home_btn)
        l.addWidget(self.estop_btn)
        l.addStretch()
        w.setLayout(l)
        return w

    def find_port(self):
        for p in serial.tools.list_ports.comports():
            desc = (p.description or "")
            if "CH340" in desc or "USB Serial" in desc or "FTDI" in desc or "Arduino" in desc:
                return p
        return None

    def connect_printer(self):
        port_info = self.find_port()
        if not port_info:
            QMessageBox.critical(self, "Error", "Printer not found")
            return
        ok, msg = self.printer.connect(port_info.device)
        if ok:
            desc = port_info.description or port_info.product or port_info.manufacturer or port_info.device
            self.status.setText(f"Connected: {desc} ({port_info.device})")
            self.home_btn.setEnabled(True)
        else:
            QMessageBox.critical(self, "Error", msg)

    def handle_emergency_stop(self):
        try:
            ok, msg = self.printer.emergency_stop()
            if ok:
                try:
                    self.print_status.setText("Status: E-STOP")
                    self.printing = False
                    self.start_btn.setEnabled(True)
                    self.pause_btn.setEnabled(False)
                    self.resume_btn.setEnabled(False)
                    self.stop_btn.setEnabled(False)
                except Exception:
                    pass
                QMessageBox.information(self, "E-Stop", "Emergency stop sent to printer")
            else:
                QMessageBox.warning(self, "E-Stop Failed", f"Failed to send emergency stop: {msg}")
        except Exception as e:
            QMessageBox.warning(self, "E-Stop Error", str(e))

    # =====================================================
    # JOG
    # =====================================================
    def jog_tab(self):
        w = QWidget()
        g = QGridLayout()

        def jog(cmd):
            self.printer.send("G91")
            self.printer.send(cmd)
            self.printer.send("G90")

        buttons = {
            "↑": ("G1 Y10 F3000", 0, 1),
            "↓": ("G1 Y-10 F3000", 2, 1),
            "←": ("G1 X-10 F3000", 1, 0),
            "→": ("G1 X10 F3000", 1, 2),
            "Z+": ("G1 Z5 F600", 0, 3),
            "Z-": ("G1 Z-5 F600", 2, 3),
        }

        for txt, (cmd, r, c) in buttons.items():
            b = QPushButton(txt)
            b.setFixedSize(60, 40)
            b.clicked.connect(lambda _, g=cmd: jog(g))
            g.addWidget(b, r, c)

        w.setLayout(g)
        return w

    # =====================================================
    # TEMPERATURE CONTROL
    # =====================================================
    def temperature_tab(self):
        w = QWidget()
        l = QVBoxLayout()

        self.hotend_set = QSpinBox()
        self.hotend_set.setRange(0, 260)
        self.hotend_set.setSuffix(" °C")

        self.bed_set = QSpinBox()
        self.bed_set.setRange(0, 110)
        self.bed_set.setSuffix(" °C")

        hotend_btn = QPushButton("Set Hotend")
        bed_btn = QPushButton("Set Bed")

        hotend_btn.clicked.connect(
            lambda: self.printer.send(f"M104 S{self.hotend_set.value()}")
        )
        bed_btn.clicked.connect(
            lambda: self.printer.send(f"M140 S{self.bed_set.value()}")
        )

        l.addWidget(QLabel("Hotend Target"))
        l.addWidget(self.hotend_set)
        l.addWidget(hotend_btn)

        l.addSpacing(10)

        l.addWidget(QLabel("Bed Target"))
        l.addWidget(self.bed_set)
        l.addWidget(bed_btn)

        l.addStretch()
        w.setLayout(l)
        return w

    # =====================================================
    # PRINT
    # =====================================================
    def start_print(self):
        if not self.current_file:
            QMessageBox.information(self, "Print", "No file loaded")
            return

        if not getattr(self.printer, "running", False):
            QMessageBox.critical(self, "Printer", "Printer not connected")
            return

        try:
            self.printer.send_file(self.current_file)
        except Exception as e:
            QMessageBox.critical(self, "Print", f"Failed to start print: {e}")
            return

        self.start_time = time.time()
        self.print_status.setText("Status: Printing")
        self.start_btn.setEnabled(False)
        self.pause_btn.setEnabled(True)
        self.stop_btn.setEnabled(True)
        self.printing = True

    def print_tab(self):
        w = QWidget()
        l = QVBoxLayout()

        # ===== INFO =====
        self.print_file = QLabel("File: —")
        self.print_status = QLabel("Status: Idle")
        self.elapsed_label = QLabel("Elapsed: 00:00")

        for lbl in (self.print_file, self.print_status, self.elapsed_label):
            lbl.setStyleSheet("font-size:14px; font-weight:bold;")

        # ===== BUTTONS =====
        btns = QHBoxLayout()

        self.load_btn = QPushButton("Load G-code")
        self.start_btn = QPushButton("Start")
        self.pause_btn = QPushButton("Pause")
        self.resume_btn = QPushButton("Resume")
        self.stop_btn = QPushButton("Stop")

        self.start_btn.setEnabled(False)
        self.pause_btn.setEnabled(False)
        self.resume_btn.setEnabled(False)
        self.stop_btn.setEnabled(False)

        btns.addWidget(self.load_btn)
        btns.addWidget(self.start_btn)
        btns.addWidget(self.pause_btn)
        btns.addWidget(self.resume_btn)
        btns.addWidget(self.stop_btn)

        # ===== SD CARD =====
        sd_label = QLabel("Print from SD Card")

        self.sd_files = QListWidget()
        self.sd_files.setSelectionMode(QListWidget.SelectionMode.SingleSelection)
        self.sd_files.setFixedHeight(130)

        sd_btns = QHBoxLayout()
        self.sd_refresh = QPushButton("Refresh SD")
        self.sd_start = QPushButton("Start Selected")

        sd_btns.addWidget(self.sd_refresh)
        sd_btns.addWidget(self.sd_start)

        # ===== SIGNALS =====
        self.load_btn.clicked.connect(self.load_gcode)
        self.start_btn.clicked.connect(self.start_print)
        self.pause_btn.clicked.connect(self.pause_print)
        self.resume_btn.clicked.connect(self.resume_print)
        self.stop_btn.clicked.connect(self.stop_print)

        self.sd_refresh.clicked.connect(self.refresh_sd)
        self.sd_start.clicked.connect(self.start_sd_print)

        # ===== LAYOUT =====
        l.addWidget(self.print_file)
        l.addWidget(self.print_status)
        l.addWidget(self.elapsed_label)
        l.addLayout(btns)
        l.addSpacing(15)
        l.addWidget(sd_label)
        l.addWidget(self.sd_files)
        l.addLayout(sd_btns)
        l.addStretch()

        w.setLayout(l)
        return w

    def load_gcode(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open G-code", "", "*.gcode")
        if not path:
            return

        self.current_file = path
        name = os.path.basename(path)

        self.print_file.setText(f"File: {name}")
        self.print_status.setText("Status: Ready")

        self.progress.setValue(0)
        self.start_btn.setEnabled(True)


    # =====================================================
    # SETTINGS
    # =====================================================
    def load_settings(self):
        try:
            if os.path.exists(self.settings_path):
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.settings.update(data)
        except Exception:
            pass

    def save_settings(self):
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2)
        except Exception:
            pass

    def apply_theme(self):
        bg = self.settings.get("background", "#1e1e1e")
        tabs = self.settings.get("tabs", "#2d2d2d")
        text = self.settings.get("text", "#dddddd")

        stylesheet = f"""
            QWidget {{ background-color: {bg}; color: {text}; }}
            QPushButton {{
                background-color: {tabs};
                border: 1px solid #444;
                padding: 6px;
                border-radius: 4px;
            }}
            QPushButton:hover {{ background-color: {tabs}; }}
            QProgressBar {{ border: 1px solid #444; height: 18px; text-align: center; }}
            QProgressBar::chunk {{ background-color: #3daee9; }}
            QLineEdit, QTextEdit, QSpinBox {{ background-color: {tabs}; border: 1px solid #444; }}
            QTabBar::tab {{ background: {tabs}; padding: 8px; }}
            QTabBar::tab:selected {{ background: {text}; color: {bg}; }}
        """
        self.setStyleSheet(stylesheet)

    def settings_tab(self):
        w = QWidget()
        l = QVBoxLayout()

        self.bg_label = QLabel(f"Background: {self.settings.get('background')}")
        self.tabs_label = QLabel(f"Tabs: {self.settings.get('tabs')}")

        bg_btn = QPushButton("Choose Background Color")
        tabs_btn = QPushButton("Choose Tabs Color")
        save_btn = QPushButton("Save Settings")
        reset_btn = QPushButton("Reset Defaults")

        def pick_bg():
            c = QColorDialog.getColor(QColor(self.settings.get("background")), self, "Select Background")
            if c.isValid():
                hexc = c.name()
                self.settings["background"] = hexc
                self.bg_label.setText(f"Background: {hexc}")
                self.apply_theme()

        def pick_tabs():
            c = QColorDialog.getColor(QColor(self.settings.get("tabs")), self, "Select Tabs Color")
            if c.isValid():
                hexc = c.name()
                self.settings["tabs"] = hexc
                self.tabs_label.setText(f"Tabs: {hexc}")
                self.apply_theme()

        def do_save():
            self.save_settings()
            QMessageBox.information(self, "Settings", "Settings saved")

        def do_reset():
            self.settings = {"background": "#1e1e1e", "tabs": "#2d2d2d", "text": "#dddddd"}
            self.bg_label.setText(f"Background: {self.settings['background']}")
            self.tabs_label.setText(f"Tabs: {self.settings['tabs']}")
            self.apply_theme()

        bg_btn.clicked.connect(pick_bg)
        tabs_btn.clicked.connect(pick_tabs)
        save_btn.clicked.connect(do_save)
        reset_btn.clicked.connect(do_reset)

        l.addWidget(self.bg_label)
        l.addWidget(bg_btn)
        l.addSpacing(10)
        l.addWidget(self.tabs_label)
        l.addWidget(tabs_btn)
        l.addSpacing(20)
        l.addWidget(save_btn)
        l.addWidget(reset_btn)
        l.addStretch()
        w.setLayout(l)
        return w

    # =====================================================
    # CONSOLE
    # =====================================================
    def console_tab(self):
        w = QWidget()
        l = QVBoxLayout()

        self.console = QTextEdit()
        self.console.setReadOnly(True)

        self.input = QLineEdit()
        self.input.returnPressed.connect(self.send_manual)

        l.addWidget(self.console)
        l.addWidget(self.input)
        w.setLayout(l)
        return w

    def send_manual(self):
        cmd = self.input.text().strip()
        if cmd:
            self.printer.send(cmd)
        self.input.clear()

    # =====================================================
    # SERIAL CALLBACK
    # =====================================================
    def on_serial(self, msg):
        self.console.append(msg)
        # also append to disk log for easier testing
        try:
            if getattr(self, "log_path", None):
                with open(self.log_path, "a", encoding="utf-8") as lf:
                    lf.write(msg.rstrip() + "\n")
        except Exception:
            pass

        if self.printer.total_lines > 0:
            pct = int((self.printer.sent_lines / self.printer.total_lines) * 100)
            self.progress.setValue(min(pct, 100))
        # Display printer-reported progress/messages when available
        try:
            # File opened with size (SD): capture total bytes
            m_open = re.search(r'File opened:\s*(\S+)\s+Size:\s*(\d+)', msg, re.IGNORECASE)
            if m_open:
                fname = m_open.group(1)
                size = int(m_open.group(2))
                self.sd_total_bytes = size
                self.sd_sent_bytes = 0
                self.print_file.setText(f"File: {fname}")
                self.print_status.setText(f"Status: SD Ready ({size} bytes)")

            # SD printing progress reported as bytes
            m_sd = re.search(r'SD printing byte\s*(\d+)\s*/\s*(\d+)', msg, re.IGNORECASE)
            if m_sd:
                sent = int(m_sd.group(1))
                total = int(m_sd.group(2))
                self.sd_sent_bytes = sent
                self.sd_total_bytes = total
                pct = int((sent / total) * 100) if total else 0
                self.progress.setValue(min(pct, 100))
                self.print_status.setText(f"Status: SD Printing {pct}% ({sent}/{total} bytes)")

            # Generic firmware messages prefixed with 'echo:' - show in status
            if msg.lower().startswith('echo:'):
                txt = msg.split(':', 1)[1].strip()
                # don't overwrite a more specific printing status
                if 'printing' not in txt.lower():
                    self.print_status.setText(f"Status: {txt}")
        except Exception:
            pass
        # SD file list parsing: look for Begin/End markers and collect between them
        try:
            low = msg.lower()
            if "begin file list" in low or "begin file list" in msg:
                self._sd_collecting = True
                self._sd_buffer = []
            elif "end file list" in low or "end file list" in msg:
                # parse buffer into filenames
                files = []
                for line in self._sd_buffer:
                    m = re.search(r"(\S*\.(?:gco|gcode))", line, re.IGNORECASE)
                    if m:
                        files.append(m.group(1))
                # populate list widget
                self.sd_files.clear()
                for fn in files:
                    self.sd_files.addItem(fn)
                self._sd_collecting = False
                self._sd_buffer = []
            elif self._sd_collecting:
                self._sd_buffer.append(msg.strip())
            else:
                # out-of-band .gcode mentions: add single file tokens
                if ".gco" in low or ".gcode" in low:
                    m = re.search(r"(\S*\.(?:gco|gcode))", msg, re.IGNORECASE)
                    if m:
                        fn = m.group(1)
                        # add if not present
                        existing = [self.sd_files.item(i).text() for i in range(self.sd_files.count())]
                        if fn not in existing:
                            self.sd_files.addItem(fn)
        except Exception:
            pass

    # =====================================================
    # TEMPERATURE DISPLAY
    # =====================================================
    def update_temperature(self):
        # Ask the printer for current temperatures, then update display
        try:
            self.printer.request_temperature()
        except Exception:
            pass

        t = self.printer.temperature["T"]
        b = self.printer.temperature["B"]
        self.hotend_label.setText(f"Hotend: {t:.1f} °C")
        self.bed_label.setText(f"Bed: {b:.1f} °C")

    # =====================================================
    # ETA
    # =====================================================
    def update_eta(self):
        if not self.start_time or self.printer.sent_lines == 0:
            return
        elapsed = time.time() - self.start_time
        rate = elapsed / self.printer.sent_lines
        remaining = (self.printer.total_lines - self.printer.sent_lines) * rate
        mins, secs = divmod(int(remaining), 60)
        self.time_label.setText(f"ETA: {mins:02d}:{secs:02d}")

    # =====================================================
    # SD / Print Controls
    # =====================================================
    def refresh_sd(self):
        """Request SD file list from printer and clear previous list."""
        try:
            self.sd_files.clear()
            # start collecting until End file list arrives
            self._sd_collecting = True
            self._sd_buffer = []
            self.printer.send("M20")
        except Exception:
            QMessageBox.warning(self, "SD", "Failed to request SD list")

    def start_sd_print(self):
        """Start a print from the SD card. Uses selected text or first filename."""
        try:
            items = self.sd_files.selectedItems()
            if items:
                selected = items[0].text()
            else:
                if self.sd_files.count() == 0:
                    QMessageBox.information(self, "SD", "No file selected or available on SD")
                    return
                selected = self.sd_files.item(0).text()

            # some firmwares include size or indices; attempt to extract filename
            filename = selected.split()[-1]
            # send select and start commands
            self.printer.send(f"M23 {filename}")
            # small delay to let printer acknowledge M23
            time.sleep(0.1)
            self.printer.send("M24")
            self.print_status.setText(f"Status: SD Print: {filename}")
            # update UI state similar to PC print
            self.start_btn.setEnabled(False)
            self.pause_btn.setEnabled(True)
            self.resume_btn.setEnabled(False)
            self.stop_btn.setEnabled(True)
            self.printing = True
        except Exception:
            QMessageBox.warning(self, "SD", "Failed to start SD print")

    def pause_print(self):
        try:
            self.printer.send("M25")
            self.print_status.setText("Status: Paused")
            self.paused = True
            self.resume_btn.setEnabled(True)
            self.pause_btn.setEnabled(False)
        except Exception:
            pass

    def resume_print(self):
        try:
            self.printer.send("M24")
            self.print_status.setText("Status: Printing")
            self.paused = False
            self.resume_btn.setEnabled(False)
            self.pause_btn.setEnabled(True)
        except Exception:
            pass

    def stop_print(self):
        try:
            ok, msg = self.printer.stop_printing()
            if not ok:
                # fallback to emergency if graceful stop fails
                self.printer.emergency_stop()
                QMessageBox.warning(self, "Stop", f"Graceful stop failed ({msg}); emergency stop sent")
            try:
                self.print_status.setText("Status: Stopped")
                self.printing = False
                self.start_btn.setEnabled(True)
                self.pause_btn.setEnabled(False)
                self.resume_btn.setEnabled(False)
                self.stop_btn.setEnabled(False)
            except Exception:
                pass
        except Exception:
            pass
