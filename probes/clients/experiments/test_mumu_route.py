"""Run with python -m unittest discover -s probes/clients/experiments."""
import unittest
from unittest.mock import patch

import mumu_route as route

DISPLAYS = '''mBaseDisplayInfo=DisplayInfo{"MaaFwVirtualDisplay", displayId 27,
mBaseDisplayInfo=DisplayInfo{"mumuscreen028", displayId 29,'''
STATE = f"""FocusedDisplayId: 29
  FocusedApplications:
    displayId=29, name='ActivityRecord{{123 u0 com.android.settings/.Settings t172}}'
  FocusedWindows:
    displayId=29, name='abc com.android.settings/com.android.settings.Settings'
    displayId=27, name='def {route.PLAYER}'
  FocusRequests:
    displayId=27, name='def {route.PLAYER}'
"""


class RouteTest(unittest.TestCase):
    def setUp(self):
        self.state = STATE
        self.after = STATE
        self.displays = DISPLAYS
        self.processes = ""
        self.commands = []

        def fake(command):
            if command == "dumpsys display":
                return self.displays
            if command == "ps -A":
                return self.processes
            if command == "dumpsys input":
                return self.state
            self.commands.append(command)
            if command.startswith("am start"):
                self.state = self.after
                return "Status: ok"

        for mock in (patch.object(route, "shell", fake), patch("time.sleep")):
            mock.start()
            self.addCleanup(mock.stop)

    def test_reuse(self):
        self.assertEqual(route.show("settings"), 29)
        self.assertEqual(self.commands, ["am start -W --display 29 -a android.settings.SETTINGS"])

    def test_missing_task(self):
        self.state = STATE.replace("t172", "gone")
        with self.assertRaises(RuntimeError):
            route.show("settings")
        self.assertEqual(self.commands, [])

    def test_no_default_display_for_reuse(self):
        self.displays = DISPLAYS.replace("29,", "0,")
        self.state = STATE.replace("29", "0")
        with self.assertRaises(RuntimeError):
            route.show("settings")
        self.assertEqual(self.commands, [])

    def test_prime_on_idle_mumu(self):
        self.displays = DISPLAYS.replace("MaaFwVirtualDisplay", "internal").replace("27,", "0,")
        self.after = STATE.replace(f"displayId=27, name='def {route.PLAYER}'", "")
        self.processes = "u0_a42 40801 com.pwrd.cloud.yh.laohu"
        with self.assertRaises(RuntimeError):
            route.show("settings", prime=True)
        self.assertEqual(self.commands, [])
        self.processes = ""
        self.assertEqual(route.show("settings", prime=True), 29)
        self.assertEqual(self.commands, ["am start -W --display 0 -a android.settings.SETTINGS"])

    def test_no_prime_during_session(self):
        with self.assertRaises(RuntimeError):
            route.show("input", prime=True)
        self.assertEqual(self.commands, [])

    def test_after_launch(self):
        for state in (STATE.replace("t172", "t173"), STATE.replace(route.PLAYER, "com.android.settings/.Settings")):
            self.state, self.after = STATE, state
            with self.assertRaises(RuntimeError):
                route.show("settings")
        self.assertEqual(len(self.commands), 2)

    def test_no_misdirected_tap(self):
        for state in (STATE.replace("def " + route.PLAYER, "def com.android.settings/.Settings", 1),
                      STATE.replace("displayId=27", "displayId=28", 1),
                      STATE.replace("FocusedDisplayId: 29", "FocusedDisplayId: 27"),
                      STATE.replace(route.PLAYER, route.LOBBY)):
            self.state = state
            with self.assertRaises(RuntimeError):
                route.tap_game(27, route.PLAYER, 1280, 493)
        self.assertEqual(self.commands, [])

    def test_invalid_focus_never_taps_or_launches(self):
        for invalid in (
            STATE.split("FocusRequests:")[0],
            STATE.replace("FocusedApplications:", "FocusedDisplayId: 27\n  FocusedApplications:"),
            STATE + "FocusedDisplayId: 27\n",
            STATE.replace("Id: 29", "Id: -1"),
            STATE.replace("Id: 29", "Id: 29oops"),
            STATE.replace("Id: 29", "Id: 30"),
            STATE.replace("FocusedWindows:", "FocusedWindows:\n  FocusedWindows:"),
            STATE.replace("FocusedWindows:", "FocusedWindows:\n    displayId=27, name='overlay'"),
            STATE.replace("FocusedWindows:", "FocusedWindows:\n    displayId=27, broken"),
            STATE.replace("FocusedWindows:", "FocusedWindows:\n    displayId=29, name='abc other/.Main'"),
            STATE.replace(route.PLAYER + "'", route.PLAYER, 1),
            "FocusRequests:\n" + STATE.split("FocusRequests:")[0],
        ):
            with self.subTest(snapshot=invalid):
                self.state = invalid
                with self.assertRaises(RuntimeError):
                    route.tap_game(27, route.PLAYER, 1280, 493)
                with self.assertRaises(RuntimeError):
                    route.show("settings")
                self.assertEqual(self.commands, [])

    def test_lobby_desktop_and_request_history(self):
        self.state = STATE.replace("Id: 29", "Id: 0").replace(
            "displayId=29, name='abc com.android.settings/com.android.settings.Settings'",
            "displayId=0, name='abc launcher/.Home'"
        ).replace(route.PLAYER, route.LOBBY, 1).replace("\n", "\r\n")
        route.tap_game(27, route.LOBBY, 100, 200)
        self.assertEqual(self.commands, ["input -d 27 tap 100 200"])

    def test_screen_replaced(self):
        for screens in ("", DISPLAYS.replace("27,", "34,")):
            self.displays = screens
            with self.assertRaises(RuntimeError):
                route.tap_game(27, route.PLAYER, 1280, 493)
        self.assertEqual(self.commands, [])

    def test_player_tap(self):
        route.tap_game(27, route.PLAYER, 1280, 493)
        self.assertEqual(self.commands, ["input -d 27 tap 1280 493"])
