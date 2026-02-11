import serial
import time
import threading
import queue
import re

class EnderPrinter:
    def __init__(self):
        self.ser = None
        self.cmd_queue = queue.Queue()
        self.running = False
        self.thread = None
        self.callbacks = []
        self.progress = 0
        self.total_lines = 0
        self.sent_lines = 0
        self.temperature = {"T":0, "B":0}
        self.out_queue = queue.Queue()
        self.ser_lock = threading.Lock()

    def connect(self, port, baud=115200):
        try:
            self.ser = serial.Serial(port, baud, timeout=1)
            time.sleep(2)
            self.running = True
            self.thread = threading.Thread(target=self._worker, daemon=True)
            self.thread.start()
            return True, "Connected"
        except Exception as e:
            return False, str(e)

    def disconnect(self):
        self.running = False
        if self.ser:
            self.ser.close()
            self.ser = None

    def send(self, cmd):
        if self.running:
            self.cmd_queue.put(cmd)

    def send_file(self, path):
        with open(path) as f:
            lines = [l.strip() for l in f if l.strip() and not l.startswith(";")]
            self.total_lines = len(lines)
            self.sent_lines = 0
            for line in lines:
                self.send(line)

    def request_temperature(self):
        """Enqueue a temperature query (M105). Safe no-op if not connected."""
        if self.running:
            self.send("M105")

    def on_message(self, fn):
        self.callbacks.append(fn)

    def _emit(self, msg):
        for cb in self.callbacks:
            cb(msg)

    def _worker(self):
        while self.running:
            try:
                cmd = self.cmd_queue.get(timeout=0.1)
                with self.ser_lock:
                    self.ser.write((cmd + "\n").encode())
                while True:
                    line = self.ser.readline().decode(errors="ignore").strip()
                    if line:
                        self._parse_line(line)
                        # enqueue for UI thread
                        try:
                            self.out_queue.put(line)
                        except Exception:
                            pass
                        # notify any internal callbacks (not the UI)
                        for cb in list(self.callbacks):
                            try:
                                cb(line)
                            except Exception:
                                pass
                    if line.startswith("ok"):
                        self.sent_lines += 1
                        break
            except queue.Empty:
                pass

    def read_messages(self):
        """Drain and return any pending serial messages as a list."""
        msgs = []
        try:
            while True:
                msgs.append(self.out_queue.get_nowait())
        except queue.Empty:
            pass
        return msgs

    def send_and_wait(self, cmd, ack_regex=None, timeout=5.0):
        """Send a command immediately and wait for an acknowledgement.
        If ack_regex is provided, wait for a line matching the regex (compiled
        as re). Otherwise wait for a line that starts with 'ok'. Returns
        (True, message) on success or (False, reason) on timeout/error.
        """
        if not self.running or not self.ser:
            return False, "Not connected"

        evt = threading.Event()
        pattern = re.compile(ack_regex) if ack_regex else None

        def _cb(line):
            if not line:
                return
            try:
                if pattern:
                    if pattern.search(line):
                        evt.set()
                else:
                    if line.strip().startswith("ok"):
                        evt.set()
            except Exception:
                pass

        # temporarily register callback to observe incoming lines
        self.callbacks.append(_cb)
        try:
            self.ser.write((cmd + "\n").encode())
        except Exception as e:
            try:
                self.callbacks.remove(_cb)
            except Exception:
                pass
            return False, str(e)

        ok = evt.wait(timeout)
        try:
            self.callbacks.remove(_cb)
        except Exception:
            pass
        return (True, "ACK") if ok else (False, "Timeout")

    def emergency_stop(self):
        """Attempt to immediately stop the printer.
        Clears queued commands and writes M112 directly to the serial port.
        Returns (True, msg) on success, (False, err) on failure.
        """
        if not self.running or not self.ser:
            return False, "Not connected"

        # clear queued commands so we don't keep sending after the E-stop
        try:
            with self.cmd_queue.mutex:
                self.cmd_queue.queue.clear()
        except Exception:
            pass

        try:
            self.ser.write(("M112\n").encode())
            return True, "Sent"
        except Exception as e:
            return False, str(e)

    def stop_printing(self):
        """Attempt a graceful stop for host-side printing: clear queued G-code
        lines so no further commands are sent, and send an M0 (stop/pause)
        to the printer. This is less drastic than M112 and lets the firmware
        remain in a safe state.
        """
        if not self.running or not self.ser:
            return False, "Not connected"

        # clear queued commands so we don't keep sending after the stop
        try:
            with self.cmd_queue.mutex:
                self.cmd_queue.queue.clear()
        except Exception:
            pass

        try:
            # send M0 (stop/pause); many firmwares honor this as a pause
            self.ser.write(("M0\n").encode())
            return True, "Stopped"
        except Exception as e:
            return False, str(e)

    def _parse_line(self, line):
        # Track temperature
        temp_match = re.search(r'T:([\d\.]+).*B:([\d\.]+)', line)
        if temp_match:
            self.temperature["T"] = float(temp_match.group(1))
            self.temperature["B"] = float(temp_match.group(2))
