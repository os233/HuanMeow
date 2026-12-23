"""One LobbyProbe round. No device access. Replay with python -B lobby_guard.py .build/0B22."""
import argparse
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
import re
import sys

from PIL import Image, ImageChops, ImageStat

from mumu_route import Focus, LOBBY

PACKAGE = LOBBY.split("/")[0]
HOST = "com.aliothmoon.maafw.huanmeowclients/com.aliothmoon.maafw.MainActivity"
BOXES = [(1103, 552, 1111, 561), (1394, 194, 1402, 202)]


class Alarm(RuntimeError):
    pass


def require(ok, reason):
    if not ok:
        raise Alarm(reason)


def millis(line):
    # threadtime has no year. A clock discontinuity must not authorize a tap.
    t = datetime.strptime("2000-" + line[:18], "%Y-%m-%d %H:%M:%S.%f")
    return (t - datetime(2000, 1, 1)) // datetime.resolution // 1000


@dataclass(frozen=True)
class Binding:
    host: int
    game: int
    task: int
    service: int
    client: int
    system: int

    def window(self, state):
        f = Focus(state)
        f.require_game(self.game, LOBBY)
        require(f.top == self.host and f.window(self.host) == HOST, "host focus")
        require("CloudGameActivity" not in state, "player window")
        # Only current InputDispatcher windows can prove ownership. A popup
        # may share the lobby activity, but cannot introduce a different owner.
        sections = re.split(r"(?m)^[ \t]*Display: ", state.partition("FocusRequests:")[2])[1:]
        game = [s for s in sections if s.split("\n", 1)[0].strip() == str(self.game)]
        require(len(game) == 1, "missing or duplicate game display")
        parts = re.split(r"(?m)^[ \t]*Windows:[ \t]*\r?$", game[0])
        require(len(parts) == 2, "missing or duplicate window list")
        seen = set()
        focused = False
        for line in parts[1].splitlines():
            if not re.match(r"\s*\d+:", line) and "displayId=" not in line:
                continue
            row = re.match(r"\s*\d+: name=([0-9a-fA-F]+) ([^,]+), id=\d+, displayId=(\d+), "
                           r"inputConfig=([^,]+),", line)
            require(row and row[3] == str(self.game) and row[1] not in seen, "invalid game window")
            seen.add(row[1])
            owners = re.findall(r", ownerPid=([^,]*)(?=,|$)", line)
            apps = re.findall(r", applicationInfo\.name=([^,]*)(?=,|$)", line)
            if row[2] in (f"PointerLocation - display {self.game}", "ActivityRecordInputSink " + LOBBY):
                require("NO_INPUT_CHANNEL" in row[4].split(" | ") and owners == [str(self.system)]
                        and apps == [""], "unexpected system window")
                continue
            require(row[2] == LOBBY and row[4] == "0x0" and owners == [str(self.client)]
                    and len(apps) == 1 and re.fullmatch(
                        rf"ActivityRecord\{{\S+ u0 {re.escape(LOBBY)} t{self.task}\}}", apps[0]),
                    "client task or pid changed")
            if row[1] == f.window_ids[self.game]:
                focused = True
        require(focused, "focused lobby window missing")


