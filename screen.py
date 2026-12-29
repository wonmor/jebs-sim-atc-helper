"""Capture one app window (Aurora by default), never the whole desktop."""
import base64
import re
import subprocess


def find_window(name):
    """Return the id of the largest X11 window whose title or class contains name."""
    try:
        tree = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True,
                              timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    best, area = None, 200 * 200
    for line in tree.splitlines():
        m = re.match(r'\s+(0x[0-9a-f]+) (.*?)\s+(\d+)x(\d+)\+', line)
        if m and name.lower() in m.group(2).lower() and int(m.group(3)) * int(m.group(4)) > area:
            best, area = m.group(1), int(m.group(3)) * int(m.group(4))
    return best


def grab(name):
    """Return the window as a base64 JPEG, or None. Nothing is written to disk."""
    win = find_window(name)
    if not win:
        return None
    try:
        r = subprocess.run(["import", "-silent", "-window", win, "-resize", "1500x1500>",
                            "-quality", "80", "jpg:-"], capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return base64.b64encode(r.stdout).decode() if r.returncode == 0 and r.stdout else None
