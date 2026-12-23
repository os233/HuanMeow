"""Exercise the offline comparison CLI with small synthetic ZIP files."""
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]


class HostApkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.first = Path(folder.name) / "a.apk"
        self.second = Path(folder.name) / "b.apk"
        self.write(self.first)

    @staticmethod
    def write(path, *, dex=b"code", reverse=False, comment=b"", stale=False):
        data = io.BytesIO()
        with ZipFile(data, "w") as pi:
            for name in ("interface.json", "resource/pipeline/launch.json", "resource/pipeline/lobby.json"):
                raw = (ROOT / "probes/clients" / name).read_bytes()
                pi.writestr(ZipInfo(name), raw + b"\n" if stale else raw)
        files = [("classes12.dex", dex), ("classes19.dex", dex), ("assets/pi.zip", data.getvalue())]
        with ZipFile(path, "w") as apk:
            apk.comment = comment
            for name, contents in reversed(files) if reverse else files:
                apk.writestr(ZipInfo(name), contents)

    def check(self, code, message):
        run = subprocess.run([sys.executable, "-B", ROOT / "scripts/check_host_apk.py",
                              self.first, self.second], capture_output=True, text=True)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        self.assertIn(message, run.stdout + run.stderr)

    def test_exact_copy(self):
        self.second.write_bytes(self.first.read_bytes())
        self.check(0, "identical APK bytes")

    def test_dex_order_and_metadata_are_all_significant(self):
        for options, message in ((dict(dex=b"changed"), "classes12.dex classes19.dex"),
                                 (dict(reverse=True), "different ZIP order"),
                                 (dict(comment=b"other"), "ZIP metadata")):
            with self.subTest(options=options):
                self.write(self.second, **options)
                self.check(1, message)

    def test_identical_stale_pi_rejected(self):
        self.write(self.first, stale=True)
        self.second.write_bytes(self.first.read_bytes())
        self.check(2, "PI mismatch")

    def test_invalid_input_is_not_a_match(self):
        self.second.write_bytes(b"not an APK")
        self.check(2, "not a zip file")
        self.second = self.first
        self.check(2, "need two separate files")
