"""Offline controller tests. No ADB, emulator, device setup or historical script."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import lobby_batch as batch
from lobby_guard import Alarm, Guard, HOST, LOBBY, PACKAGE, millis
from test_lobby_guard import ACTIVE, B, DATA, DOWN, HIT, TABLE
from watch_lobby import consume, protected


class Device:
    def __init__(self, root):
        self.args = SimpleNamespace(**vars(B), output=root / "batch", rounds=3, physical=1)
        self.taps = self.stops = self.launched = self.kills = 0
        self.now = 1000
        self.alive = True
        self.stuck = False
        self.fault = ""
        self.history = []
        self.record("end", "LaunchCloud", 1)

    def record(self, phase, entry, number):
        data = dict(entry=entry, task_id=number, status=3000, reason="completed")
        self.history.append(f"[Px{B.service}] task {phase}: [cb_detail={json.dumps(data)}]")

    def shell(self, cmd):
        if cmd == "ps -A -o PID,NAME":
            return ACTIVE if self.alive else TABLE
        if cmd == "am force-stop --user 0 " + PACKAGE:
            self.stops += 1
            self.alive = self.stuck
            return ""
        if cmd.startswith("run-as "):
            plan = dict(id=1, tasks=[dict(taskName="LobbyProbe", enabled=True)])
            return json.dumps(dict(config=dict(activeConfigurationId=1, configurations=[plan])))
        if cmd.startswith("tail "):
            return "\n".join(self.history)
        if cmd == "dumpsys input":
            return "offline"
        if cmd == f"input -d {B.host} tap 384 1690":
            self.taps += 1
            self.record("start", "LobbyProbe", self.taps + 1)
            for i, node in enumerate(batch.NODES):
                action = dict(name=node, action="Click" if i in (2, 4) else "DoNothing", success=True)
                self.history.append(f"[Px{B.service}] action [i=0] [result={json.dumps(action)}]")
            self.record("end", "LobbyProbe", self.taps + 1)
            (self.args.output / f"r{self.taps:02}" / "tap").touch()
            return ""
        raise AssertionError(cmd)

    def spawn(self, args, b, done, output):
        self.launched += 1
        return FakeWatcher(self, done, output, self.fault)


class FakeWatcher:
    def __init__(self, device, done, output, fault):
        self.device, self.done, self.output, self.fault = device, done, output, fault
        self.number = 1
        self.start = self.last_poll = self.finished = self.code = None

    def emit(self, message):
        self.output.write(f"{self.number} {message}\n".encode())
        self.output.flush()

    def poll(self):
        d = self.device
        if self.code is not None or self.output.closed or self.last_poll == d.now:
            return self.code
        self.last_poll = d.now
        if not self.done.with_name("request").exists():
            return None
        fault = self.fault if self.number == 2 else ""
        if fault == "no-ready":
            return None
        if fault in ("transition-exit", "binding-changed"):
            self.code = batch.EXIT_BINDING_CHANGED if fault == "binding-changed" else 1
            return self.code
        if fault == "replay":
            self.emit("READY")
            self.output.write(b"1 SAMPLE 1000 lobby\n")
            self.output.flush()
            return None
        if self.start is None:
            self.start = d.now
            self.emit("READY")
        elapsed = d.now - self.start
        if fault == "dead" and elapsed >= 500:
            self.code = 1
        elif fault == "hang" and elapsed >= 500:
            return None
        elif fault == "early-pass" and elapsed >= 500:
            self.emit("PASS")
            self.code = 0
        elif self.done.exists():
            if self.finished is None:
                self.finished = d.now
            if fault == "late-input":
                d.shell("am force-stop --user 0 " + PACKAGE)
                self.code = 1
            elif d.now - self.finished >= 2000:
                if fault != "no-pass":
                    self.emit("PASS")
                if fault or self.number == d.args.rounds:
                    self.code = 1 if fault == "bad-exit" else 0
                else:
                    self.number += 1
                    self.done = d.args.output / f"r{self.number:02}" / "done"
                    self.start = self.finished = None
                return self.code
        if self.code is None:
            page = "lobby"
            if 0 < elapsed < 4500:
                page = "popup" if 1500 <= elapsed < 3500 and fault != "no-popup" else "running"
            if ((fault == "early-running" and elapsed == 0)
                    or (fault == "late-running" and self.finished is not None)):
                page = "running"
            self.emit(f"SAMPLE {d.now} {page}")
        return self.code

    def kill(self):
        self.device.kills += 1
        self.code = -1

    def wait(self, timeout):
        return self.code


class InstallDigestTests(unittest.TestCase):
    def test_reproducible_rebuild_does_not_authorize_device_use(self):
        path = f"/data/app/~~offline/{batch.APP}-test/base.apk"
        expected = "62443281f6e03bb3bc5221f27b1e2a3f7e3f8c12605c9708a60778bd5367c485"
        rebuilt = "9de4c89b389b03be4bea20c99cc858c15858494e515f53615c8b7c6b38ddbb13"
        for digest, error in ((rebuilt, "expected v24"), (expected, "PI mismatch")):
            with self.subTest(digest=digest):
                replies = {"id -u": "2000", "pm path " + batch.APP: "package:" + path,
                           "sha256sum " + path: digest,
                           "sha256sum " + batch.BASE + "/pi/interface.json": "0" * 64}
                with self.assertRaisesRegex(Alarm, error):
                    batch.check_install(replies.__getitem__, B, 1)


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for p in (patch.object(batch, "check_install"), patch.object(batch.Binding, "window")):
            p.start()
            self.addCleanup(p.stop)

    def simulate(self, d):
        def advance(seconds):
            d.now += max(250, round(seconds * 1000))
        with patch.object(batch, "now_ms", lambda: d.now), patch("time.sleep", advance), redirect_stderr(StringIO()):
            batch.batch(d.args, d.shell, d.spawn)

    def test_three_rounds_and_no_reuse(self):
        d = Device(self.root)
        self.simulate(d)
        self.assertEqual((d.launched, d.taps, d.stops), (1, 3, 0))
        self.assertEqual(len(list(d.args.output.glob("*/pass.json"))), 3)
        with self.assertRaises(FileExistsError):
            self.simulate(d)
        self.assertEqual(d.taps, 3)

    def test_recheck_after_monitor_request_before_arming(self):
        for fault, reason in (("task", "unsafe task selection"), ("config", "preflight changed"),
                              ("history", "preflight changed"), ("window", "window changed"),
                              ("client", "client changed"), ("slow", "lost monitor before tap")):
            with self.subTest(fault=fault):
                root = self.root / fault
                root.mkdir()
                d = Device(root)
                folder = d.args.output / "r01"
                original = d.shell

                def changed(cmd):
                    response = original(cmd)
                    if not (folder / "request").exists():
                        return response
                    if cmd.startswith("run-as "):
                        if fault == "task":
                            return response.replace("LobbyProbe", "LaunchCloud")
                        if fault == "config":
                            cfg = json.loads(response)["config"]
                            cfg["activeConfigurationId"] = cfg["configurations"][0]["id"] = 2
                            return json.dumps({"config": cfg})
                        if fault == "slow":
                            d.now += 2000
                    if fault == "history" and cmd.startswith("tail "):
                        return response.replace('"task_id": 1', '"task_id": 2')
                    if fault == "window" and cmd == "dumpsys input":
                        return "changed"
                    if fault == "client" and cmd.startswith("ps "):
                        return ACTIVE.replace(str(B.client), "999")
                    return response

                def check_window(state):
                    if state == "changed":
                        raise Alarm("window changed")

                d.shell = changed
                with patch.object(batch.Binding, "window", side_effect=check_window), \
                        self.assertRaisesRegex(Alarm, reason):
                    self.simulate(d)
                self.assertEqual(d.taps, 0)
                self.assertFalse((folder / "armed").exists())
                self.assertFalse((d.args.output / "r02").exists())
                if fault == "client":
                    self.assertEqual(d.stops, 0)

    def test_task_switch_after_second_request_does_not_repeat_tap(self):
        d = Device(self.root)
        original = d.shell
        second = d.args.output / "r02"

        def switched(cmd):
            response = original(cmd)
            if cmd.startswith("run-as ") and (second / "request").exists():
                return response.replace("LobbyProbe", "LaunchCloud")
            return response

        d.shell = switched
        with self.assertRaisesRegex(Alarm, "unsafe task selection"):
            self.simulate(d)
        self.assertEqual(d.taps, 1)
        self.assertFalse((second / "armed").exists())
        self.assertFalse((d.args.output / "r03").exists())

    def test_abort_before_third(self):
        before_tap = ("no-ready", "transition-exit", "replay", "early-running")
        for fault in (*before_tap, "dead", "hang", "late-input", "no-pass", "early-pass", "bad-exit",
                      "late-running", "no-popup"):
            with self.subTest(fault=fault):
                root = self.root / fault
                root.mkdir()
                d = Device(root)
                d.fault = fault
                with self.assertRaises(Alarm):
                    self.simulate(d)
                self.assertEqual((d.launched, d.taps, d.stops), (1, 1 if fault in before_tap else 2, 1))
                self.assertFalse(d.alive)
                self.assertTrue((d.args.output / "r01/pass.json").exists())
                self.assertFalse((d.args.output / "r02/pass.json").exists())
                self.assertFalse((d.args.output / "r03").exists())
                if fault in ("hang", "no-ready"):
                    self.assertEqual(d.kills, 1)

    def test_watcher_binding_loss_vetoes_controller_stop(self):
        d = Device(self.root)
        d.fault = "binding-changed"
        with self.assertRaisesRegex(Alarm, "STOP UNVERIFIED: watcher lost binding"):
            self.simulate(d)
        self.assertEqual((d.taps, d.stops), (1, 0))

    def test_fallback_never_stops_replacement_client(self):
        for fault in ("no-ready", "transition-exit"):
            with self.subTest(fault=fault):
                root = self.root / fault
                root.mkdir()
                d = Device(root)
                d.fault = fault
                original = d.shell

                def replaced(cmd):
                    if cmd == "ps -A -o PID,NAME" and d.taps:
                        return ACTIVE.replace(str(B.client), "999")
                    return original(cmd)

                d.shell = replaced
                with self.assertRaisesRegex(Alarm, "STOP UNVERIFIED: client changed"):
                    self.simulate(d)
                self.assertEqual((d.taps, d.stops), (1, 0))

    def test_unverified_exit(self):
        d = Device(self.root)
        d.fault, d.stuck = "dead", True
        with self.assertRaisesRegex(Alarm, "STOP UNVERIFIED"):
            self.simulate(d)
        self.assertEqual((d.launched, d.taps, d.stops), (1, 2, 1))

    def test_disconnected_during_second_preflight(self):
        d = Device(self.root)
        original = d.shell
        attempted = []

        def disconnected(cmd):
            if (d.args.output / "r01/pass.json").exists():
                attempted.append(cmd)
                raise ConnectionError("device offline")
            return original(cmd)

        d.shell = disconnected
        with self.assertRaisesRegex(Alarm, "STOP UNVERIFIED: device offline"):
            self.simulate(d)
        self.assertEqual(attempted[-1], "ps -A -o PID,NAME")
        self.assertNotIn("am force-stop --user 0 " + PACKAGE, attempted)
        self.assertEqual((d.launched, d.taps, d.kills), (1, 1, 1))
        self.assertFalse((d.args.output / "r02/armed").exists())
        self.assertFalse((d.args.output / "r03").exists())

    def test_controller_failure_does_not_retry_input(self):
        d = Device(self.root)
        original = d.shell

        def timeout(cmd):
            value = original(cmd)
            if cmd.startswith("input ") and d.taps == 2:
                raise subprocess.TimeoutExpired("simulated tap", 2)
            return value

        d.shell = timeout
        with self.assertRaises(subprocess.TimeoutExpired):
            self.simulate(d)
        self.assertEqual((d.launched, d.taps, d.stops, d.kills), (1, 2, 1, 1))
        self.assertFalse((d.args.output / "r03").exists())

    @unittest.skipUnless(DATA.is_dir(), "local evidence absent")
    def test_original_framework_results(self):
        baseline = 200000001
        for n in range(1, 11):
            log = (DATA / f"r{n:02}.maa").read_text(encoding="utf8")
            task = batch.result(lambda cmd: log, B, baseline)
            self.assertEqual(task, baseline + 1)
            baseline = task

    @unittest.skipUnless(DATA.is_dir(), "local evidence absent")
    def test_real_child_and_incident(self):
        self.child_replay("original")

    @unittest.skipUnless(DATA.is_dir(), "local evidence absent")
    def test_real_child_extra_input_at_handoff(self):
        self.child_replay("handoff")

    def child_replay(self, mode):
        d = Device(self.root)
        # Keep the actual task and action records, including framework success.
        log = (DATA / "r10.maa").read_text(encoding="utf8")
        first = (DATA / "r01.maa").read_text(encoding="utf8")
        start = first.rindex("task start: [cb_detail=")
        d.history = first[:first.rindex("\n", 0, start)].splitlines()
        def spawn(args, b, done, output):
            d.launched += 1
            return subprocess.Popen([sys.executable, "-B", str(Path(__file__).resolve()), "--incident",
                                     str(done), mode], stdout=output, stderr=subprocess.DEVNULL)

        def shell(cmd):
            if cmd.startswith("tail ") and d.taps:
                return first if mode == "handoff" else log
            if cmd == "ps -A -o PID,NAME" and (d.args.output / "r01/stopped").exists():
                d.alive = False
            return d.shell(cmd)

        with self.assertRaisesRegex(Alarm, "watcher exited"), redirect_stderr(StringIO()):
            batch.batch(d.args, shell, spawn)
        self.assertEqual((d.launched, d.taps, d.stops), (1, 1, 0))
        self.assertTrue((d.args.output / "r01/stop-command").exists())
        reason = (d.args.output / "r01/stopped").read_text()
        if mode == "handoff":
            self.assertEqual(reason, "input during round transition")
            self.assertTrue((d.args.output / "r01/pass.json").exists())
            self.assertTrue((d.args.output / "r02/request").exists())
            self.assertFalse((d.args.output / "r02/armed").exists())
            self.assertFalse((d.args.output / "r03").exists())
        else:
            self.assertEqual(reason, "extra system interaction")
            self.assertFalse((d.args.output / "r02").exists())


class TransitionTests(unittest.TestCase):
    """Run the real watchdog loop against one ordered stream across two rounds."""

    def exercise(self, root, fault):
        device = Device(root)
        first = root / "r01"
        second = root / "r02"
        first.mkdir(parents=True)
        (first / "request").touch()
        host_hit = HIT.replace(LOBBY, HOST).replace("Dispatcher49", "Dispatcher47")

        def sample(ms, state="lobby"):
            device.now = ms
            return "line", f"HuanGuard: test-{ms}-{state}"

        def task(folder, base):
            (folder / "armed").touch()
            yield "line", host_hit
            yield sample(base + 50, "running")
            for x, y in ((1106, 554), (1400, 198)):
                yield "line", HIT
                yield "line", DOWN
                yield "line", (f"12-23 21:06:00.160 61968 1 I MaaFw : DriverClass: touchUp tap "
                               f"contact=0 at=({x},{y}) display=49")
                yield "line", DOWN.replace("down", "up")
            (folder / "done").touch()
            for delta in (500, 1500, 2500):
                yield sample(base + delta)

        def packets():
            yield sample(1000)
            yield from task(first, 1000)
            # The first PASS has been emitted. No controller request exists yet.
            if fault == "stalled":
                device.now += 2001
                yield "line", "idle"
            elif fault == "disconnect":
                yield "error", ConnectionError("device offline")
            elif fault == "eof":
                yield "error", Alarm("logcat EOF")
            elif fault == "rollback":
                yield sample(3499)
            elif fault == "running":
                yield sample(3750, "running")
            elif fault:
                yield "line", {"host": host_hit, "game": HIT, "service": DOWN}[fault]
            second.mkdir()
            yield sample(4000)
            (second / "request").touch()
            yield sample(4250)
            yield sample(4500)
            yield from task(second, 4500)

        stream = packets()
        events = SimpleNamespace(get=lambda timeout: next(stream))
        output = StringIO()
        with patch("watch_lobby.now_ms", lambda: device.now), redirect_stdout(output), redirect_stderr(StringIO()):
            def watch():
                consume(events, Guard(B), "test", first / "done", report=True, rounds=2)

            if fault:
                pattern = {"stalled": "heartbeat expired", "disconnect": "device offline", "running": "unsafe start",
                           "eof": "logcat EOF", "rollback": "non-monotonic"}.get(fault, "input during round transition")
                with self.assertRaisesRegex((Alarm, ConnectionError), pattern):
                    protected(device.shell, B, watch)
                self.assertEqual(device.stops, 1)
                self.assertFalse(device.alive)
                self.assertFalse(second.exists())
                self.assertNotIn("2 READY", output.getvalue())
            else:
                protected(device.shell, B, watch)
                self.assertEqual(device.stops, 0)
                self.assertIn("2 READY\n2 SAMPLE 4500 lobby", output.getvalue())
                self.assertTrue(output.getvalue().endswith("2 PASS\n"))
            self.assertEqual(output.getvalue().count("1 PASS"), 1)

    def test_uninterrupted_stream(self):
        with TemporaryDirectory() as root:
            self.exercise(Path(root), None)

    def test_faults_between_pass_and_request(self):
        for fault in ("host", "game", "service", "disconnect", "eof", "rollback", "stalled", "running"):
            with self.subTest(fault=fault), TemporaryDirectory() as root:
                self.exercise(Path(root), fault)


def incident_child(done, mode):
    folder = done.parent
    lines = []
    for name in ("interactions.log", "trace61968.log"):
        lines.extend((DATA / name).read_text(encoding="utf8").splitlines())
    stream = iter(sorted(filter(None, lines), key=millis))
    started = time.monotonic()

    class Events:
        pending = None

        def get(self, timeout):
            if (folder / "tap").exists():
                if self.pending is None:
                    line = next(stream)
                    if mode == "original" or not line.startswith("12-23 21:06:01.371"):
                        return "line", line
                    # Deliberately move the recorded third interaction into the handoff.
                    self.pending = line
                    time.sleep(.05)
                    return "line", f"HuanGuard: offline-{batch.now_ms()}-popup"
                if (folder.parent / "r02/request").exists():
                    return "line", self.pending
            if time.monotonic() - started > 15:
                raise Alarm("no simulated tap")
            time.sleep(.05)
            return "line", f"HuanGuard: offline-{batch.now_ms()}-lobby"

    def shell(cmd):
        if cmd == "am force-stop --user 0 " + PACKAGE:
            (folder / "stop-command").touch()
            return ""
        if cmd == "ps -A -o PID,NAME":
            return TABLE if (folder / "stop-command").exists() else ACTIVE
        raise AssertionError(cmd)

    try:
        protected(shell, B, lambda: consume(Events(), Guard(B), "offline", done, report=True, rounds=3))
    except Alarm as exc:
        (folder / "stopped").write_text(str(exc))
        sys.exit(1)


if __name__ == "__main__" and sys.argv[1:2] == ["--incident"]:
    incident_child(Path(sys.argv[2]), sys.argv[3])
