"""Local speech recognition. Audio never leaves the computer."""
import re

# Example calls work better than a word list: they teach the model aviation notation.
HINT = ("Air traffic control radio, ICAO phraseology. United 905, runway 1R, cleared for takeoff. "
        "Southwest 2148, turn right heading 330, climb and maintain 7,000. Delta 61, contact "
        "departure 120.9. Speedbird 117, climb FL310, squawk 2614. Cessna 31PD, wind 180 at 6, "
        "runway 10L, cleared to land. Niner, tree, fife, fower. Hold short, line up and wait, "
        "go around, traffic, altimeter, Roger, Wilco.")
# Phrases Whisper tends to make up when it hears only noise.
JUNK = {"", "you", "thank you", "thanks for watching", "bye", "okay", "so", "the"}
MARGIN = 2.0  # seconds of silence added after a clip


class Recognizer:
    """Whisper, with its fixed 30-second window cut down to the length of the call.

    That makes short radio calls about four times faster with no measurable loss."""

    def __init__(self, model="base.en", threads=2):
        import faster_whisper.transcribe as ft
        self.model = ft.WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=threads)
        self.multilingual = not model.endswith(".en")
        self.frames = 3000
        self.keep = self.reuse = None
        pad, encode = getattr(ft.pad_or_trim, "original", ft.pad_or_trim), self.model.encode

        def short_pad(array, length=3000, **kw):
            return pad(array, self.frames, **kw)

        def encode_once(features):  # language detection and decoding share one encoder pass
            if self.reuse is not None:
                out, self.reuse = self.reuse, None
                return out
            self.keep = encode(features)
            return self.keep

        short_pad.original = pad
        ft.pad_or_trim = short_pad
        self.model.encode = encode_once

    def text(self, clip):
        self.frames = min(3000, int((len(clip) / 16000 + MARGIN) * 50) * 2)
        self.reuse, language = None, "en"
        if self.multilingual:
            found, sure, _ = self.model.detect_language(clip)
            language = found if sure > 0.5 or found != "en" and sure > 0.35 else "en"
            self.reuse = self.keep
        segments, _ = self.model.transcribe(
            clip, language=language, beam_size=1, without_timestamps=True, temperature=0.0,
            condition_on_previous_text=False, initial_prompt=HINT if language == "en" else None)
        good = [s.text.strip() for s in segments
                if not (s.no_speech_prob > 0.7 and s.avg_logprob < -0.8)
                and s.compression_ratio < 2.4]
        self.keep = self.reuse = None
        out = " ".join(good).strip()
        return "" if is_junk(out) else out


def is_junk(text):
    plain = re.sub(r"[^\w ]", "", text.lower()).strip()
    return plain in JUNK or (len(plain) > 12 and plain in re.sub(r"[^\w ]", "", HINT.lower()))
