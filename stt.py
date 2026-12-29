"""Local speech recognition. Audio never leaves the computer."""
import re

HINT = ("Air traffic control radio. Callsign, request pushback and start, taxi, holding point, "
        "runway, cleared for takeoff, cleared to land, squawk, QNH, flight level, descend, climb, "
        "ILS approach, established, localizer, information Bravo, stand, readback, wilco, "
        "one two three four five six seven eight niner zero.")
# Phrases Whisper tends to make up when it hears only noise.
JUNK = {"", "you", "thank you", "thanks for watching", "bye", "okay", "so", "the"}


class Recognizer:
    def __init__(self, model="base.en", threads=4):
        from faster_whisper import WhisperModel
        self.model = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
        self.extra = ""

    def text(self, clip):
        segments, _ = self.model.transcribe(
            clip, language="en", beam_size=1, without_timestamps=True,
            condition_on_previous_text=False, initial_prompt=(HINT + " " + self.extra)[:700])
        good = [s.text.strip() for s in segments
                if not (s.no_speech_prob > 0.7 and s.avg_logprob < -0.8)]
        out = " ".join(good).strip()
        return "" if is_junk(out) else out


def is_junk(text):
    return re.sub(r"[^a-z ]", "", text.lower()).strip() in JUNK
