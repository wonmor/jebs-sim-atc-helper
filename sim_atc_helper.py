#!/usr/bin/env python3
"""Jeb's Sim ATC Helper: a small overlay that suggests phraseology for simulated ATC."""
import argparse
import datetime
import difflib
import os
import queue
import signal
import threading
import time
from pathlib import Path

os.environ["GDK_BACKEND"] = "x11"  # Wayland does not let apps keep themselves on top

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from audio import Listener  # noqa: E402
from brain import Brain, has_blanks  # noqa: E402
from screen import grab  # noqa: E402

CONFIG = Path(GLib.get_user_config_dir()) / "jebs-sim-atc-helper"
DATA = Path(GLib.get_user_data_dir()) / "jebs-sim-atc-helper"
BRIEF = CONFIG / "position.txt"
MIC = CONFIG / "mic-on"  # exists when your own voice is transcribed too
SCREEN = CONFIG / "screen-on"  # exists when screen capture is switched on
TEMPLATE = """Position: (for example RKSI_GND, Incheon Ground)
Runway in use:
Wind / QNH:
ATIS letter:
Taxi routes:
Next frequency:
Squawk range:
Other notes:
"""
CSS = b"""
.root, .root * { font-family: "Google Sans", "Google Sans Text", "Product Sans", sans-serif; }
.root { background: rgba(14,17,22,0.86); border-radius: 14px; }
.root label, .root textview, .root textview text { color: #e8ecf1; background: transparent; }
.root .dim { color: #9aa5b1; font-size: 11px; }
.root .say { color: #ffffff; font-size: 19px; font-weight: 600; }
.root .alt { color: #b9c6d3; font-size: 13px; }
.root .warn { color: #ffb74d; font-size: 13px; font-weight: 600; }
.root .on { color: #7ee2a8; font-size: 11px; }
.root button { background: rgba(255,255,255,0.10); color: #e8ecf1; border: none; box-shadow: none;
  text-shadow: none; padding: 3px 10px; border-radius: 7px; }
.root button:hover { background: rgba(255,255,255,0.22); }
.root entry { background: rgba(255,255,255,0.08); color: #fff; border: none; border-radius: 7px; }
"""



def is_echo(text, recent, now, window=20):
    """True if the microphone only picked up a pilot's call from the speakers."""
    return any(now - t < window and
               difflib.SequenceMatcher(None, text.lower(), old.lower()).ratio() > 0.65
               for t, old in recent)


