"""No device commands. The optional integration tests consume local 0B22 evidence."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import unittest
from unittest.mock import Mock, patch

from PIL import Image

from lobby_guard import Alarm, Binding, Guard, HOST, LOBBY, PACKAGE, millis, page, replay
from watch_lobby import consume, processes, protected, verify

B = Binding(47, 49, 190, 61968, 62228, 16622)
HIT = f"12-23 21:06:00.156 16622 1 I input_interaction: Interaction with: abc {LOBBY}, PointerEventDispatcher49,"
DOWN = "12-23 21:06:00.157 61968 1 I MaaFw : ProbeInput task down display=49 allowed=true ok=true"
TABLE = f"PID NAME\n16622 system_server\n61968 {HOST.split('/')[0]}:shizuku_service\n"
ACTIVE = TABLE + f"62228 {PACKAGE}\n"
DATA = Path(__file__).resolve().parents[3] / ".build/0B22"


class WindowTests(unittest.TestCase):
    header = f"""FocusedDisplayId: {B.host}
FocusedApplications:
FocusedWindows:
  displayId={B.host}, name='abc {HOST}'
  displayId={B.game}, name='def {LOBBY}'
FocusRequests:
"""
    display = f"Display: {B.game}\n  Windows:\n"
    lobby = (f"    1: name=def {LOBBY}, id=10, displayId={B.game}, inputConfig=0x0, "
             f"applicationInfo.name=ActivityRecord{{123 u0 {LOBBY} t{B.task}}}, ownerPid={B.client},\n")
    child = lobby.replace("1: name=def", "2: name=abc1").replace("id=10", "id=11")

    def test_same_owner_popup_and_inert_system_window(self):
        pointer = (f"    0: name=aaa PointerLocation - display {B.game}, id=9, displayId={B.game}, "
                   f"inputConfig=NO_INPUT_CHANNEL | NOT_FOCUSABLE, applicationInfo.name=, ownerPid={B.system},\n")
        B.window(self.header + self.display + pointer + self.lobby + self.child)
        with self.assertRaises(Alarm):
            B.window(self.header + self.display + pointer.replace("NO_INPUT_CHANNEL", "0x0") + self.lobby)
        with self.assertRaises(Alarm):
            B.window(self.header + self.display + pointer.replace("aaa", "def") + self.lobby)

    def test_reject_conflicts_in_either_order(self):
        for bad in (self.child.replace(f"t{B.task}}}", "t999}"),
                    self.child.replace(f"ownerPid={B.client}", "ownerPid=999"),
                    self.child.replace("ownerPid=", "ownerPid=999, ownerPid="),
                    self.child.replace(LOBBY, "other/.Overlay"), self.lobby):
            for rows in (bad + self.lobby, self.lobby + bad):
                with self.subTest(rows=rows), self.assertRaises(Alarm):
                    B.window(self.header + self.display + rows)

    def test_history_and_unfocused_windows_cannot_prove_ownership(self):
        for rows in (self.lobby, self.lobby + self.display + self.child,
                     self.display + self.lobby + self.display + self.lobby,
                     self.display + self.child + "Display: 9\n  Windows:\n" + self.lobby):
            with self.subTest(rows=rows), self.assertRaises(Alarm):
                B.window(self.header + rows)


class GuardTests(unittest.TestCase):
    def test_watch_rejects_running_outside_task(self):
        for finished in (False, True):
            guard = Guard(B)
            done = Mock(exists=lambda: guard.ups == 2)

            def packets():
                yield "line", "HuanGuard: test-0-lobby"
                if finished:
                    guard.host_hit = True
                    guard.hits = guard.downs = [1, 2]
                    guard.taps = guard.ups = 2
                    yield "line", "HuanGuard: test-0-lobby"
                yield "line", "HuanGuard: test-0-running"

            with self.subTest(finished=finished), patch("watch_lobby.now_ms", return_value=0), \
                    redirect_stdout(StringIO()), self.assertRaisesRegex(Alarm, "outside active"):
                consume(Mock(get=Mock(side_effect=packets())), guard, "test", done)

    def test_running_needs_lobby_and_stop_button(self):
        lobby = Image.new("RGB", (371, 660), "white")
        popup = Image.new("RGB", lobby.size, "black")
        frame = lobby.copy()
        button = (16, 558, 243, 601)
        frame.paste(popup.crop(button), button)
        self.assertEqual(page(frame, lobby, popup), "running")
        frame.paste("gray", button)
        with self.assertRaises(Alarm):
            page(frame, lobby, popup)

    def test_silent_monitor(self):
        events = Mock()
        events.get.return_value = ("line", "irrelevant")
        with patch("watch_lobby.now_ms", side_effect=[0, 0, 0, 2000]), self.assertRaisesRegex(
                Alarm, "heartbeat expired"):
            consume(events, Guard(B), "test", Mock(exists=lambda: False))

    def test_both_arrival_orders(self):
        for events in ((DOWN, HIT), (HIT, DOWN)):
            guard = Guard(B)
            guard.feed(events[0], 0)
            guard.feed(events[1], 10)
            guard.tick(151)
            with self.assertRaisesRegex(Alarm, "missing up"):
                guard.tick(510)

    def test_unpaired_and_mismatched(self):
        for event in (HIT, DOWN):
            g = Guard(B)
            g.feed(event, 0)
            with self.assertRaisesRegex(Alarm, "unpaired"):
                g.tick(150)
        g = Guard(B)
        g.feed(HIT, 0)
        with self.assertRaisesRegex(Alarm, "timestamp"):
            g.feed(DOWN.replace(".157", ".196"), 1)

    def test_invalid_inputs(self):
        for line in (DOWN.replace("task", "preview"), DOWN.replace("61968", "123"),
                     HIT.replace("49", "48"), DOWN.replace("down", "up"),
                     "wm_create_activity: CloudGameActivity", DOWN.replace("ok=true", "ok=false")):
            with self.subTest(line=line), self.assertRaises(Alarm):
                Guard(B).feed(line, 0)

    def test_extra_after_completion(self):
        g = Guard(B)
        for x, y in ((1106, 554), (1400, 198)):
            g.feed(HIT, 1)
            g.feed(DOWN, 2)
            g.feed(f"12-23 21:06:00.160 61968 1 I MaaFw : DriverClass: touchUp tap contact=0 at=({x},{y}) display=49", 3)
            g.feed(DOWN.replace("down", "up"), 4)
        g.complete()
        with self.assertRaisesRegex(Alarm, "extra system"):
            g.feed(HIT, 1000)

    def test_stop_and_verify(self):
        for error in (Alarm("logcat EOF"), TimeoutError(), KeyboardInterrupt()):
            commands = []

            def fake(cmd):
                commands.append(cmd)
                return ACTIVE if len(commands) <= 2 else TABLE

            with redirect_stderr(StringIO()), self.assertRaises(type(error)):
                protected(fake, B, lambda: self.fail_monitor(error))
            self.assertEqual(commands, ["ps -A -o PID,NAME", "ps -A -o PID,NAME",
                                        "am force-stop --user 0 " + PACKAGE, "ps -A -o PID,NAME"])

    @staticmethod
    def fail_monitor(error):
        raise error

    def test_unverified_stop(self):
        for after in (ACTIVE, TABLE + f"123 {PACKAGE}:child\n", ""):
            results = iter([ACTIVE, ACTIVE, ""] + [after] * 5)
            with patch("watch_lobby.time.sleep"), self.assertRaisesRegex(Alarm, "STOP UNVERIFIED"):
                protected(lambda cmd: next(results), B, lambda: self.fail_monitor(Alarm("lost")))

    def test_stop_timeout_still_checks_processes(self):
        shell = Mock(side_effect=[ACTIVE, ACTIVE, subprocess.TimeoutExpired("stop", 2), TABLE])
        with redirect_stderr(StringIO()) as log, self.assertRaisesRegex(Alarm, "lost"):
            protected(shell, B, lambda: self.fail_monitor(Alarm("lost")))
        self.assertEqual(shell.call_count, 4)
        self.assertIn("client exit verified", log.getvalue())

    def test_changed_sample_cannot_be_reauthorized(self):
        shell = Mock(side_effect=[ACTIVE, ACTIVE.replace(str(B.system), "999"), ACTIVE])
        with self.assertRaisesRegex(Alarm, "system changed"):
            protected(shell, B, lambda: verify(processes(shell), B))
        self.assertEqual([c.args[0] for c in shell.call_args_list], ["ps -A -o PID,NAME"] * 2)

    def test_stop_requires_fresh_unambiguous_binding(self):
        for snapshot in (ACTIVE.replace(str(B.system), "999"), ACTIVE.replace(str(B.service), "999"),
                         ACTIVE.replace(str(B.client), "999"), ACTIVE + f"999 {PACKAGE}\n",
                         TABLE + f"999 {PACKAGE}:child\n", ACTIVE + f"{B.client} other\n",
                         TABLE + "999 system_server\n", "", ConnectionError("offline"), TABLE):
            with self.subTest(snapshot=snapshot), redirect_stderr(StringIO()):
                shell = Mock(side_effect=[ACTIVE, snapshot])
                with self.assertRaises(Alarm) as caught:
                    protected(shell, B, lambda: self.fail_monitor(Alarm("lost")))
                self.assertEqual(str(caught.exception) == "lost", snapshot == TABLE)
                self.assertEqual([c.args[0] for c in shell.call_args_list], ["ps -A -o PID,NAME"] * 2)

    def test_wrong_lease_no_stop(self):
        calls = []
        with self.assertRaisesRegex(Alarm, "client changed"):
            protected(lambda cmd: calls.append(cmd) or TABLE, B, self.fail)
        self.assertEqual(len(calls), 1)


@unittest.skipUnless(DATA.is_dir(), "local incident evidence absent")
class IncidentTests(unittest.TestCase):
    def test_composite_running_previews(self):
        def image(path):
            with Image.open(DATA / path) as im:
                return im.convert("RGB")

        lobby = image("configured.png")
        popup = image("../0B21/popupLive.png")
        controls = (0, 175, 371, 660)
        for n in range(1, 11):
            name = f"r{n:02}"
            for suffix in ("Before", "After"):
                frame = image(name + suffix + ".png")
                frame.paste(image(name + "Popup.png").crop(controls), controls)
                if n == 10 and suffix == "After":
                    with self.assertRaises(Alarm):
                        page(frame, lobby, popup)
                else:
                    self.assertEqual(page(frame, lobby, popup), "running")

    def test_completion_grace(self):
        lines = []
        for name in ("interactions.log", "trace61968.log"):
            lines.extend((DATA / name).read_text(encoding="utf8").splitlines())
        hits = sorted(filter(None, lines), key=millis)
        extra_hit, = [line for line in hits if line.startswith("12-23 21:06:01.371")]
        for extra in (False, True):
            guard = Guard(B)
            done = Mock(exists=lambda: guard.ups == 2)
            stream = [(0, "HuanGuard: test-0-lobby")]
            stream.extend((10, line) for line in hits if millis(line) < millis(extra_hit))
            stream.append((1000, "HuanGuard: test-1000-lobby"))
            if extra:
                stream.append((1500, extra_hit))
            stream.append((2010, "HuanGuard: test-2010-lobby"))

            with patch("watch_lobby.now_ms", return_value=0) as clock, redirect_stdout(
                    StringIO()), redirect_stderr(StringIO()):
                def get(timeout):
                    clock.return_value, data = stream.pop(0)
                    return "line", data

                if extra:
                    with self.assertRaisesRegex(Alarm, "extra system"):
                        consume(Mock(get=get), guard, "test", done)
                else:
                    consume(Mock(get=get), guard, "test", done)
                    self.assertEqual(stream, [])

    def test_all_rounds(self):
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual([replay(DATA, n) for n in range(1, 11)], [True] * 9 + [False])
        self.assertIn("r10 REJECT 12-23 21:06:01.371 extra system interaction", output.getvalue())

    def test_independent_fallbacks(self):
        with self.assertRaisesRegex(Alarm, "loading"):
            page(*(Image.open(DATA / p).convert("RGB")
                   for p in ("r10After.png", "configured.png", "../0B21/popupLive.png")))
        with self.assertRaises(RuntimeError):
            B.window((DATA / "safety.state").read_text(encoding="utf8"))
        state = (DATA / "r10Start.state").read_text(encoding="utf8")
        B.window(state)
        row, = [line for line in state.splitlines() if f"displayId={B.game}," in line
                and f"ownerPid={B.client}," in line and LOBBY in line]
        conflict = row.replace(f"ownerPid={B.client},", "ownerPid=999,").replace("t190}", "t999}")
        with self.assertRaises(Alarm):
            B.window(state.replace(row, conflict + "\n" + row))
        for bad in (state.replace("t190}", "t191}"), state.replace("FocusedDisplayId: 47", "FocusedDisplayId: 49")):
            with self.assertRaises(RuntimeError):
                B.window(bad)

    def test_real_trace_through_stop(self):
        commands = []

        def fake(cmd):
            commands.append(cmd)
            return ACTIVE if len(commands) <= 2 else TABLE

        def incident():
            g = Guard(B)
            lines = []
            for name in ("interactions.log", "trace61968.log"):
                lines.extend((DATA / name).read_text(encoding="utf8").splitlines())
            for line in sorted(filter(None, lines), key=millis):
                g.feed(line, millis(line))

        with redirect_stderr(StringIO()), self.assertRaisesRegex(Alarm, "extra system"):
            protected(fake, B, incident)
        self.assertEqual(commands[1:], ["ps -A -o PID,NAME", "am force-stop --user 0 " + PACKAGE,
                                        "ps -A -o PID,NAME"])
