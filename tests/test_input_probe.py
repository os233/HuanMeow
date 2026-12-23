"""Offline contracts for the root input-test PI. No ADB or device scripts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]
PIPELINE = Path("resource/pipeline/probe.json")
SAMPLE = ROOT / ".build/0B03/raw.png"


class InputProbeTest(unittest.TestCase):
    def setUp(self):
        self.nodes = json.loads((ROOT / PIPELINE).read_text(encoding="utf-8"))

    def test_only_guarded_clicks(self):
        pi = json.loads((ROOT / "interface.json").read_text(encoding="utf-8"))
        self.assertEqual(pi["interface_version"], 2)
        entries = [task["entry"] for task in pi["task"]]
        self.assertEqual(entries, ["LaunchInputTest", "WatchdogControl", "FocusProbe"])
        for entry, delay in zip(entries, (3000, 8000, 3000)):
            node = self.nodes[entry]
            self.assertEqual(node["action"], {
                "type": "StartApp", "param": {"package": "com.aliothmoon.maafw.testapp"}
            })
            self.assertEqual(node["post_delay"], delay)
            self.assertEqual(node.get("next", []), ["FocusNormal"] if entry == "FocusProbe" else [])
        targets = {"FocusNormal": 140, "FocusPassword": 360}
        actions = {name for name, node in self.nodes.items() if "action" in node}
        self.assertEqual(actions, set(entries) | set(targets))
        for name, y in targets.items():
            node = self.nodes[name]
            self.assertEqual(node["recognition"], {"type": "And", "param": {"all_of": ["InputPage"]}})
            self.assertEqual(node["action"], {"type": "Click", "param": {"target": [360, y, 10, 10]}})
            self.assertEqual(node.get("repeat", 1), 1)
            self.assertNotIn("on_error", node)
        self.assertEqual(self.nodes["FocusNormal"]["max_hit"], 10)
        self.assertEqual(self.nodes["FocusNormal"]["next"], ["FocusPassword"])
        self.assertEqual(self.nodes["FocusPassword"]["next"], ["FocusNormal", "InputPage"])
        self.assertNotIn("next", self.nodes["InputPage"])

    def matches(self, image):
        # Model the two RGB pixel counts only, not MaaFramework scheduling.
        rule = self.nodes["InputPage"]["recognition"]
        self.assertEqual(rule["type"], "And")
        children = rule["param"]["all_of"]
        self.assertEqual(children, ["InputBackground", "InputHint"])
        for name in children:
            child = self.nodes[name]["recognition"]
            self.assertEqual(child["type"], "ColorMatch")
            p = child["param"]
            x, y, w, h = p["roi"]
            self.assertTrue(0 <= x < x + w <= 1280 and 0 <= y < y + h <= 720)
            colors = image.crop((x, y, x + w, y + h)).getcolors(w * h)
            hits = sum(n for n, rgb in colors if all(
                low <= value <= high for low, value, high in zip(p["lower"], rgb, p["upper"], strict=True)
            ))
            if hits < p["count"]:
                return False
        return True

    def test_both_thresholds_are_required(self):
        image = Image.new("RGB", (1280, 720), "black")
        self.assertFalse(self.matches(image))
        image.paste("white", (700, 80, 800, 540))
        self.assertFalse(self.matches(image))
        image.paste("gray", (32, 80, 42, 90))
        self.assertTrue(self.matches(image))
        for point in ((700, 80), (32, 80)):
            with self.subTest(point=point):
                short = image.copy()
                short.putpixel(point, (0, 0, 0))
                self.assertFalse(self.matches(short))

    @unittest.skipUnless(SAMPLE.is_file(), "private input-test frame absent")
    def test_recorded_input_page(self):
        with Image.open(SAMPLE) as frame:
            self.assertEqual(frame.size, (1280, 720))
            self.assertTrue(self.matches(frame.convert("RGB")))

    def test_checker_rejects_unsafe_children_even_with_optimization(self):
        cases = [
            ("InputPage", self.nodes["InputBackground"]["recognition"], "named"),
            ("InputPage", "LaunchInputTest", "recognition"),
            ("InputPage", "Always", "DirectHit"),
            ("FocusNormal", "MissingPage", "unknown node"),
        ]
        self.nodes["Always"] = {"recognition": {"type": "DirectHit"}}
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "interface.json").write_bytes((ROOT / "interface.json").read_bytes())
            (root / PIPELINE).parent.mkdir(parents=True)
            for name, bad, reason in cases:
                with self.subTest(bad=bad):
                    children = self.nodes[name]["recognition"]["param"]["all_of"]
                    original = children[0]
                    children[0] = bad
                    (root / PIPELINE).write_text(json.dumps(self.nodes), encoding="utf-8")
                    children[0] = original
                    result = subprocess.run(
                        [sys.executable, "-B", "-O", str(ROOT / "scripts/check_probes.py"), str(root)],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(f"probe.json.{name}.recognition.param.all_of[0]", result.stderr)
                    self.assertIn(reason, result.stderr)
