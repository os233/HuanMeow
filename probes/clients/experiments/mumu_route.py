"""MuMu 1 companion app routing. Never starts a game or creates a display."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import time

APPS = {
    "settings": ("com.android.settings", "-a android.settings.SETTINGS"),
    "input": ("com.aliothmoon.maafw.testapp", "-n com.aliothmoon.maafw.testapp/.InputTestActivity"),
}
CLOUD = "com.pwrd.cloud.yh.laohu/com.pwrd.cloudgame.client_core."
LOBBY = CLOUD + "ui.HomeActivity"
PLAYER = CLOUD + "CloudGameActivity"


def shell(command):
    sdk = Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk/platform-tools/adb.exe"
    return subprocess.check_output(
        [str(sdk), "-s", "127.0.0.1:16416", "shell", command], timeout=12
    ).decode("utf-8")


def only(items, description):
    if len(items) != 1:
        raise RuntimeError(f"Expected one {description}, found {items}")
    return items[0]


class Focus:
    def __init__(self, dump):
        # Only the current windows are evidence. Request history can repeat old targets.
        headers = ("FocusedDisplayId:", "FocusedApplications:", "FocusedWindows:", "FocusRequests:")
        lines = [line.strip() for line in dump.splitlines() if line.strip()]
        marks = [i for i, line in enumerate(lines) if line.startswith(headers)]
        if len(marks) != 4 or tuple(lines[i] for i in marks[1:]) != headers[1:]:
            raise RuntimeError("Incomplete or ambiguous focus sections")
        top, apps, windows, end = marks
        match = re.fullmatch(r"FocusedDisplayId: (0|[1-9][0-9]{0,9})", lines[top])
        if not match or apps != top + 1:
            raise RuntimeError("Invalid focused display")
        self.top = int(match[1])
        self.apps = "\n".join(lines[apps + 1:windows])
        self.windows = {}
        self.window_ids = {}
        for line in lines[windows + 1:end]:
            row = re.fullmatch(r"displayId=(0|[1-9][0-9]{0,9}), name='([0-9a-fA-F]+) ([^']+)'", line)
            if not row or int(row[1]) > 2147483647 or int(row[1]) in self.windows:
                raise RuntimeError("Invalid or duplicate focused window")
            self.window_ids[int(row[1])] = row[2]
            self.windows[int(row[1])] = row[3]
        if self.top not in self.windows:
            raise RuntimeError("Missing globally focused window")

    def window(self, screen):
        if screen not in self.windows:
            raise RuntimeError(f"Missing window on display {screen}")
        return self.windows[screen]

    def task(self, package):
        screen, task = only(re.findall(
            rf"displayId=(\d+), name='ActivityRecord\{{[^']*? {re.escape(package)}/\S+ t(\d+)\}}'",
            self.apps
        ), f"existing task for {package}")
        return int(screen), int(task)

    def require_game(self, screen, page):
        if screen <= 0 or self.top == screen or page not in (LOBBY, PLAYER) or self.window(screen) != page:
            raise RuntimeError(f"Unsafe game window on display {screen}")


def displays():
    return {int(i): name for name, i in re.findall(
        r'mBaseDisplayInfo=DisplayInfo\{"([^"]+)", displayId (\d+),', shell("dumpsys display")
    )}


def game_screen(screens):
    screen = only([i for i, name in screens.items() if name == "MaaFwVirtualDisplay"], "game screen")
    if screen <= 0:
        raise RuntimeError("Invalid game display")
    return screen


def show(app, *, prime=False):
    package, intent = APPS[app]
    screens = displays()
    if prime:
        if ("MaaFwVirtualDisplay" in screens.values() or 0 not in screens
                or not any(name.startswith("mumuscreen") for name in screens.values())
                or "com.pwrd.cloud.yh.laohu" in shell("ps -A")):
            raise RuntimeError("Prime only on idle MuMu before creating the game screen")
        target = 0
    else:
        game = game_screen(screens)
        before = Focus(shell("dumpsys input"))
        page = before.window(game)
        before.require_game(game, page)
        target, task = before.task(package)
        if target <= 0 or target == game or not screens[target].startswith("mumuscreen"):
            raise RuntimeError("No separate MuMu display for this task")

    result = shell(f"am start -W --display {target} {intent}")
    if "Status: ok" not in result:
        raise RuntimeError(result)
    time.sleep(0.6)
    current = displays()
    after = Focus(shell("dumpsys input"))
    if prime:
        if "MaaFwVirtualDisplay" in current.values():
            raise RuntimeError("Unexpected game screen during priming")
    else:
        after.require_game(game, page)
        if game_screen(current) != game or after.task(package) != (target, task):
            raise RuntimeError("Companion task or display changed")
    actual, _ = after.task(package)
    if (actual <= 0 or after.top != actual or not current[actual].startswith("mumuscreen")
            or not after.window(actual).startswith(package + "/")):
        raise RuntimeError(f"Wrong foreground window for {package}")
    return actual


def tap_game(screen, page, x, y):
    # Bind to the claimed screen, never to a replacement after a restart.
    if screen != game_screen(displays()):
        raise RuntimeError("Game display changed")
    Focus(shell("dumpsys input")).require_game(screen, page)
    shell(f"input -d {screen} tap {int(x)} {int(y)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", choices=APPS)
    parser.add_argument("--prime", action="store_true", help="Open before creating the game display")
    args = parser.parse_args()
    print(f"{args.app} display={show(args.app, prime=args.prime)}")
