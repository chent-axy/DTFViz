"""Check that a checkout can render all bundled projects without external data."""
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app import Workspace
from projects import EXAMPLES, ROOT
from structure import read_structure


class PortableExamples(unittest.TestCase):
    def test_render_and_reopen(self):
        folder = ROOT / "examples"
        with TemporaryDirectory() as temp:
            workspace = Workspace(folder / "benzene.toml", Path(temp))
            for name in ("benzene.toml", "charges.toml", "water.cube"):
                with self.subTest(name=name):
                    path = folder / name
                    workspace.run("example", {"index": EXAMPLES.index(path),
                                              "revision": workspace.revision})
                    workspace.run("commit", {"revision": workspace.revision})
                    project = workspace.current
                    self.assertIn("window.viewerReady", project.html())
                    if name == "benzene.toml":
                        frame = project.data["frames"][1]
                        self.assertAlmostEqual(math.dist(*frame["positions"][:2]), 1.39662, places=5)
                        self.assertAlmostEqual(sum(q[0] for q in frame["values"]), 0.0)
                    elif name == "charges.toml":
                        self.assertEqual(project.values.loc[("C1", "优化后"), "charge"], -0.128553)
                    else:
                        grid = project.data["analysis"]["density"]["S1"]
                        self.assertAlmostEqual(grid["fields"]["electron"]["integral"], 10, places=3)
                    destination = Path(temp) / (path.stem + ".toml")
                    project.save(destination, project.config.get("session", {}))
                    workspace.open(destination)
                    self.assertEqual(workspace.pending.config, project.config)

    def test_gaussian_output(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "example.log"
            path.write_text(
                " Standard orientation:\n -----\n Center Atomic\n Number Number\n -----\n"
                " 1  2  0   0.0  0.0  0.0\n -----\n"
                " SCF Done: E(RHF) = -2.8 A.U.\n Normal termination of Gaussian\n",
                encoding="utf8",
            )
            atoms = read_structure(path)
            self.assertEqual(atoms.get_chemical_symbols(), ["He"])
            self.assertIn("-2.800000000 Ha", atoms.info["gaussian_note"])
