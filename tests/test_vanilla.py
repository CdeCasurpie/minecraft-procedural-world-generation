import unittest

import numpy as np

from worldlab.core import Grid
from worldlab.reference import default_climate, default_jar
from worldlab.worldgen.biomes import quantize
from worldlab.worldgen.terrain import Predicted, load_terrain


@unittest.skipUnless(default_jar().is_file(), "requiere el JAR oficial 26.3 local")
class VanillaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = load_terrain(default_jar(), default_climate(), 42)

    def test_known_java_points_from_independent_oracle(self):
        w = self.engine
        np.testing.assert_array_equal(quantize(w.climate(0,64,0))[0,0], [1223,5292,-882,1325,-430,-517])
        np.testing.assert_array_equal(quantize(w.climate(-17,63,16))[0,0], [1316,5184,-590,2015,330,-1420])
        self.assertAlmostEqual(w.rows([0], [64], [0])[0,0], -.1689277, places=6)
        self.assertAlmostEqual(w.rows([-17], [63], [16])[0,0], .07204131, places=6)
        if w.table is not None:
            self.assertEqual(w.biomes(-17, 63, 16)[0,0], "minecraft:dark_forest")

    def test_chunks_order_and_halo(self):
        s = Predicted(self.engine)
        big = s.map(Grid(-16, -16, 32, 32), "height", 63, "OCEAN_FLOOR").values
        right = s.map(Grid(0, -16, 16, 32), "height", 63, "OCEAN_FLOOR").values
        left = s.map(Grid(-16, -16, 16, 32), "height", 63, "OCEAN_FLOOR").values
        np.testing.assert_array_equal(np.hstack([left,right]), big)

    def test_relief_and_density_are_distinct(self):
        g = Grid(-24, -24, 13, 13, 4)
        a = Predicted(self.engine, "relief").map(g, "density", -10, "OCEAN_FLOOR")
        b = Predicted(self.engine, "density").map(g, "density", -10, "OCEAN_FLOOR")
        self.assertGreater(float(np.mean(np.abs(a.values-b.values))), .1)
