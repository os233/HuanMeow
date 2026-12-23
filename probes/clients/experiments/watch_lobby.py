"""MuMu 1 watchdog. Requires separate device authorization.

Standalone mode watches one LobbyProbe. In batch mode lobby_batch owns the
round markers and consumes numbered reports from the same process until the
final PASS. Never launches a task.
"""
import argparse
import io
from pathlib import Path
import queue
import secrets
import subprocess
import sys
import threading
import time

from PIL import Image

from lobby_guard import Alarm, Binding, Guard, HOST, PACKAGE, page, require

EXIT_BINDING_CHANGED = 42


def processes(shell):
    lines = shell("ps -A -o PID,NAME").splitlines()
    require(lines and lines[0].split() == ["PID", "NAME"], "invalid process list")
    table = {}
    for line in lines[1:]:
        if line.strip():
            pid, name = line.split(maxsplit=1)
            pid = int(pid)
            require(pid > 0 and pid not in table, "invalid process id")
            table[pid] = name.strip()
    require("system_server" in table.values(), "incomplete process list")
    return table


class BindingChanged(Alarm):
    """A later matching snapshot cannot renew a lost process binding."""


def verify_process(table, pid, name, label):
    if [key for key, value in table.items() if value == name] != [pid]:
        raise BindingChanged(label + " changed")


def verify(table, b):
    verify_process(table, b.system, "system_server", "system")
    verify_process(table, b.service, HOST.split("/")[0] + ":shizuku_service", "service")
    verify_process(table, b.client, PACKAGE, "client")


def client_exited(table, binding):
    verify_process(table, binding.system, "system_server", "system")
    return not any(name.split(":")[0] == PACKAGE for name in table.values())


def stop(shell, binding):
    # A watcher may already have stopped the client, or the endpoint may
    # have changed. Never authorize a package-wide stop from the initial ps.
    table = processes(shell)
    if client_exited(table, binding):
        return
    verify(table, binding)
    failure = None
    try:
        shell("am force-stop --user 0 " + PACKAGE)
    except subprocess.SubprocessError as exc:
        # A timed-out host command may already have reached Android.
        failure = exc
    for _ in range(5):
        if client_exited(processes(shell), binding):
            if failure:
                print("force-stop command failed:", failure, file=sys.stderr, flush=True)
            return
        time.sleep(.1)
    raise Alarm("client still running") from failure


def protected(shell, binding, monitor):
    verify(processes(shell), binding)
    try:
        monitor()
    except BindingChanged:
        raise
    except BaseException:
        try:
            stop(shell, binding)
        except BindingChanged:
            raise
        except Exception as exc:
            raise Alarm("STOP UNVERIFIED: " + str(exc)) from exc
        print("client exit verified", file=sys.stderr, flush=True)
        raise


def now_ms():
    return time.monotonic_ns() // 1_000_000


def consume(events, guard, nonce, done_file, *, report=False, rounds=None):
    start = heartbeat = now_ms()
    last_stamp = None
    number = 1
    requested = None

    def emit(message):
        print(f"{number} {message}" if rounds else message, flush=True)

    ready = False
    done = None
    while True:
        now = now_ms()
        guard.tick(now)
        require(now - start < 20000, "round timeout")
        require(now - heartbeat < 2000, "monitor heartbeat expired")
        if rounds and requested is None and done_file.with_name("request").exists():
            requested = now
        if done is None and done_file.exists():
            require(ready, "premature completion")
            guard.complete()
            done = now
        try:
            kind, data = events.get(timeout=.02)
        except queue.Empty:
            continue
        if kind == "error":
            raise data
        require("dropped" not in data.lower() and "unexpected eof" not in data.lower(),
                "log stream loss")
        if "HuanGuard" in data and nonce + "-" in data:
            ts, state = data.split(nonce + "-", 1)[1].split("-")
            if rounds:
                require(last_stamp is None or int(ts) > last_stamp,
                        "non-monotonic sample")
            heartbeat = last_stamp = int(ts)
            require(0 <= now_ms() - heartbeat < 2000, "stale sample")
            if not ready:
                require(state == "lobby" and not guard.host_hit and not guard.hits
                        and not guard.downs, "unsafe start")
                if rounds and (requested is None or heartbeat < requested):
                    continue
                ready = True
                emit("READY")
            elif state == "running":
                require(guard.host_hit and done is None, "running outside active task")
            elif done is not None and heartbeat >= done + 2000:
                require(state == "lobby", "not back in lobby")
                if report:
                    require(guard.host_hit, "missing host start interaction")
                guard.complete()
                if not rounds:
                    return
                emit("PASS")
                if number == rounds:
                    return
                # Keep the same log reader, queue, nonce and heartbeat deadline.
                # Only the next task's input allowance starts over.
                number += 1
                done_file = done_file.parent.parent / f"r{number:02}" / "done"
                guard = Guard(guard.binding)
                start = now_ms()
                ready = False
                done = requested = None
                continue
            if report:
                emit(f"SAMPLE {heartbeat} {state}")
        else:
            guard.feed(data, now_ms())
            if report:
                if not ready and (guard.host_hit or guard.hits or guard.downs):
                    raise Alarm("input during round transition")
                if guard.host_hit:
                    require(done_file.with_name("armed").is_file(), "host input before controller armed")
                elif guard.hits or guard.downs:
                    raise Alarm("game input before host start")
            if any(tag in data for tag in ("input_interaction:", "ProbeInput ", "DriverClass: touchUp",
                                           "CloudGameActivity")):
                # Android's threadtime pid here is the logger, not necessarily the injector.
                print(data[:18], "player" if "CloudGameActivity" in data else
                      "interaction" if "input_interaction:" in data else "service input",
                      file=sys.stderr, flush=True)


