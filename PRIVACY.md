# Privacy policy

Last updated: 29 December 2026

This policy covers Jeb's Sim ATC Helper, an open-source program that runs on your own computer.

**In short:** the project has no servers, accounts, analytics or advertising, and its developers receive none of your data. Sound, including your voice, stays on your computer. Text, and screenshots if you switch them on, are sent to Anthropic through your own Claude Code account.

## What is handled, and where it goes

| Data | Used for | Where it goes | Saved on your computer? |
|---|---|---|---|
| Radio sound | Turning speech into text, and replay | Stays on your computer | No. The last 30 calls are held in memory until you quit |
| Your microphone, only when **My voice** is on | Turning your side into text | Stays on your computer | No, it is held in memory only |
| Transcripts of both sides | Suggestions, translation and notes | Anthropic, through Claude Code | Yes, unless you use `--no-log` |
| Your position brief | Suggestions | Anthropic, through Claude Code | Yes |
| What you mark or type as said, and calls you type | Readback checks and suggestions | Anthropic, through Claude Code | Yes, unless you use `--no-log` |
| Notes you type with `note` | Your own notes | Stay on your computer | Yes, unless you use `--no-log` |
| Your position's callsign | Finding planes near you | Used on your computer. IVAO's public feed is downloaded whole, without saying who or where you are | As part of your position brief |
| Picture of the Aurora window | Reading labels | Anthropic, only when **Screen** is on | No |

**My voice** is off until you switch it on, and your choice is remembered. While it is on, the microphone is heard the whole time the software is listening, not only during push-to-talk, so other people in the room could be transcribed and sent as text.

The software listens to Aurora's sound only. If Aurora is not playing, it hears **everything** your computer plays, so a call, video or voice chat could be transcribed and sent. Click **Pause** when you are not controlling.

A screenshot shows whatever is in the window at that moment, which can include names, network IDs and chat messages. Screen capture is off until you switch it on, and your choice is remembered.

## Other people's data

Transcripts can include other people's words, callsigns and names. You decide to collect this, so you are responsible for following the privacy, recording and consent rules that apply to you. Do not publish it without a lawful reason.

## Other companies

- **Anthropic** handles what is sent through Claude Code under its own terms and [privacy policy](https://www.anthropic.com/legal/privacy). How long it is kept, and whether it can be used to improve models, depends on your account type and settings.
- **IVAO** provides the live traffic feed, fetched at most once a minute while calls come in. Like any website, it can see your IP address.
- **Hugging Face** hosts the speech model. It is downloaded on first use, and the library may contact Hugging Face again to check for updates. Like any website, it can see your IP address. No audio or transcripts are sent there.

## Seeing and deleting your data

- Notes and transcripts: `~/.local/share/jebs-sim-atc-helper/`
- Position brief and settings: `~/.config/jebs-sim-atc-helper/`
- Speech model: `~/.cache/huggingface/`, which other programs may share

Files stay until you delete them. For data held by Anthropic, use your Claude account settings or contact Anthropic.

## Children

The software is not aimed at children. Use Claude Code only if you meet Anthropic's age requirements.

## Changes and contact

Changes to this policy appear in this repository's history. For questions, open an issue on GitHub. Issues are public, so do not include personal information.
