import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from audio import FRAME, RATE, Segmenter  # noqa: E402
from brain import has_blanks, parse, split_call  # noqa: E402
from network import nearby, station_in  # noqa: E402
from stt import HINT, is_junk  # noqa: E402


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

    def test_echo(self):
        from sim_atc_helper import is_echo
        heard = [(100, "Korean Air 123 request taxi")]
        self.assertTrue(is_echo("korean air 123, request taxi.", heard, 105))
        self.assertFalse(is_echo("Korean Air 123 request taxi", heard, 200))
        self.assertFalse(is_echo("Hold position, Asiana 751", heard, 105))

    def test_calls(self):
        r = parse("CALL: ATC | French | AFR23NK, descend FL180\nSAY: -")
        self.assertEqual(split_call(r["CALL"][0]), ("ATC", "French", "AFR23NK, descend FL180"))
        self.assertEqual(split_call("just text"), ("PILOT", "English", "just text"))

    def test_nearby(self):
        def at(lat, lon):
            return {"latitude": lat, "longitude": lon, "altitude": 9000}
        feed = {"clients": {"atcs": [{"callsign": "LFPG_TWR", "lastTrack": at(49, 2.5)}], "pilots": [
            {"callsign": "FAR1", "lastTrack": at(40, 2.5)},
            {"callsign": "AFR2", "lastTrack": at(49.2, 2.5), "flightPlan": {"arrivalId": "LFPG"}},
            {"callsign": "AFR1", "lastTrack": at(49.01, 2.5), "flightPlan": None}]}}
        self.assertEqual([x.split()[0] for x in nearby(feed, "LFPG_TWR")], ["AFR1", "AFR2"])
        self.assertEqual(nearby(feed, "NONE_TWR"), [])
        self.assertEqual(station_in("Position: LFFF_E_CTR, Paris"), "LFFF_E_CTR")
        self.assertIsNone(station_in("Aurora 1.0.38b JS_OBS"))

    def test_prompt_echo(self):
        self.assertTrue(is_junk(HINT[60:120]))

    def test_helpers(self):
        self.assertTrue(has_blanks("taxi via [taxi route]"))
        self.assertFalse(has_blanks("taxi via A"))
        self.assertTrue(is_junk("Thank you."))
        self.assertFalse(is_junk("Korean Air 123 ready"))


if __name__ == "__main__":
    unittest.main()
