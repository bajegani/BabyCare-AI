"""Exercise the declared wheel layout with no build tools or network access."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest

from tools.validation.gate_checks import INPUTS, ROOT


class Packaging(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory(dir=ROOT / "runtime/cache"))
        self.work = Path(temp) / "work"
        self.work.mkdir()
        self.site = Path(temp) / "site"
        self.package = self.site / "babycare"
        spec = tomllib.loads((ROOT / "pyproject.toml").read_text())["tool"]["setuptools"]
        assets = set()
        for name in spec["packages"]:
            dest = self.site.joinpath(*name.split("."))
            dest.mkdir(parents=True, exist_ok=True)
            source = ROOT / spec["package-dir"].get(name, "src/" + name.replace(".", "/"))
            for module in source.glob("*.py"):
                shutil.copyfile(module, dest / module.name)
            for filename in spec["package-data"].get(name, []):
                shutil.copyfile(source / filename, dest / filename)
                assets.add(str((source / filename).relative_to(ROOT)))
        self.assertEqual(assets, set(INPUTS) | {"src/babycare/dashboard/index.html"})

    def offline(self):
        code = ("import sys, runpy; sys.path.insert(0, sys.argv.pop(1)); "
                "runpy.run_module('babycare', run_name='__main__')")
        return subprocess.run([sys.executable, "-IBS", "-c", code, str(self.site), "--offline"],
                              cwd=self.work, capture_output=True, text=True, timeout=20)

    def test_isolated_replay(self):
        (self.work / "configs").mkdir()
        (self.work / "configs/simulation.json").write_text("{}")
        run = self.offline()
        self.assertEqual(run.returncode, 0, run.stderr)
        output = self.work / "runtime"
        self.assertTrue((output / "logs/simulation.jsonl").stat().st_size)
        html = (output / "reports/simulation.html").read_text()
        self.assertIn("SIMULATION ONLY", html)
        self.assertIn("const frames=[", html)
        self.assertFalse(list(self.site.rglob("runtime")))

    def test_missing_manifest_no_fallback(self):
        shutil.copytree(self.package / "configs", self.work / "configs")
        (self.package / "configs/classes_v2.json").unlink()
        run = self.offline()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("classes_v2.json", run.stderr)
        self.assertFalse((self.work / "runtime").exists())

    def test_damaged_resources(self):
        for name, message in (("configs/simulation.json", "missing configuration"),
                              ("schemas/fusion_v1.json", "incomplete schema"),
                              ("dashboard/index.html", "invalid dashboard")):
            with self.subTest(name=name):
                asset = self.package / name
                original = asset.read_bytes()
                asset.write_text("{}")
                run = self.offline()
                self.assertNotEqual(run.returncode, 0)
                self.assertIn(message, run.stderr)
                self.assertFalse((self.work / "runtime").exists())
                asset.write_bytes(original)

    def test_output_link_rejected(self):
        (self.work / "runtime").symlink_to(self.site, target_is_directory=True)
        run = self.offline()
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("linked output directory", run.stderr)
        self.assertFalse((self.site / "logs").exists())
