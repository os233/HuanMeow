"""Offline contracts for the MuMu lobby probe. Never contacts a device."""
import json
import unittest
from pathlib import Path


class LobbyProbeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[1]
        cls.nodes = json.loads((root / "resource/pipeline/lobby.json").read_text(encoding="utf-8"))
        tasks = json.loads((root / "interface.json").read_text(encoding="utf-8"))["task"]
        cls.task, = [t for t in tasks if t["entry"] == "LobbyProbe"]

    def test_all_conditions_use_named_recognitions(self):
        # Bare type/param objects inside all_of became DirectHit on MaaFramework 6.0.0.
        for name, node in self.nodes.items():
            if name == "LobbyProbe":
                continue
            rule = node["recognition"]
            if rule["type"] == "And":
                children = rule["param"]["all_of"]
                self.assertTrue(children, name)
                for child in children:
                    self.assertIsInstance(child, str, name)
                    self.assertIn(child, self.nodes)
            else:
                self.assertEqual(rule["type"], "ColorMatch", name)
                x, y, w, h = rule["param"]["roi"]
                self.assertTrue(0 <= x < x + w <= 1280 and 0 <= y < y + h <= 720, name)
                self.assertTrue(0 < rule["param"]["count"] <= w * h, name)

    def test_only_open_and_close_info_once(self):
        self.assertIs(self.task["default_check"], False)
        path = ["LobbyProbe", "LobbyReady", "LobbyInfoTap", "LobbyInfoOpen", "LobbyInfoClose", "LobbyVisible"]
        taps = {"LobbyInfoTap": [736, 369, 4, 4], "LobbyInfoClose": [930, 130, 4, 4]}
        for i, name in enumerate(path):
            node = self.nodes[name]
            self.assertEqual(node.get("next", []), path[i + 1:i + 2])
            self.assertNotIn("on_error", node)
            if node.get("next"):
                self.assertTrue(0 < node["timeout"] <= 15000)
            if name in taps:
                self.assertEqual(node["action"], {"type": "Click", "param": {"target": taps[name]}})
                self.assertEqual(node.get("repeat", 1), 1)
                self.assertEqual(node["max_hit"], 1)
            else:
                self.assertNotIn("action", node)
        for name, condition in (("LobbyInfoTap", "LobbyReady"), ("LobbyInfoClose", "LobbyInfoOpen"),
                                ("LobbyVisible", "LobbyReady")):
            self.assertEqual(self.nodes[name]["recognition"]["param"]["all_of"], [condition])
        for name, count in (("LobbyReady", 5), ("LobbyInfoOpen", 4)):
            gates = self.nodes[name]["recognition"]["param"]["all_of"]
            self.assertEqual(len(set(gates)), count)
            for gate in gates:
                self.assertEqual(self.nodes[gate]["recognition"]["type"], "ColorMatch")
