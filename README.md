# Jeb's Sim ATC Helper

A small see-through overlay for **simulated** air traffic control on Linux. It listens to pilots' calls, writes down what they said, and suggests what you could say back, using [Claude Code](https://claude.com/claude-code).

This is part of **Orchestr Aerospace**'s research into using AI to reduce controllers' workload. We are testing it on the IVAO network. It is an independent project: **IVAO has not endorsed, approved or reviewed it.**

> **Simulation only.** Never use it for real aviation. Do not use it in IVAO exams or checkouts, where only approved software is allowed. The suggestions can be wrong; you are the controller. See [DISCLAIMER.md](DISCLAIMER.md).

## What it does

- **Hears pilots.** Turns the sound your speakers play into text, on your own computer.
- **Suggests a reply.** Shows ICAO phraseology in large text, sometimes with an alternative.
- **Does not guess.** It is told to use `[runway]`-style blanks for anything it does not know. This helps, but is not a guarantee.
- **Writes down the whole dialogue.** The transcript is always on, with times in UTC, and shows who spoke: a pilot, another controller, or you. Turn on **My voice** to include your side from your microphone.
- **Replays calls.** Press **▶** beside any of the last 30 calls to hear it again.
- **Translates.** With **Translate** on, calls in other languages are shown in English, with the original underneath.
- **Fixes misheard callsigns.** It compares them with the planes near you in IVAO's live data.
- **Checks readbacks.** It compares the pilot's readback with what you said.
- **Keeps notes.** One short strip per callsign. Notes and transcripts are saved as text files; **Open folder** shows them.
- **Sees Aurora (optional).** With **Screen** on, it sends a picture of the Aurora window only, never your whole desktop.

It never transmits, presses keys or controls Aurora. The overlay is an ordinary window, and it is not hidden from screen sharing or recording.

## Install

You need Linux with PipeWire or PulseAudio, Python 3.10 or newer, and Claude Code, signed in.

```bash
sudo apt install python3-venv python3-gi gir1.2-gtk-3.0 pulseaudio-utils x11-utils imagemagick
git clone https://github.com/wonmor/jebs-sim-atc-helper.git
cd jebs-sim-atc-helper
./install.sh
```

Then open **Jeb's Sim ATC Helper** from your app menu. The first start downloads the speech model (about 150 MB, or 480 MB for Translate).

## Use

1. Click **Brief** and fill in your position (such as `LFPG_TWR`), runway, QNH, taxi routes and next frequency. This matters most for good suggestions.
2. Control as usual. Suggestions appear a few seconds after a pilot stops talking.
3. With **My voice** on, just speak. With it off, click **I said this** if you used the suggestion, or type `said Korean Air 123, hold position`.
4. Type `note` and some text to add your own note, or type a pilot's call if it was misheard.

It listens only to Aurora's sound. If Aurora is not playing, it falls back to everything your computer plays, so pause music and videos. Use headphones, or your microphone may pick up the pilots too.

**My voice** listens to the microphone all the time, not only while you hold push-to-talk. Click **Pause** before talking to someone in the room.

### Screen capture

Aurora must run in X11 mode so that its window can be captured by itself:

```bash
./Aurora_Linux_x64.AppImage --ozone-platform=x11
```

### Options

| Option | Meaning |
|---|---|
| `--speech small.en` | Choose the Whisper model yourself |
| `--app NAME` | Listen to another app, or `--app ''` for all sound |
| `--model haiku` | Use a different Claude model (default: `sonnet`) |
| `--source NAME` | Listen to another source (`pactl list short sources`) |
| `--mic NAME` | Use another microphone for your voice |
| `--window NAME` | Capture a different window (default: `Aurora`) |
| `--no-log` | Do not save transcripts and notes |
| `--no-listen` | Start paused |

## Font

The overlay uses [Google Sans](https://fonts.google.com/specimen/Google+Sans) if it is installed, and your system font if not. The font is not included here. [sans-everywhere](https://github.com/wonmor/sans-everywhere) can install it.

## Speed and memory

Whisper normally processes 30 seconds of sound even for a 5-second call. This app trims that window to the length of the call.

Measured on a Pixelbook Go (Core i5-8200Y, 2 threads), on 10 noisy synthetic ATC calls with 28 key items (callsigns, numbers and instructions):

| Setup | Items right | Time per call | Memory |
|---|---|---|---|
| base.en, full window | 23/28 | 1.96 s | 348 MB |
| **base.en, trimmed (default)** | 22/28 | 0.5 s | 345 MB |
| **small, trimmed (Translate on)** | 25/28 | 1.65 s, plus about 1 s to detect the language | 730 MB |
| Parakeet TDT 0.6B v3, int8 | 19/28 | 1.28 s | 849 MB |

This is a small test, so treat close scores as equal. Times rise when the computer is busy. Claude's suggestion takes a few seconds more. **Pause** frees the speech model's memory.

## Limits

- Speech recognition struggles with accents, poor microphones and unusual callsigns.
- It cannot tell a pilot from another controller except by what they say.
- It uses your own Claude plan or API credit.
- With **My voice** off, it only knows what you said if you tell it.

## Tests

```bash
venv/bin/python -m unittest discover -s tests
```

## Legal

[Disclaimer and terms](DISCLAIMER.md) · [Privacy policy](PRIVACY.md) · [Third-party software](THIRD_PARTY_NOTICES.md) · [MIT License](LICENSE)
