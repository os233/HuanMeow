"""Guarded MuMu 1 LobbyProbe batch. Requires an already prepared v24 lobby.

No login, installation, display creation or retry. One watch_lobby process
covers the entire batch, including preflight between rounds. Never import the historical device script for replay.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time

from lobby_guard import Alarm, Binding, HOST, require
from watch_lobby import BindingChanged, EXIT_BINDING_CHANGED, device_options, now_ms, processes, stop, verify

APP = HOST.split("/")[0]
ROOT = Path(__file__).resolve().parent
BASE = "/sdcard/Android/data/" + APP + "/files"
V24 = "62443281f6e03bb3bc5221f27b1e2a3f7e3f8c12605c9708a60778bd5367c485"
NODES = ["LobbyProbe", "LobbyReady", "LobbyInfoTap", "LobbyInfoOpen", "LobbyInfoClose", "LobbyVisible"]


def check_install(shell, b, physical):
    require(shell("id -u") == "2000", "expected shell")
    apk = shell("pm path " + APP).removeprefix("package:")
    require(re.fullmatch(r"/data/app/[\w=+~-]+/" + re.escape(APP) + r"-[\w=+~-]+/base.apk", apk),
            "unexpected host path")
    require(shell("sha256sum " + apk).split()[0] == V24, "expected v24")
    for name in ("interface.json", "resource/pipeline/launch.json", "resource/pipeline/lobby.json"):
        expected = hashlib.sha256((ROOT.parent / name).read_bytes()).hexdigest()
        require(shell("sha256sum " + BASE + "/pi/" + name).split()[0] == expected, "PI mismatch")
    displays = shell("dumpsys display")
    names = {int(i): name for name, i in re.findall(
        r'mBaseDisplayInfo=DisplayInfo\{"([^"]+)", displayId (\d+),', displays)}
    require(names[b.game] == "MaaFwVirtualDisplay" and names[b.host].startswith("mumuscreen")
            and f'DisplayDeviceInfo{{"{names[b.host]}": uniqueId="local:{physical}"' in displays,
            "display binding changed")


def task_log(shell, b):
    lines = shell("tail -n 650 " + BASE + "/log/maafw.log").splitlines()
    tasks = []
    actions = []
    for line in lines:
        if f"[Px{b.service}]" not in line:
            continue
        match = re.search(r"task (start|end): \[cb_detail=", line)
        if match:
            data, _ = json.JSONDecoder().raw_decode(line[match.end():])
            tasks.append((match[1], data))
            if match[1] == "start":
                actions.clear()
        elif "action [i=" in line:
            action, _ = json.JSONDecoder().raw_decode(line.split("[result=", 1)[1])
            actions.append((action["name"], action["action"], action["success"]))
    require(tasks, "missing task history")
    return tasks, actions


def completed(event, entry):
    phase, task = event
    return (phase == "end" and task["entry"] == entry and task["status"] == 3000
            and task["reason"] == "completed")


def preflight(shell, b, previous):
    tasks, _ = task_log(shell, b)
    last = tasks[-1]
    require(completed(last, "LaunchCloud" if previous is None else "LobbyProbe"), "not idle")
    baseline = last[1]["task_id"]
    require(previous is None or baseline == previous, "unexpected task between rounds")
    b.window(shell("dumpsys input"))
    cfg = json.loads(shell(f"run-as {APP} cat files/datastore/user_configuration.json"))["config"]
    active, = [item for item in cfg["configurations"] if item["id"] == cfg["activeConfigurationId"]]
    require([a["taskName"] for a in active["tasks"] if a["enabled"]] == ["LobbyProbe"],
            "unsafe task selection")
    return baseline, active["id"]


def result(shell, b, baseline):
    tasks, actions = task_log(shell, b)
    index, = [i for i, (phase, t) in enumerate(tasks) if phase == "end" and t["task_id"] == baseline]
    new = tasks[index + 1:]
    if not new:
        return None
    phase, first = new[0]
    require(phase == "start" and first["entry"] == "LobbyProbe" and first["task_id"] > baseline,
            "unexpected task start")
    if len(new) == 1:
        return None
    require(len(new) == 2 and completed(new[1], "LobbyProbe")
            and new[1][1]["task_id"] == first["task_id"], "unexpected task completion")
    require(actions == [(node, "Click" if i in (2, 4) else "DoNothing", True)
                        for i, node in enumerate(NODES)], "unexpected action sequence")
    return first["task_id"]


def launch(args, b, done, output):
    cmd = [sys.executable, "-B", str(ROOT / "watch_lobby.py"), "--report", "--arm-force-stop",
           "--rounds", str(args.rounds),
           "--adb", str(args.adb), "--done", str(done), "--physical", str(args.physical),
           "--popup", str(args.popup), "--lobby", str(args.lobby)]
    for name, value in vars(b).items():
        cmd.extend(["--" + name, str(value)])
    return subprocess.Popen(cmd, stdout=output)


def supervise(proc, shell, b, folder, previous, number, final, consumed):
    done = folder / "done"
    report = folder.parent / "watch.log"
    start = now_ms()
    last_sample = sent = finished = task = None
    ready = passed = popup = False
    baseline, config_id = preflight(shell, b, previous)
    require(proc.poll() is None, "watcher exited during preflight")
    requested = now_ms()
    (folder / "request").touch(exist_ok=False)
    next_check = start
    while True:
        code = proc.poll()
        now = now_ms()
        require(now - start < 24000, "controller deadline")
        # Only consume newline-terminated records. Re-read after exit to include PASS.
        content = report.read_bytes()
        records = content.split(b"\n")[:-1]
        require(len(records) >= consumed, "truncated monitor report")
        for raw in records[consumed:]:
            tag, _, line = raw.decode("ascii").strip().partition(" ")
            require(tag == str(number), "wrong monitor round")
            require(not passed, "data after PASS")
            if line == "READY":
                require(not ready, "duplicate READY")
                ready = True
            elif line == "PASS":
                require(finished is not None and now - finished >= 2000, "premature PASS")
                passed = True
            else:
                match = re.fullmatch(r"SAMPLE (\d+) (lobby|running|popup)", line)
                require(ready and match, "invalid monitor message")
                stamp = int(match[1])
                require((last_sample is None or last_sample < stamp) and requested <= stamp <= now_ms(),
                        "invalid heartbeat")
                last_sample = stamp
                if match[2] == "running":
                    require(sent is not None and stamp >= sent and finished is None,
                            "running outside active task")
                elif match[2] == "popup":
                    require(sent is not None and stamp >= sent, "premature popup")
                    popup = True
        consumed = len(records)
        if code is not None:
            require(final and code == 0 and passed and content.endswith(b"\n") and now - last_sample < 2200,
                    f"watcher exited without approval ({code})")
            return task, consumed
        if passed and not final:
            require(now - last_sample < 2200, "stale round approval")
            return task, consumed
        if last_sample is None:
            require(now - requested < (4500 if number == 1 else 2200), "READY timeout")
        else:
            require(now - last_sample < 2200, "watcher stalled")
            if sent is None:
                # READY may arrive seconds after the original preflight.
                verify(processes(shell), b)
                require(preflight(shell, b, previous) == (baseline, config_id), "preflight changed")
                require(proc.poll() is None and now_ms() - last_sample < 2000, "lost monitor before tap")
                sent = now_ms()
                (folder / "armed").touch(exist_ok=False)
                shell(f"input -d {b.host} tap {round(132 * 1080 / 371)} {round(581 * 1920 / 660)}")
                next_check = sent + 4500
            elif finished is None and now >= next_check:
                task = result(shell, b, baseline)
                next_check = now + 300
                if task is not None:
                    require(popup, "no verified popup")
                    finished = now_ms()
                    done.touch(exist_ok=False)
        time.sleep(.025)


def batch(args, shell, spawn=launch):
    require(1 <= args.rounds <= 10, "expected 1 to 10 rounds")
    b = Binding(args.host, args.game, args.task, args.service, args.client, args.system)
    args.output.mkdir(exist_ok=False)
    verify(processes(shell), b)
    check_install(shell, b, args.physical)
    previous = proc = None
    consumed = 0
    first = args.output / "r01"
    first.mkdir()
    try:
        with (args.output / "watch.log").open("xb") as output:
            proc = spawn(args, b, first / "done", output)
            for number in range(1, args.rounds + 1):
                folder = args.output / f"r{number:02}"
                if number > 1:
                    folder.mkdir()
                previous, consumed = supervise(proc, shell, b, folder, previous, number,
                                               number == args.rounds, consumed)
                (folder / "pass.json").write_text(json.dumps({"task": previous}), encoding="utf8")
    except BindingChanged as exc:
        raise Alarm("STOP UNVERIFIED: " + str(exc)) from exc
    except BaseException:
        # A dead or frozen watcher cannot be trusted to perform its own stop.
        try:
            # Never override an explicit identity conflict with a later snapshot.
            require(proc is None or proc.poll() != EXIT_BINDING_CHANGED, "watcher lost binding")
            stop(shell, b)
            print("batch aborted, client exit verified", file=sys.stderr, flush=True)
        except Exception as exc:
            raise Alarm("STOP UNVERIFIED: " + str(exc)) from exc
        raise
    finally:
        if proc is not None and proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    device_options(parser)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rounds", required=True, type=int)
    parser.add_argument("--run-lobby-probe", action="store_true", required=True)
    args = parser.parse_args()

    def shell(cmd):
        return subprocess.check_output([str(args.adb), "-s", "127.0.0.1:16416", "shell", cmd],
                                       timeout=2).decode("utf8").strip()

    batch(args, shell)


if __name__ == "__main__":
    main()
