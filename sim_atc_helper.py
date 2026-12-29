#!/usr/bin/env python3
"""Jeb's Sim ATC Helper: a small overlay that suggests phraseology for simulated ATC."""
import argparse
import datetime
import difflib
import gc
import os
import queue
import re
import signal
import subprocess
import threading
import time
from pathlib import Path

os.environ["GDK_BACKEND"] = "x11"  # Wayland does not let apps keep themselves on top

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
import numpy as np  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from audio import RATE, Listener  # noqa: E402
from brain import Brain, has_blanks, split_call  # noqa: E402
from network import Traffic  # noqa: E402
from screen import grab  # noqa: E402

CONFIG = Path(GLib.get_user_config_dir()) / "jebs-sim-atc-helper"
DATA = Path(GLib.get_user_data_dir()) / "jebs-sim-atc-helper"
BRIEF = CONFIG / "position.txt"
MIC = CONFIG / "mic-on"  # exists when your own voice is transcribed too
TRANSLATE = CONFIG / "translate-on"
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
/* Material 3 dark colours */
.root, .root * { font-family: "Google Sans", "Google Sans Text", "Product Sans", sans-serif; }
.root { background: rgba(19,19,20,0.94); border-radius: 28px; }
.root label, .root textview, .root textview text { color: #e3e3e3; background: transparent; }
.root .title { font-size: 16px; font-weight: 500; }
.root .dim { color: #c4c7c5; font-size: 12px; }
.root .on { color: #a8c7fa; font-size: 12px; }
.root .tiny { color: #8e918f; font-size: 11px; }
.root .card { background: #1e1f20; border-radius: 24px; padding: 13px 18px; }
.root .say { color: #ffffff; font-size: 22px; font-weight: 500; }
.root .alt { color: #c4c7c5; font-size: 13px; }
.root .warn { color: #fdd663; font-size: 13px; background: rgba(253,214,99,0.12);
  border-radius: 14px; padding: 8px 12px; }
.root .strip { background: #1e1f20; border-radius: 16px; padding: 9px 16px; }
.root .call { color: #a8c7fa; font-size: 13px; font-weight: 700; }
.root button { background: #333537; border: none; box-shadow: none; text-shadow: none;
  padding: 7px 18px; border-radius: 99px; min-height: 20px; transition: 150ms; }
.root button label { color: #e3e3e3; font-size: 13px; font-weight: 500; }
.root button:hover { background: #444648; }
.root button.primary { background: #a8c7fa; }
.root button.primary label { color: #062e6f; }
.root button.primary:hover { background: #bdd5fb; }
.root button.flat { background: transparent; padding: 7px 10px; }
.root button.flat:hover { background: rgba(227,227,227,0.10); }
.root button.tile { background: #282a2c; border-radius: 20px; padding: 10px 14px; }
.root button.tile:hover { background: #333537; }
.root button.tile image { color: #c4c7c5; }
.root button.tile .state { color: #c4c7c5; font-size: 11px; font-weight: 400; }
.root button.tile.active { background: #a8c7fa; }
.root button.tile.active:hover { background: #bdd5fb; }
.root button.tile.active label, .root button.tile.active image,
.root button.tile.active .state { color: #062e6f; }
.root button.play { background: transparent; padding: 2px 7px; }
.root button.play label { font-size: 11px; color: #a8c7fa; }
.root button.play:hover { background: rgba(168,199,250,0.16); }
.root button.play:disabled { opacity: 0.25; }
.root entry { background: #282a2c; color: #e3e3e3; border: 2px solid transparent;
  box-shadow: none; border-radius: 99px; padding: 6px 18px; font-size: 13px; }
.root entry:focus { border-color: #a8c7fa; }
"""



def is_echo(text, recent, now, window=20):
    """True if the microphone only picked up a pilot's call from the speakers."""
    return any(now - t < window and
               difflib.SequenceMatcher(None, text.lower(), old.lower()).ratio() > 0.65
               for t, old in recent)


class Line:
    """One row of the transcript, with its sound kept in memory for replay."""

    def __init__(self, who, text, clip=None):
        self.who, self.raw, self.clip = who, text, clip
        self.time = datetime.datetime.now(datetime.timezone.utc)
        self.saved = False


class App(Gtk.Window):
    KEEP_SOUND = 30   # calls that can be replayed
    KEEP_LINES = 200

    def __init__(self, args):
        super().__init__(title="Jeb's Sim ATC Helper")
        self.args = args
        self.jobs = queue.Queue()      # sound waiting to become text
        self.calls = queue.Queue()     # text waiting for Claude
        self.lines = []
        self.player = None
        self.sent_traffic = None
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
        self.traffic = Traffic(self.brain.brief)
        self.build()
        threading.Thread(target=self.worker, daemon=True).start()
        threading.Thread(target=self.thinker, daemon=True).start()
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

    @staticmethod
    def column(spacing, css=None):
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        if css:
            c.get_style_context().add_class(css)
        return c

    @staticmethod
    def row(*widgets, grow=None):
        r = Gtk.Box(spacing=7)
        for w in widgets:
            w.set_valign(Gtk.Align.CENTER)
            r.pack_start(w, w is grow, w is grow, 0)
        return r

    @staticmethod
    def set_active(button, on):
        ctx = button.get_style_context()
        (ctx.add_class if on else ctx.remove_class)("active")
        button.state.set_text("On" if on else "Off")

    def button(self, text, tip, fn, css=None):
        b = Gtk.Button(label=text, tooltip_text=tip, can_focus=False)
        if css:
            b.get_style_context().add_class(css)
        b.connect("clicked", lambda *_: fn())
        return b

    def tile(self, icon, name, tip, fn):
        """A Quick Settings style switch: icon, name, and On or Off."""
        b = self.button(None, tip, fn, "tile")
        words = self.column(0)
        title = self.label("name", wrap=False)
        title.set_text(name)
        b.state = self.label("state", wrap=False)
        words.pack_start(title, False, False, 0)
        words.pack_start(b.state, False, False, 0)
        line = self.row(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.LARGE_TOOLBAR), words)
        line.set_spacing(10)
        b.add(line)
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
        root = self.column(0, "root")
        drag.add(root)
        inner = self.column(10)
        inner.set_property("margin", 18)
        root.pack_start(inner, True, True, 0)

        # Header: what it is doing, and the main switch
        names = self.column(1)
        title = self.label("title", wrap=False)
        title.set_text("Jeb's Sim ATC Helper")
        self.status = self.label("dim", wrap=False)
        self.status.set_ellipsize(Pango.EllipsizeMode.END)
        self.status.set_text("Paused")
        names.pack_start(title, False, False, 0)
        names.pack_start(self.status, False, False, 0)
        self.listen_btn = self.button("Listen", "Start or stop listening", self.toggle_listen)
        brief = self.button("Brief", "Your runway, QNH, taxi routes and so on", self.edit_brief)
        close = self.button("\u2715", "Quit", self.quit, "flat")
        inner.pack_start(self.row(names, self.listen_btn, brief, close, grow=names),
                         False, False, 0)

        # The suggestion
        card = self.column(7, "card")
        self.heard = self.label("dim")
        self.say = self.label("say")
        self.alt = self.label("alt")
        self.warn = self.label("warn")
        for w in (self.heard, self.say, self.alt, self.warn):
            card.pack_start(w, False, False, 0)
        self.set_say("Waiting for a call\u2026")
        self.said_btn = self.button("I said this", "Log it, so readbacks can be checked",
                                    self.mark_said, "primary")
        self.copy_btn = self.button("Copy", "Copy the suggestion", self.copy)
        self.actions = self.row(self.said_btn, self.copy_btn)
        card.pack_start(self.actions, False, False, 2)
        inner.pack_start(card, False, False, 0)

        # One strip per callsign
        self.notes = self.column(5)
        inner.pack_start(self.notes, False, False, 0)

        self.entry = Gtk.Entry(placeholder_text="Type a call, or: said \u2026, note \u2026")
        self.entry.connect("activate", self.on_entry)
        self.entry.connect("button-press-event", self.start_typing)
        self.entry.connect("focus-out-event", self.stop_typing)
        inner.pack_start(self.entry, False, False, 0)

        # Switches: blue means on
        self.mic_btn = self.tile("audio-input-microphone-symbolic", "My voice",
                                 "Also transcribe your own voice from the microphone",
                                 self.toggle_mic)
        self.screen_btn = self.tile("video-display-symbolic", "Screen",
                                    "Send a picture of the Aurora window with each call",
                                    self.toggle_screen)
        self.translate_btn = self.tile("preferences-desktop-locale-symbolic", "Translate",
                                       "Understand other languages and show them in English",
                                       self.toggle_translate)
        self.label_mic()
        self.label_screen()
        self.set_active(self.translate_btn, TRANSLATE.exists())
        tiles = Gtk.Box(spacing=8, homogeneous=True)
        for t in (self.mic_btn, self.screen_btn, self.translate_btn):
            tiles.pack_start(t, True, True, 0)
        inner.pack_start(tiles, False, False, 0)

        self.dialogue = self.column(4)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        self.scroll.set_min_content_height(150)
        self.scroll.add(self.dialogue)
        self.dialogue.connect("size-allocate", self.follow)
        self.panel = self.column(0, "card")
        self.panel.pack_start(self.scroll, True, True, 0)
        folder = self.button("Open folder", "Saved transcripts and notes", self.open_folder)
        self.panel.pack_start(self.row(folder), False, False, 0)
        inner.pack_start(self.panel, True, True, 0)

        foot = self.label("tiny", wrap=False)
        foot.set_text("Simulation only. Not for exams or real ATC.")
        inner.pack_start(foot, False, False, 0)

        self.connect("destroy", lambda *_: self.quit())
        self.show_all()
        for w in (self.heard, self.alt, self.warn, self.notes, self.actions):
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

    def set_say(self, text):
        """Show the suggestion, with [blanks] picked out in amber."""
        safe = GLib.markup_escape_text(text)
        self.say.set_markup(re.sub(r"(\[[^\]]+\])", r'<span foreground="#ffc46b">\1</span>', safe))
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
        self.set_active(self.mic_btn, MIC.exists())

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

    def toggle_translate(self):
        if TRANSLATE.exists():
            TRANSLATE.unlink()
        else:
            TRANSLATE.touch()
        self.set_active(self.translate_btn, TRANSLATE.exists())
        if self.listener:
            self.set_status("Changing speech model\u2026")
            self.jobs.put(("load", None))

    def open_folder(self):
        Gtk.show_uri_on_window(self, DATA.as_uri(), Gdk.CURRENT_TIME)

    def add_line(self, line):
        """Show a call straight away; Claude's cleaned-up version replaces it shortly after."""
        line.play = self.button("\u25b6", "Play this call again", lambda: self.replay(line), "play")
        line.play.set_sensitive(line.clip is not None)
        line.play.set_valign(Gtk.Align.START)
        line.head, line.body, line.orig = (self.label(c) for c in ("tiny", "alt", "tiny"))
        for w in (line.head, line.body, line.orig):
            w.set_max_width_chars(44)
        words = self.column(1)
        for w in (line.head, line.body, line.orig):
            words.pack_start(w, False, False, 0)
        line.row = Gtk.Box(spacing=8)
        line.row.pack_start(line.play, False, False, 0)
        line.row.pack_start(words, True, True, 0)
        self.dialogue.pack_start(line.row, False, False, 0)
        line.row.show_all()
        line.orig.hide()
        self.set_line(line, line.who, "English", line.raw)
        self.lines.append(line)
        for old in self.lines[:-self.KEEP_SOUND]:
            old.clip = None
            old.play.set_sensitive(False)
        for old in self.lines[:-self.KEEP_LINES]:
            old.row.destroy()
        self.lines = self.lines[-self.KEEP_LINES:]
        if line.who == "YOU":
            self.save_line(line, line.raw)

    def set_line(self, line, who, language, text):
        colour = {"PILOT": "#a8c7fa", "ATC": "#fdd663", "YOU": "#7ee2a8"}[who]
        spoken = "" if language.lower() == "english" else f"  {GLib.markup_escape_text(language)}"
        line.head.set_markup(f'<span foreground="{colour}" weight="bold">{who}</span>'
                             f"  {line.time:%H:%M:%S}Z{spoken}")
        line.body.set_text(text)
        foreign = bool(spoken) and text.strip().lower() != line.raw.strip().lower()
        line.orig.set_text(line.raw if foreign else "")
        line.orig.set_visible(foreign)
        line.who = who

    def save_line(self, line, text):
        if line.saved:
            return
        line.saved = True
        same = text.strip().lower() == line.raw.strip().lower()
        self.save("transcripts", line.who, text if same else f"{text}  [heard: {line.raw}]", line.time)

    def follow(self, *_):
        """Keep the newest call in view, unless you scrolled up to read."""
        adj = self.scroll.get_vadjustment()
        end = adj.get_upper() - adj.get_page_size()
        if getattr(self, "last_end", 0) - adj.get_value() < 30:
            GLib.idle_add(lambda: (adj.set_value(adj.get_upper()), False)[1])
        self.last_end = end

    def replay(self, line):
        """Play a call again. A second press stops it."""
        if self.player and self.player.poll() is None:
            self.player.terminate()
            if self.playing is line:
                return
        if line.clip is None:
            return
        self.playing = line
        threading.Thread(target=self.play, args=(line,), daemon=True).start()

    def play(self, line):
        listener = self.listener
        try:
            player = self.player = subprocess.Popen(
                ["pacat", "--playback", "--format=s16le", f"--rate={RATE}", "--channels=1",
                 "--client-name=Jebs Sim ATC Helper replay"], stdin=subprocess.PIPE)
            if listener:
                listener.muted = True  # do not transcribe our own replay
            self.ui(line.play.set_label)("\u25a0")
            player.communicate(line.clip)
        except (OSError, ValueError) as e:
            self.ui(self.show_error)(f"Cannot play sound: {e}")
        finally:
            if listener:
                time.sleep(0.3)
                listener.muted = False
            self.ui(line.play.set_label)("\u25b6")

    # ---- screen ----
    def label_screen(self):
        self.set_active(self.screen_btn, SCREEN.exists())

    def toggle_screen(self):
        if SCREEN.exists():
            SCREEN.unlink()
        else:
            SCREEN.touch()
        self.label_screen()

    def ask(self, lines, kind):
        image = None
        if SCREEN.exists():
            image = grab(self.args.window)
            if not image:
                self.ui(self.set_status)(f"Screen on, but no {self.args.window} window found")
        self.traffic.refresh()
        context = "TRANSLATE: on" if TRANSLATE.exists() else "TRANSLATE: off"
        near = self.traffic.lines[:20]
        if near and (near != self.sent_traffic or self.brain.fresh()):
            self.sent_traffic = near
            context += f"\nTRAFFIC NEARBY {self.traffic.station} (live IVAO data):\n" + "\n".join(near)
        self.brain.on_partial = self.ui(lambda r: self.show_partial(r, lines))
        self.brain.on_done = self.ui(lambda r: self.show_done(r, lines))
        self.brain.ask([x.raw for x in lines], kind, image=image, context=context)
        self.ui(lambda: [self.save_line(x, x.body.get_text()) for x in lines])()

    # ---- listening ----
    def toggle_listen(self):
        if self.listener:
            self.listener.stop()
            self.listener = None
            self.sync_mic()
            self.jobs.put(("unload", None))
            self.listen_btn.set_label("Listen")
            self.set_status("Paused")
            return
        self.listen_btn.set_label("Pause")
        self.set_status("Loading speech recognition…")
        self.jobs.put(("load", None))
        self.listener = Listener(self.args.source, lambda c: self.jobs.put(("clip", c)),
                                 self.ui(self.on_voice), self.ui(self.show_error),
                                 app=self.args.app)
        self.listener.start()
        self.sync_mic()

    def on_voice(self, active):
        if self.listener and self.recognizer:
            self.set_status("● Receiving a call…" if active else "● Listening", live=True)

    # ---- background work ----
    def worker(self):
        """Sound to text. Kept apart from Claude, so a busy frequency never falls behind."""
        loaded = None
        while True:
            kind, data = self.jobs.get()
            try:
                if kind == "load":
                    want = self.args.speech or ("small" if TRANSLATE.exists() else "base.en")
                    if want != loaded:
                        self.recognizer = loaded = None  # free the old model first
                        gc.collect()
                        from stt import Recognizer
                        self.recognizer, loaded = Recognizer(want), want
                    self.brain.warm()
                    self.ui(self.on_voice)(False)
                elif kind == "unload" and not self.listener:
                    self.recognizer = loaded = None  # paused: give the memory back
                    gc.collect()
                elif kind in ("clip", "mic") and self.recognizer and self.listener:
                    text = self.recognizer.text(data)
                    if not text:
                        continue
                    sound = (np.clip(data, -1, 1) * 32767).astype("<i2").tobytes()
                    if kind == "clip":
                        self.recent = self.recent[-5:] + [(time.monotonic(), text)]
                        line = Line("PILOT", text, sound)
                        self.ui(self.show_heard)(line)
                        self.calls.put((line, "PILOT AUDIO"))
                    elif self.mic and not is_echo(text, self.recent, time.monotonic()):
                        self.brain.said(text)
                        self.ui(self.add_line)(Line("YOU", text, sound))
            except Exception as e:  # keep the overlay alive whatever happens
                self.ui(self.show_error)(f"{type(e).__name__}: {e}")

    def thinker(self):
        """Text to suggestions. Calls that pile up are sent to Claude together."""
        while True:
            line, kind = self.calls.get()
            batch, later = [line], None
            while kind == "PILOT AUDIO" and len(batch) < 5:
                try:
                    more, other = self.calls.get_nowait()
                except queue.Empty:
                    break
                if other != kind:
                    later = (more, other)
                    break
                batch.append(more)
            for group in ((batch, kind), ([later[0]], later[1]) if later else None):
                if group:
                    try:
                        self.ask(*group)
                    except Exception as e:
                        self.ui(self.show_error)(f"{type(e).__name__}: {e}")

    # ---- results ----
    def show_heard(self, line):
        self.put(self.heard, "Heard: " + line.raw)
        self.current = ""
        self.set_say("\u2026")
        self.actions.hide()
        self.put(self.alt, "")
        self.put(self.warn, "")
        self.add_line(line)

    def show_partial(self, r, lines):
        done = r["CALL"] if r["SAY"] else r["CALL"][:-1]  # the last one may still be arriving
        for line, call in zip(lines, done):
            self.set_line(line, *split_call(call))
        if done and lines[-1] is (self.lines or [None])[-1]:
            self.put(self.heard, "Heard: " + split_call(done[-1])[2])
        if r["SAY"]:
            self.set_say("No reply needed" if r["SAY"][0] == "-" else r["SAY"][0])

    def show_done(self, r, lines):
        self.show_partial(r, lines)
        self.current = r["SAY"][0] if r["SAY"] and r["SAY"][0] != "-" else ""
        self.actions.set_visible(bool(self.current))
        if not r["SAY"]:
            self.set_say("No suggestion")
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
        self.log("NOTE", f"{call} | {body}")
        self.draw_strips()

    def draw_strips(self):
        count = 2 if self.panel.get_visible() else 4  # leave room for the transcript
        for old in self.notes.get_children():
            old.destroy()
        for name, info in reversed(list(self.strips.items())[-count:]):
            call, words = self.label("call", wrap=False), self.label("alt")
            call.set_text(name)
            words.set_text(info)
            words.set_max_width_chars(40)
            strip = self.row(call, words, grow=words)
            strip.set_spacing(12)
            strip.get_style_context().add_class("strip")
            self.notes.pack_start(strip, False, False, 0)
            strip.show_all()
        self.notes.set_visible(bool(self.strips))
        self.fit()

    # ---- actions ----
    def mark_said(self, text=None):
        text = text or self.current
        if not text:
            return
        self.brain.said(text)
        self.add_line(Line("YOU", text))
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
            line = Line("PILOT", text)
            self.show_heard(line)
            self.calls.put((line, "PILOT CALL TYPED BY CONTROLLER"))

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
            self.traffic = Traffic(text)
            threading.Thread(target=self.brain.set_brief, args=(text,), daemon=True).start()
        d.destroy()

    def log(self, kind, text):
        self.save("notes", kind, text)

    def save(self, folder, kind, text, when=None):
        if self.args.no_log or not text:
            return
        now = when or datetime.datetime.now(datetime.timezone.utc)
        path = DATA / folder / f"{now:%Y-%m-%d}.txt"
        with open(os.open(path, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), "a") as f:
            f.write(f"{now:%H:%M:%S}Z {kind}: {text}\n")

    def quit(self):
        if self.listener:
            self.listener.stop()
        if self.mic:
            self.mic.stop()
        if self.player and self.player.poll() is None:
            self.player.terminate()
        self.brain.close()
        Gtk.main_quit()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", default="@DEFAULT_MONITOR@",
                   help="what to listen to when the app is not playing (default: the speakers)")
    p.add_argument("--app", default="aurora", help="listen only to this app's sound; use '' for all sound")
    p.add_argument("--mic", default="@DEFAULT_SOURCE@", help="microphone for your own voice")
    p.add_argument("--speech", help="Whisper model (default: base.en, or small with Translate on)")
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