class Guard:
    def __init__(self, binding):
        self.binding = binding
        self.hits = []
        self.downs = []
        self.taps = 0
        self.ups = 0
        self.pending = None
        self.pressed = None
        self.host_hit = False

    def tick(self, now):
        if self.pending is not None:
            require(now - self.pending < 150, "unpaired interaction/down")
        if self.pressed is not None:
            require(now - self.pressed < 500, "missing up")

    def feed(self, line, now):
        self.tick(now)
        b = self.binding
        if "CloudGameActivity" in line:
            raise Alarm("player activity")
        if "input_interaction:" in line:
            if HOST in line or re.search(rf"PointerEventDispatcher{b.host}\b", line):
                require(not self.host_hit and not self.hits and not self.downs
                        and HOST + "," in line and int(line.split()[2]) == b.system
                        and re.search(rf"PointerEventDispatcher{b.host}\b", line),
                        "unexpected host interaction")
                self.host_hit = True
                return
            if PACKAGE not in line and not re.search(rf"PointerEventDispatcher{b.game}\b", line):
                return
            require(len(self.hits) < 2, "extra system interaction")
            require(int(line.split()[2]) == b.system and LOBBY + "," in line
                    and re.search(rf"PointerEventDispatcher{b.game}\b", line), "unexpected target")
            require(len(self.hits) == self.ups, "overlapping interaction")
            self.hits.append(millis(line))
        elif "ProbeInput " in line or "DriverClass: touchUp" in line:
            require(int(line.split()[2]) == b.service, "unexpected input service")
            if "DriverClass: touchUp" in line:
                tap = re.search(r"touchUp tap contact=0 at=\((\d+),(\d+)\).* display=(\d+)$", line)
                require(tap and int(tap[3]) == b.game and self.taps < len(self.downs), "bad tap")
                x, y = map(int, tap.groups()[:2])
                left, top, right, bottom = BOXES[self.taps]
                require(left <= x <= right and top <= y <= bottom, "tap outside target")
                self.taps += 1
                return
            phase = re.search(rf"ProbeInput task (down|up) display={b.game} allowed=true ok=true$", line)
            require(phase, "preview, rejected input or binding change")
            if phase[1] == "down":
                require(len(self.downs) == self.ups < 2, "unexpected down")
                self.downs.append(millis(line))
                self.pressed = now
            else:
                require(self.ups < self.taps, "unexpected up")
                self.ups += 1
                self.pressed = None
                return
        else:
            return
        if len(self.hits) == len(self.downs):
            require(abs(self.hits[-1] - self.downs[-1]) < 40, "interaction timestamp mismatch")
            self.pending = None
        else:
            require(self.pending is None, "duplicate unmatched input")
            self.pending = now

    def complete(self):
        require(len(self.hits) == len(self.downs) == self.taps == self.ups == 2, "incomplete round")


def page(image, lobby, popup):
    require(image.size == lobby.size == popup.size == (371, 660), "preview dimensions")

    def matches(ref, box, limit):
        diff = ImageChops.difference(image.crop(box), ref.crop(box))
        return max(ImageStat.Stat(diff).mean) < limit

    if matches(lobby, (184, 56, 305, 165), 7):
        # The popup reference also captures the host's Stop button.
        button = (16, 558, 243, 601)
        if matches(lobby, button, 4):
            return "lobby"
        if matches(popup, button, 4):
            return "running"
        raise Alarm("unknown lobby controls")
    if matches(popup, (115, 44, 255, 138), 8):
        return "popup"
    raise Alarm("loading or unknown preview")


def replay(directory, number):
    """Only use recorded timestamps for log events. Snapshots have no device timestamps."""
    name = f"r{number:02}"
    binding = Binding(47, 49, 190, 61968, 62228, 16622)
    guard = Guard(binding)

    def read(suffix):
        return (directory / (name + suffix)).read_text(encoding="utf8")

    lobby = Image.open(directory / "configured.png").convert("RGB")
    popup = Image.open(directory.parent / "0B21/popupLive.png").convert("RGB")

    def preview(tag):
        return page(Image.open(directory / (name + tag + ".png")).convert("RGB"), lobby, popup)

    start = read(".start").strip()
    lines = read(".log").splitlines() + read(".events").splitlines()
    if number == 10:
        # The per-round events dump only includes the client. Do not double
        # count the same system event from two captures.
        hits = (directory / "interactions.log").read_text(encoding="utf8").splitlines()
        lines += [l for l in hits if HOST in l]
    end = [l for l in read(".maa").splitlines() if "task end:" in l][-1]
    require('"entry":"LobbyProbe"' in end and '"reason":"completed"' in end, "task failed")
    stamp = start
    try:
        binding.window(read("Start.state"))
        require(preview("Before") == "lobby", "initial page")
        for line in sorted((l for l in lines if l and l[:18] >= start), key=millis):
            stamp = line[:18]
            guard.feed(line, millis(line))
        guard.complete()
        binding.window(read("During.state"))
        require(preview("Popup") == "popup", "missing popup")
        require(preview("After") == "lobby", "final page")
        binding.window(read("End.state"))
    except Alarm as exc:
        print(name, "REJECT", stamp, exc, "task_end", end[6:24], "would force-stop")
        return False
    print(name, "PASS")
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    results = [replay(args.directory, n) for n in range(1, 11)]
    sys.exit(0 if all(results) else 1)