def monitor(args, binding, adb, shell, lobby, popup):
    guard = Guard(binding)
    events = queue.Queue()
    closed = threading.Event()
    nonce = secrets.token_hex(12)
    proc = subprocess.Popen(
        [*adb, "logcat", "-b", "events", "-b", "main", "-v", "threadtime", "-T", "1",
         "input_interaction:I", "MaaFw:I", "wm_create_activity:I", "wm_resume_activity:I",
         "input_focus:I", "HuanGuard:I", "*:S"],
        stdout=subprocess.PIPE, text=True, encoding="utf8")

    def reader():
        for line in proc.stdout:
            events.put(("line", line.strip()))
        raise Alarm("logcat EOF")

    def samples():
        while not closed.is_set():
            started = now_ms()
            verify(processes(shell), binding)
            binding.window(shell("dumpsys input"))
            png = subprocess.check_output(
                [*adb, "exec-out", "screencap", "-p", "-d", str(args.physical)], timeout=2)
            image = Image.open(io.BytesIO(png)).convert("RGB")
            require(image.size == (1080, 1920), "wrong host capture")
            image.thumbnail((900, 660))
            state = page(image, lobby, popup)
            # Acknowledgement traverses the same logcat pipe as the inputs.
            shell(f"log -p i -t HuanGuard {nonce}-{started}-{state}")
            closed.wait(.15)

    def worker(fn):
        try:
            fn()
        except Exception as exc:
            events.put(("error", exc))

    try:
        for fn in (reader, samples):
            threading.Thread(target=worker, args=(fn,), daemon=True).start()
        consume(events, guard, nonce, args.done, report=args.report, rounds=args.rounds)
    finally:
        closed.set()
        proc.terminate()
        proc.wait(timeout=1)


def device_options(parser):
    parser.add_argument("--adb", required=True, type=Path)
    parser.add_argument("--lobby", required=True, type=Path)
    parser.add_argument("--popup", required=True, type=Path)
    for field in ("host", "game", "task", "service", "client", "system", "physical"):
        parser.add_argument("--" + field, type=int, required=True)
    parser.add_argument("--arm-force-stop", action="store_true", required=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    device_options(parser)
    parser.add_argument("--done", required=True, type=Path)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--rounds", type=int, choices=range(1, 11))
    args = parser.parse_args()
    if args.rounds:
        require(args.report and args.done.parent.name == "r01" and args.done.name == "done",
                "expected batch report and first round path")
    require(not args.done.exists() and args.done.parent.is_dir(), "need fresh completion path")
    binding = Binding(args.host, args.game, args.task, args.service, args.client, args.system)
    lobby = Image.open(args.lobby).convert("RGB")
    popup = Image.open(args.popup).convert("RGB")
    adb = [str(args.adb), "-s", "127.0.0.1:16416"]

    def shell(cmd):
        return subprocess.check_output([*adb, "shell", cmd], timeout=2).decode("utf8")

    protected(shell, binding, lambda: monitor(args, binding, adb, shell, lobby, popup))
    if not args.rounds:
        print("PASS")


if __name__ == "__main__":
    try:
        main()
    except BindingChanged as exc:
        print("STOP UNVERIFIED:", exc, file=sys.stderr)
        sys.exit(EXIT_BINDING_CHANGED)
