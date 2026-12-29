import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from audio import FRAME, RATE, Segmenter  # noqa: E402
from brain import has_blanks, parse  # noqa: E402
from stt import is_junk  # noqa: E402


def feed(seconds, level, seg):
    rng = np.random.default_rng(1)
    clips = []
    for _ in range(int(seconds * RATE / FRAME)):
        c = seg.feed(rng.normal(0, level, FRAME).astype("float32") if level else np.zeros(FRAME, "float32"))
        if c is not None:
            clips.append(c)
    return clips


class Core(unittest.TestCase):
    def test_splits_two_calls(self):
        s, clips = Segmenter(), []
        for sec, lvl in ((1, 0), (2, .1), (1, 0), (3, .1), (1, 0)):
            clips += feed(sec, lvl, s)
        self.assertEqual(len(clips), 2)
        self.assertGreater(len(clips[1]), len(clips[0]))

    def test_ignores_clicks(self):
        s = Segmenter()
        self.assertEqual(feed(.1, .2, s) + feed(1, 0, s), [])

    def test_parse(self):
        r = parse("SAY: Korean Air 123, hold position\nchatter\nNOTE: KAL123 | taxi\nWARN: ")
        self.assertEqual(r["SAY"], ["Korean Air 123, hold position"])
        self.assertEqual(r["NOTE"], ["KAL123 | taxi"])
        self.assertEqual(r["WARN"], [])

    def test_helpers(self):
        self.assertTrue(has_blanks("taxi via [taxi route]"))
        self.assertFalse(has_blanks("taxi via A"))
        self.assertTrue(is_junk("Thank you."))
        self.assertFalse(is_junk("Korean Air 123 ready"))


if __name__ == "__main__":
    unittest.main()
