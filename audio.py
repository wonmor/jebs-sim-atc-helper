"""Capture what the speakers are playing and cut it into radio transmissions."""
import subprocess
import threading

import numpy as np

RATE = 16000
FRAME = 480  # 30 ms


class Segmenter:
    """Energy-based voice detection with an adaptive noise floor."""

    def __init__(self, hang=0.6, min_speech=0.45, max_len=25.0):
        self.hang = int(hang * RATE / FRAME)
        self.min_speech = int(min_speech * RATE / FRAME)
        self.max_len = int(max_len * RATE / FRAME)
        self.floor = 0.002
        self.pre = []
        self.reset()

    def reset(self):
        self.buf, self.voiced, self.quiet = [], 0, 0

    @property
    def active(self):
        return bool(self.buf)

    def feed(self, frame):
        """Feed one float32 frame. Returns a finished transmission or None."""
        rms = float(np.sqrt(np.mean(frame * frame)))
        loud = rms > max(0.004, self.floor * 3)
        if not self.buf:
            if not loud:
                self.floor = 0.95 * self.floor + 0.05 * rms
                self.pre = (self.pre + [frame])[-8:]
                return None
            self.buf, self.pre = self.pre + [frame], []
            self.voiced, self.quiet = 1, 0
            return None
        self.buf.append(frame)
        if loud:
            self.voiced += 1
            self.quiet = 0
        else:
            self.quiet += 1
        if self.quiet >= self.hang or len(self.buf) >= self.max_len:
            clip = np.concatenate(self.buf) if self.voiced >= self.min_speech else None
            if len(self.buf) >= self.max_len and self.quiet == 0:
                # Constant noise: let the floor catch up so we do not lock on.
                self.floor = max(self.floor, rms / 3)
            self.reset()
            return clip
        return None


class Listener(threading.Thread):
    def __init__(self, source, on_clip, on_state, on_error):
        super().__init__(daemon=True)
        self.source, self.on_clip = source, on_clip
        self.on_state, self.on_error = on_state, on_error
        self.stopping = False
        self.proc = None

    def run(self):
        try:
            self.proc = subprocess.Popen(
                ["parec", f"--device={self.source}", "--format=s16le", f"--rate={RATE}",
                 "--channels=1", "--latency-msec=60", "--client-name=Jebs Sim ATC Helper"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as e:
            self.on_error(f"Cannot start audio capture: {e}")
            return
        seg, was = Segmenter(), False
        while not self.stopping:
            raw = self.proc.stdout.read(FRAME * 2)
            if len(raw) < FRAME * 2:
                break
            clip = seg.feed(np.frombuffer(raw, "<i2").astype(np.float32) / 32768)
            if seg.active != was:
                was = seg.active
                self.on_state(was)
            if clip is not None:
                self.on_clip(clip)
        if not self.stopping:
            err = self.proc.stderr.read().decode(errors="replace").strip()
            self.on_error(f"Audio capture stopped. {err}")

    def stop(self):
        self.stopping = True
        if self.proc:
            self.proc.terminate()
