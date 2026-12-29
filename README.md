# Jeb's Sim ATC Helper

A small see-through overlay for **simulated** air traffic control on Linux. It listens to pilots' calls, writes down what they said, and suggests what you could say back, using [Claude Code](https://claude.com/claude-code).

This is part of **Orchestr Aerospace**'s research into using AI to reduce controllers' workload. We are testing it on the IVAO network. It is an independent project: **IVAO has not endorsed, approved or reviewed it.**

> **Simulation only.** Never use it for real aviation. Do not use it in IVAO exams or checkouts, where only approved software is allowed. The suggestions can be wrong; you are the controller. See [DISCLAIMER.md](DISCLAIMER.md).

## What it does

- **Hears pilots.** Turns the sound your speakers play into text, on your own computer.
- **Suggests a reply.** Shows ICAO phraseology in large text, sometimes with an alternative.
- **Does not guess.** It is told to use `[runway]`-style blanks for anything it does not know. This helps, but is not a guarantee.
- **Checks readbacks.** Press **I said this** after you speak, and it compares the pilot's readback with it.
- **Keeps notes.** One short strip per callsign, saved to a text file.
- **Sees Aurora (optional).** With **Screen: on**, it sends a picture of the Aurora window only, never your whole desktop.

It never transmits, presses keys or controls Aurora. The overlay is an ordinary window, and it is not hidden from screen sharing or recording.

## Install

You need Linux with PipeWire or PulseAudio, Python 3.10 or newer, and Claude Code, signed in.

```bash
sudo apt install python3-venv python3-gi gir1.2-gtk-3.0 pulseaudio-utils x11-utils imagemagick
git clone https://github.com/wonmor/jebs-sim-atc-helper.git
cd jebs-sim-atc-helper
./install.sh
```

Then open **Jeb's Sim ATC Helper** from your app menu. The first start downloads the speech model (about 150 MB).

## Use

1. Click **Brief** and fill in your position, runway, QNH, taxi routes and next frequency. This matters most for good suggestions.
2. Control as usual. Suggestions appear a few seconds after a pilot stops talking.
3. Click **I said this** if you used the suggestion. If you said something else, type `said Korean Air 123, hold position`.
4. Type `note` and some text to add your own note, or type a pilot's call if it was misheard.

It hears everything your computer plays, so pause music and videos. Use headphones.

### Screen capture

Aurora must run in X11 mode so that its window can be captured by itself:

```bash
./Aurora_Linux_x64.AppImage --ozone-platform=x11
```

### Options

| Option | Meaning |
|---|---|
| `--speech small.en` | More accurate speech recognition, but slower |
| `--model haiku` | Use a different Claude model (default: `sonnet`) |
| `--source NAME` | Listen to another source (`pactl list short sources`) |
| `--window NAME` | Capture a different window (default: `Aurora`) |
| `--no-log` | Do not save transcripts and notes |
| `--no-listen` | Start paused |

## Font

The overlay uses [Google Sans](https://fonts.google.com/specimen/Google+Sans) if it is installed, and your system font if not. The font is not included here. [sans-everywhere](https://github.com/wonmor/sans-everywhere) can install it.

## Limits

- Speech recognition struggles with accents, poor microphones and unusual callsigns.
- It cannot tell a pilot from another controller except by what they say.
- It uses your own Claude plan or API credit.
- Your own voice is not recorded, so it only knows what you said if you tell it.

## Tests

```bash
venv/bin/python -m unittest discover -s tests
```

## Legal

[Disclaimer and terms](DISCLAIMER.md) · [Privacy policy](PRIVACY.md) · [Third-party software](THIRD_PARTY_NOTICES.md) · [MIT License](LICENSE)
