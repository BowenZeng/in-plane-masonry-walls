"""G13 (PR #1 finding T-7): the folder imports as a package.

__init__.py and the `if __package__:` branches of load_combinations, batch_reporting and biaxial_section were
never run by a test. The folder is copied under the package name `ipwall` (calculation modules only) and
imported in a fresh interpreter: the package exports WallInput / calculate_wall, the modules take their
siblings through the relative imports (the same module objects, no top-level `in_plane_engine`), nothing
imports Streamlit, and the package gives the same numbers as the script-style import. batch_ui.py and
streamlit_app.py use absolute imports by design and run only as scripts (README, Verify).
"""
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import in_plane_engine as engine  # noqa: E402
import load_combinations as lc  # noqa: E402

MODULES = ("in_plane_engine", "nbc_load_sets", "load_combinations", "batch_reporting", "biaxial_section",
           "acceptance_records")

CHILD = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
import ipwall
from ipwall import (in_plane_engine, nbc_load_sets, load_combinations, batch_reporting, biaxial_section,
                    acceptance_records)
out = {
    "exports": sorted(ipwall.__all__),
    "same_class": ipwall.WallInput is in_plane_engine.WallInput and ipwall.calculate_wall is in_plane_engine.calculate_wall,
    "relative": [load_combinations.engine is in_plane_engine, load_combinations.nbc is nbc_load_sets,
                 batch_reporting.engine is in_plane_engine, batch_reporting.pd_source is load_combinations.pd_source,
                 biaxial_section.ip is in_plane_engine],
    "top_level": sorted(m for m in ("in_plane_engine", "nbc_load_sets", "load_combinations", "batch_reporting",
                                    "biaxial_section", "streamlit", "batch_ui") if m in sys.modules),
    "sha": acceptance_records.file_sha256("in_plane_engine.py"),
}
wall = ipwall.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
batch = load_combinations.check_load_cases(wall, [load_combinations.LoadCase(
    "C", "C", load_combinations.Action(300.0, 500.0, 50.0), lateral_axial=0.0)])
rows = batch_reporting.result_rows(batch)
out["rows"] = [[r["Edition"], r["Pd (kN)"], r["Mr(Pf) (kN-m)"], r["Vr diagonal (kN)"], r["Vr sliding (kN)"],
                r["IP resistance"], r["Pd source"]] for r in rows]
print(json.dumps(out))
"""


class PackageImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="ipw_package_")
        package = pathlib.Path(cls.tmp, "ipwall")
        package.mkdir()
        for name in ("__init__",) + MODULES:
            shutil.copyfile(ROOT / f"{name}.py", package / f"{name}.py")
        done = subprocess.run([sys.executable, "-I", "-c", CHILD, cls.tmp], capture_output=True, text=True,
                              timeout=120)
        cls.stderr = done.stderr
        cls.out = json.loads(done.stdout) if done.returncode == 0 else None

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def setUp(self):
        self.assertIsNotNone(self.out, self.stderr)

    def test_package_exports_and_relative_imports(self):
        self.assertEqual(self.out["exports"], ["WallInput", "WallResult", "calculate_wall"])
        self.assertTrue(self.out["same_class"])
        self.assertEqual(self.out["relative"], [True] * 5)
        self.assertEqual(self.out["top_level"], [])  # no script-style module, no Streamlit
        self.assertEqual(self.out["sha"], __import__("hashlib").sha256((ROOT / "in_plane_engine.py").read_bytes()).hexdigest())

    def test_package_gives_the_script_import_numbers(self):
        wall = engine.WallInput(least_clear_cell_dimension=100.0, unfactored_dead_load_above=150.0)
        batch = lc.check_load_cases(wall, [lc.LoadCase("C", "C", lc.Action(300.0, 500.0, 50.0), lateral_axial=0.0)])
        expected = [[m.edition, m.result.pd, m.result.moment_resistance, m.result.shear.resistance,
                     m.result.sliding.resistance, m.resistance_status, "Sidebar D_cnt"] for m in batch.results]
        self.assertEqual(self.out["rows"], expected)
        # Pd = 0.9 (150 + 102.980475) = 227.68243 kN; S304-14 sliding 0.6 x 1.0 x (227.68243 + 0.85 x 1000 x
        # 400 / 1000) = 0.6 x 567.68243 = 340.609 kN (10.10.5.1, PDF p82).
        self.assertAlmostEqual(self.out["rows"][0][1], 227.6824275, places=6)
        self.assertAlmostEqual(self.out["rows"][0][4], 340.6094565, places=6)


if __name__ == "__main__":
    unittest.main()
