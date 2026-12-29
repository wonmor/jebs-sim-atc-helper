"""Who is flying nearby, from IVAO's public live feed. Used to fix misheard callsigns."""
import json
import math
import re
import subprocess
import threading
import time
import urllib.request

FEED = "https://api.ivao.aero/v2/tracker/whazzup"
STATION = re.compile(r"\b[A-Z]{4}(?:_[A-Z0-9]+)*_(?:DEL|GND|TWR|APP|DEP|CTR|FSS)\b")
RANGE_NM = {"DEL": 8, "GND": 8, "TWR": 20, "APP": 60, "DEP": 60, "CTR": 220, "FSS": 400}


def distance_nm(lat1, lon1, lat2, lon2):
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 6880 * math.asin(min(1.0, math.sqrt(h)))


def nearby(feed, station, limit=30):
    """Short text lines for the aircraft closest to an online station."""
    here = next((a for a in feed["clients"]["atcs"] if a["callsign"] == station), None)
    at = (here or {}).get("lastTrack") or {}
    if at.get("latitude") is None:
        return []
    reach = RANGE_NM.get(station.rsplit("_", 1)[-1], 100)
    found = []
    for p in feed["clients"]["pilots"]:
        t = p.get("lastTrack") or {}
        if t.get("latitude") is None:
            continue
        d = distance_nm(at["latitude"], at["longitude"], t["latitude"], t["longitude"])
        if d <= reach:
            f = p.get("flightPlan") or {}
            found.append((d, f"{p['callsign']} {f.get('aircraftId') or ''} "
                             f"{f.get('departureId') or '?'}-{f.get('arrivalId') or '?'} "
                             f"{t.get('altitude', 0)}ft"))
    return [line for _, line in sorted(found)[:limit]]


def station_in(text):
    m = STATION.search(text or "")
    return m.group(0) if m else None


def aurora_station():
    """Your own position, read from Aurora's window title when you are controlling."""
    try:
        out = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True,
                             timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return next((s for line in out.splitlines() if "Aurora" in line and (s := station_in(line))), None)


class Traffic:
    """Refreshes only when a call comes in, and at most once a minute."""

    def __init__(self, brief=""):
        self.brief, self.lines, self.station = brief, [], None
        self.at, self.busy = 0.0, False

    def refresh(self):
        if self.busy or time.monotonic() - self.at < 60 and self.at:
            return
        self.busy = True
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self):
        try:
            self.station = station_in(self.brief) or aurora_station()
            if self.station:
                req = urllib.request.Request(FEED, headers={"User-Agent": "jebs-sim-atc-helper"})
                with urllib.request.urlopen(req, timeout=10) as r:
                    self.lines = nearby(json.load(r), self.station)
            else:
                self.lines = []
        except (OSError, ValueError, KeyError):
            pass  # keep the last list
        finally:
            self.at, self.busy = time.monotonic(), False