class App(Gtk.Window):
    def __init__(self, args):
        super().__init__(title="Jeb's Sim ATC Helper")
        self.args = args
        self.jobs = queue.Queue()
        self.listener = None
        self.mic = None
        self.recent = []
        self.recognizer = None
        self.strips = {}
        self.current = ""
        CONFIG.mkdir(parents=True, exist_ok=True)
        for d in ("notes", "transcripts"):
            (DATA / d).mkdir(parents=True, exist_ok=True)
        self.brain = Brain(args.model, self.ui(self.show_partial), self.ui(self.show_done),
                           self.ui(self.show_error))
        self.brain.brief = BRIEF.read_text().strip() if BRIEF.exists() else ""
        self.build()
        threading.Thread(target=self.worker, daemon=True).start()
        if not args.no_listen:
            self.toggle_listen()

    @staticmethod
    def ui(fn):
        """Wrap a callback so worker threads can call it safely."""
        return lambda *a: GLib.idle_add(lambda: (fn(*a), False)[1])

    # ---- window ----
    def label(self, css, wrap=True):
        w = Gtk.Label(xalign=0, wrap=wrap, selectable=False)
        w.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        w.set_max_width_chars(56)
        w.get_style_context().add_class(css)
        return w

    def button(self, text, tip, fn):
        b = Gtk.Button(label=text, tooltip_text=tip, can_focus=False)
        b.connect("clicked", lambda *_: fn())
        return b

    def build(self):
        self.set_decorated(False)
        self.set_keep_above(True)
        self.set_accept_focus(False)  # never steal typing or push-to-talk keys
        self.stick()
        self.set_default_size(480, -1)
        self.set_app_paintable(True)
        visual = self.get_screen().get_rgba_visual()
        if visual:
            self.set_visual(visual)
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            self.get_screen(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        drag = Gtk.EventBox(visible_window=False)
        drag.connect("button-press-event", self.on_drag)
        self.add(drag)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        box.get_style_context().add_class("root")
        drag.add(box)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7, margin=12)
        box.pack_start(inner, True, True, 0)

        top = Gtk.Box(spacing=6)
        self.status = self.label("dim", wrap=False)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.set_text("Simulation only. Not for exams or real ATC.")
        top.pack_start(self.status, True, True, 0)
        self.listen_btn = self.button("Listen", "Start or stop listening", self.toggle_listen)
        top.pack_start(self.listen_btn, False, False, 0)
        self.screen_btn = self.button("", "Send a picture of the Aurora window with each call",
                                      self.toggle_screen)
        self.label_screen()
        top.pack_start(self.screen_btn, False, False, 0)
        top.pack_start(self.button("Brief", "Runway, QNH, taxi routes and so on", self.edit_brief),
                       False, False, 0)
        top.pack_start(self.button("×", "Quit", self.quit), False, False, 0)
        inner.pack_start(top, False, False, 0)

        self.heard = self.label("dim")
        self.say = self.label("say")
        self.alt = self.label("alt")
        self.warn = self.label("warn")
        for w in (self.heard, self.say, self.alt, self.warn):
            inner.pack_start(w, False, False, 0)
        self.say.set_text("Waiting for a call…")

        row = Gtk.Box(spacing=6)
        row.pack_start(self.button("I said this", "Log it, so readbacks can be checked",
                                   self.mark_said), False, False, 0)
        row.pack_start(self.button("Copy", "Copy the suggestion", self.copy), False, False, 0)
        self.entry = Gtk.Entry(placeholder_text="Type a call, or: said …, note …")
        self.entry.connect("activate", self.on_entry)
        self.entry.connect("button-press-event", self.start_typing)
        self.entry.connect("focus-out-event", self.stop_typing)
        row.pack_start(self.entry, True, True, 0)
        inner.pack_start(row, False, False, 0)

        row = Gtk.Box(spacing=6)
        self.mic_btn = self.button("", "Also transcribe your own voice from the microphone",
                                   self.toggle_mic)
        self.label_mic()
        row.pack_start(self.mic_btn, False, False, 0)
        row.pack_start(self.button("Transcript", "Show or hide the full dialogue",
                                   self.toggle_transcript), False, False, 0)
        row.pack_start(self.button("Open folder", "Saved transcripts and notes",
                                   self.open_folder), False, False, 0)
        inner.pack_start(row, False, False, 0)

        self.dialogue = Gtk.TextView(editable=False, cursor_visible=False, can_focus=False,
                                     wrap_mode=Gtk.WrapMode.WORD_CHAR)
        buf = self.dialogue.get_buffer()
        buf.create_tag("time", foreground="#7d8894")
        buf.create_tag("PILOT", foreground="#8cc8ff", weight=600)
        buf.create_tag("YOU", foreground="#7ee2a8", weight=600)
        self.end = buf.create_mark(None, buf.get_end_iter(), False)
        self.panel = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.panel.set_min_content_height(200)
        self.panel.add(self.dialogue)
        inner.pack_start(self.panel, True, True, 0)

        self.notes = self.label("alt")
        inner.pack_start(self.notes, False, False, 0)
        self.connect("destroy", lambda *_: self.quit())
        self.show_all()
        for w in (self.heard, self.alt, self.warn, self.notes, self.panel):
            w.hide()
        area = Gdk.Display.get_default().get_monitor(0).get_workarea()
        self.move(area.x + area.width - 500, area.y + 20)
        self.fit()

    def on_drag(self, _w, ev):
        if ev.button == 1:
            self.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)

    def put(self, widget, text):
        widget.set_text(text)
        widget.set_visible(bool(text))
        self.fit()

    def fit(self):
        """Shrink the window back to its content."""
        GLib.idle_add(lambda: (self.resize(480, 1), False)[1])

    def set_status(self, text, live=False):
        ctx = self.status.get_style_context()
        ctx.remove_class("on" if not live else "dim")
        ctx.add_class("on" if live else "dim")
        self.status.set_text(text)

    # ---- keyboard focus: only while typing in the box ----
    def start_typing(self, entry, ev):
        self.set_accept_focus(True)
        self.present_with_time(ev.time)
        entry.grab_focus()
        return False

    def stop_typing(self, *_):
        self.set_accept_focus(False)
        return False

    # ---- dialogue ----
    def label_mic(self):
        self.mic_btn.set_label("My voice: on" if MIC.exists() else "My voice: off")

    def toggle_mic(self):
        if MIC.exists():
            MIC.unlink()
        else:
            MIC.touch()
        self.label_mic()
        self.sync_mic()

    def sync_mic(self):
        """Run the microphone only while listening and switched on."""
        want = bool(self.listener) and MIC.exists()
        if want and not self.mic:
            self.mic = Listener(self.args.mic, lambda c: self.jobs.put(("mic", c)),
                                lambda _active: None, self.ui(self.show_error))
            self.mic.start()
        elif not want and self.mic:
            self.mic.stop()
            self.mic = None

    def toggle_transcript(self):
        self.panel.set_visible(not self.panel.get_visible())
        self.fit()

    def open_folder(self):
        Gtk.show_uri_on_window(self, DATA.as_uri(), Gdk.CURRENT_TIME)

    def add_line(self, who, text):
        now = datetime.datetime.now(datetime.timezone.utc)
        buf = self.dialogue.get_buffer()
        buf.insert_with_tags_by_name(buf.get_end_iter(), f"{now:%H:%M:%S}Z ", "time")
        buf.insert_with_tags_by_name(buf.get_end_iter(), who + "  ", who)
        buf.insert(buf.get_end_iter(), text + "\n")
        self.dialogue.scroll_mark_onscreen(self.end)
        self.save("transcripts", who, text)

    # ---- screen ----
    def label_screen(self):
        self.screen_btn.set_label("Screen: on" if SCREEN.exists() else "Screen: off")

    def toggle_screen(self):
        if SCREEN.exists():
            SCREEN.unlink()
        else:
            SCREEN.touch()
        self.label_screen()

    def ask(self, text, *kind):
        image = None
        if SCREEN.exists():
            image = grab(self.args.window)
            if not image:
                self.ui(self.set_status)(f"Screen on, but no {self.args.window} window found")
        self.brain.ask(text, *kind, image=image)

    # ---- listening ----
    def toggle_listen(self):
        if self.listener:
            self.listener.stop()
            self.listener = None
            self.sync_mic()
            self.listen_btn.set_label("Listen")
            self.set_status("Paused")
            return
        self.listen_btn.set_label("Pause")
        self.set_status("Loading speech recognition…")
        self.jobs.put(("load", None))
        self.listener = Listener(self.args.source, lambda c: self.jobs.put(("clip", c)),
                                 self.ui(self.on_voice), self.ui(self.show_error))
        self.listener.start()
        self.sync_mic()

    def on_voice(self, active):
        if self.listener and self.recognizer:
            self.set_status("● Receiving…" if active else "Listening", live=True)

    # ---- background work ----
    def worker(self):
        while True:
            kind, data = self.jobs.get()
            try:
                if kind == "load":
                    if not self.recognizer:
                        from stt import Recognizer
                        self.recognizer = Recognizer(self.args.speech)
                        self.recognizer.extra = " ".join(self.brain.brief.split())[:250]
                    self.brain.warm()
                    self.ui(self.on_voice)(False)
                elif kind == "clip" and self.recognizer and self.listener:
                    text = self.recognizer.text(data)
                    if text:
                        self.recent = self.recent[-5:] + [(time.monotonic(), text)]
                        self.ui(self.show_heard)(text)
                        self.ask(text)
                elif kind == "mic" and self.recognizer and self.mic:
                    text = self.recognizer.text(data)
                    if text and not is_echo(text, self.recent, time.monotonic()):
                        self.brain.said(text)
                        self.ui(self.add_line)("YOU", text)
                elif kind == "text":
                    self.ui(self.show_heard)(data)
                    self.ask(data, "PILOT CALL TYPED BY CONTROLLER")
            except Exception as e:  # keep the overlay alive whatever happens
                self.ui(self.show_error)(f"{type(e).__name__}: {e}")

    # ---- results ----
    def show_heard(self, text):
        self.put(self.heard, "Heard: " + text)
        self.current = ""
        self.say.set_text("…")
        self.put(self.alt, "")
        self.put(self.warn, "")
        self.add_line("PILOT", text)

    def show_partial(self, r):
        if r["SAY"]:
            self.say.set_text("No reply needed" if r["SAY"][0] == "-" else r["SAY"][0])

    def show_done(self, r):
        self.show_partial(r)
        self.current = r["SAY"][0] if r["SAY"] and r["SAY"][0] != "-" else ""
        if not r["SAY"]:
            self.say.set_text("No suggestion")
        self.put(self.alt, "\n".join("or: " + a for a in r["ALT"]))
        warn = list(r["WARN"])
        if has_blanks(self.current):
            warn.append("Fill in the [bracketed] parts yourself.")
        self.put(self.warn, "\n".join("⚠ " + w for w in warn))
        for note in r["NOTE"]:
            self.add_note(note)
        self.log("SUGGESTED", self.current)

    def show_error(self, text):
        self.put(self.warn, "⚠ " + text)

    def add_note(self, note):
        call, sep, body = (p.strip() for p in note.partition("|"))
        if not sep:
            call, body = "Note", note.strip()
        self.strips.pop(call, None)
        self.strips[call] = body
        recent = list(self.strips.items())[-6:]
        self.put(self.notes, "\n".join(f"{c}: {b}" for c, b in reversed(recent)))
        self.log("NOTE", f"{call} | {body}")

    # ---- actions ----
    def mark_said(self, text=None):
        text = text or self.current
        if not text:
            return
        self.brain.said(text)
        self.add_line("YOU", text)
        self.set_status("Logged: " + text, live=bool(self.listener))

    def copy(self):
        if self.current:
            Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).set_text(self.current, -1)

    def on_entry(self, entry):
        text = entry.get_text().strip()
        entry.set_text("")
        low = text.lower()
        if low.startswith("said "):
            self.mark_said(text[5:].strip())
        elif low.startswith("note "):
            self.add_note(text[5:].strip())
        elif text:
            self.jobs.put(("text", text))

    def edit_brief(self):
        d = Gtk.Dialog(title="Position brief", transient_for=self, modal=True)
        d.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Save", Gtk.ResponseType.OK)
        d.set_default_size(460, 320)
        view = Gtk.TextView(wrap_mode=Gtk.WrapMode.WORD, margin=8)
        view.get_buffer().set_text(BRIEF.read_text() if BRIEF.exists() else TEMPLATE)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.add(view)
        d.get_content_area().add(scroll)
        d.show_all()
        if d.run() == Gtk.ResponseType.OK:
            b = view.get_buffer()
            text = b.get_text(b.get_start_iter(), b.get_end_iter(), False)
            BRIEF.write_text(text)
            if self.recognizer:
                self.recognizer.extra = " ".join(text.split())[:250]
            threading.Thread(target=self.brain.set_brief, args=(text,), daemon=True).start()
        d.destroy()

    def log(self, kind, text):
        self.save("notes", kind, text)

    def save(self, folder, kind, text):
        if self.args.no_log or not text:
            return
        now = datetime.datetime.now(datetime.timezone.utc)
        path = DATA / folder / f"{now:%Y-%m-%d}.txt"
        with open(os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), "a") as f:
            f.write(f"{now:%H:%M:%S}Z {kind}: {text}\n")

    def quit(self):
        if self.listener:
            self.listener.stop()
        if self.mic:
            self.mic.stop()
        self.brain.close()
        Gtk.main_quit()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", default="@DEFAULT_MONITOR@",
                   help="PulseAudio source to listen to (default: what the speakers play)")
    p.add_argument("--mic", default="@DEFAULT_SOURCE@", help="microphone for your own voice")
    p.add_argument("--speech", default="base.en",
                   help="Whisper model: base.en is fast, small.en is more accurate")
    p.add_argument("--model", default="sonnet", help="Claude model: sonnet, haiku or opus")
    p.add_argument("--window", default="Aurora", help="window to capture when Screen is on")
    p.add_argument("--no-listen", action="store_true", help="start paused")
    p.add_argument("--no-log", action="store_true", help="do not save transcripts and notes")
    args = p.parse_args()
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    App(args)
    Gtk.main()


if __name__ == "__main__":
    main()
