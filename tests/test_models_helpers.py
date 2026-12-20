# tests/test_models_helpers.py — the render-time window assertion for the design block's `models:` map
import pathlib, shutil, subprocess, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
@unittest.skipUnless(shutil.which("Rscript"), "Rscript not installed")
class TestModelsHelpers(unittest.TestCase):
    def test_r_suite(self):
        r = subprocess.run(["Rscript", str(ROOT / "tests" / "r" / "test_models_helpers.R"), str(ROOT)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); self.assertIn("models-helpers: OK", r.stdout)
if __name__ == "__main__": unittest.main()
