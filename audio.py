"""Capture radio sound and cut it into transmissions."""
import json
import subprocess
import threading
import time

import numpy as np

RATE = 16000
FRAME = 480  # 30 ms


class Segmenter:
    """Energy-based voice detection with an adaptive noise floor."""

    def __init__(self, hang=0.4, min_speech=0.45, max_len=25.0):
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


def app_stream(name):
    """Return the index of an app's playback stream, so only that app is heard."""
    try:
        out = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True,
                             text=True, timeout=3).stdout
        for s in json.loads(out or "[]"):
            p = s.get("properties", {})
            if any(name.lower() in p.get(k, "").lower()
                   for k in ("application.process.binary", "application.name")):
                return s["index"]
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return None


class Listener(threading.Thread):
    """Records an app's sound, or a source such as the speakers or a microphone."""

    def __init__(self, source, on_clip, on_state, on_error, app=None):
        super().__init__(daemon=True)
        self.source, self.app = source, app
        self.on_clip, self.on_state, self.on_error = on_clip, on_state, on_error
        self.stopping = False
        self.muted = False  # set while a replay is playing
        self.proc = None

    def run(self):
        while not self.stopping:
            stream = app_stream(self.app) if self.app else None
            target = f"--device={self.source}" if stream is None else f"--monitor-stream={stream}"
            began = time.monotonic()
            try:
                self.proc = subprocess.Popen(
                    ["parec", target, "--format=s16le", f"--rate={RATE}", "--channels=1",
                     "--latency-msec=60", "--client-name=Jebs Sim ATC Helper"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError as e:
                self.on_error(f"Cannot start audio capture: {e}")
                return
            self._read(waiting=bool(self.app) and stream is None, from_app=stream is not None)
            self.proc.terminate()
            self.proc.wait()
            if not self.stopping and time.monotonic() - began < 2:
                time.sleep(2)  # the source is missing: try again without spinning

    def _read(self, waiting, from_app):
        seg, was, frames = Segmenter(), False, 0
        while not self.stopping:
            raw = self.proc.stdout.read(FRAME * 2)
            if len(raw) < FRAME * 2:
                return
            frame = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
            if self.muted and not from_app:
                frame = np.zeros_like(frame)
            clip = seg.feed(frame)
            if seg.active != was:
                was = seg.active
                self.on_state(was)
            if clip is not None:
                self.on_clip(clip)
            frames += 1
            if waiting and not seg.active and frames % 170 == 0 and app_stream(self.app) is not None:
                return  # the app has started playing: switch to it

    def stop(self):
        self.stopping = True
        if self.proc:
            self.proc.terminate()
