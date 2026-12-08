from threading import Barrier, Thread
from time import sleep
import unittest

import numpy as np

from worldlab.compare import differences, statistics
from worldlab.core import Grid, Layer, LIMIT, Status, locate, seed64
from worldlab.export import tileset
from worldlab.service import Selection
from worldlab.tiles import TemporaryTile, TileCache
from worldlab.worldgen.biomes import Biomes, quantize, quart
from worldlab.worldgen.density import Evaluation, Graph
from worldlab.worldgen.noise import Bank
from worldlab.worldgen.rng import Random, signed
from worldlab.worldgen.terrain import top_solid


class CoreTests(unittest.TestCase):
    def test_negative_coordinates_and_bounds(self):
        self.assertEqual(locate(-1, -17), (-1, -2, 15, 15))
        self.assertEqual(locate(-16, 16), (-1, 1, 0, 0))
        self.assertEqual(locate(-512, 511), (-32, 31, 0, 15))
        self.assertEqual(Grid(10, -2, 2, 2, 4).points()[0].tolist(), [[10, 14], [10, 14]])
        for args in ((0, 0, 129, 1), (0, 0, 2, 8, 3), (LIMIT-1, 0, 2, 1)):
            with self.assertRaises(ValueError):
                Grid(*args)

    def test_seed_contract_and_rng(self):
        self.assertEqual(seed64(" -9223372036854775808 "), -(1 << 63))
        self.assertEqual(seed64("+9223372036854775807"), (1 << 63)-1)
        for seed in ("9223372036854775808", "-9223372036854775809", "--1", "10e2", "", "１"):
            with self.assertRaises(ValueError):
                seed64(seed)
        r = Random.from_seed(42)
        self.assertEqual([signed(r.bits()) for _ in range(3)],
                         [-4695948378737616609, 7341713790291473579, -7542733514721318211])
        self.assertNotEqual(Random.from_seed(1 << 53).bits(), Random.from_seed((1 << 53)+1).bits())

    def test_interpolation_on_positive_and_negative_cell_faces(self):
        graph = Graph({}, Bank({}, 0))
        term = lambda axis: {"type": "minecraft:gradient", "axis": axis, "from_coordinate": -16,
                             "to_coordinate": 16, "from_value": -16, "to_value": 16}
        node = graph.compile({"type": "minecraft:interpolated", "cell_size_xz": 4, "cell_size_y": 8,
                              "input": {"type": "minecraft:add", "left": term("x"), "right": term("y")}})
        window = Evaluation([-5, -4, -3, 3, 4, 5], [-9, -8, 0, 7, 8], [0] * 6)
        np.testing.assert_array_equal(window.result(node), window.x + window.y)

    def test_biome_metric_integer_and_ties(self):
        b = Biomes(["first", "second"], [[0]*6,[0]*6], [[4]*6, [4]*6], [1, 0])
        self.assertEqual(b.lookup(np.zeros((1,6), dtype=np.float32))[0], "second")
        self.assertEqual(quart([-5,-4,-1,0,3,4]).tolist(), [-8,-4,-4,0,0,4])
        np.testing.assert_array_equal(quantize([-0.00019, 0.00019]), [-1,1])

    def test_height_first_available_and_comparison_mask(self):
        self.assertEqual(top_solid(np.array([[False, True], [False, False]]), [-64, -63]).tolist(), [-65,-64])
        a = Layer.present([[10, 17, 90, 5]])
        b = Layer(np.array([[10, 16, 30, 11]]), np.array([[0,0,Status.MISSING,0]], dtype=np.uint8))
        d = differences(a, b)
        self.assertEqual(d.values.tolist(), [[0, 1, 0, -6]])
        self.assertEqual(statistics(d), {"n": 3, "total": 4, "exact": 1, "within1": 2,
                                         "mae": 7/3, "max": 6, "bias": -5/3})

    def test_export_is_decimal_seed_and_row_major(self):
        grid = Grid(-17, -16, 3, 2, 2)
        selection = Selection("predicted", -(1 << 63), "density", 0, "OCEAN_FLOOR")
        data = tileset(selection, grid, "biome", Layer(
            np.array([["a:x", "a:x", "b:y"], ["b:y", "", "b:y"]]),
            np.array([[0,0,0],[0,1,0]], dtype=np.uint8)))
        self.assertEqual(data["seed"], "-9223372036854775808")
        self.assertEqual(data["palette"], ["a:x","b:y"])
        self.assertEqual(data["runs"], [[2,0,0],[2,0,1],[1,1,None],[1,0,1]])
        self.assertEqual(data["origin"], [-17,-16])

    def test_cache_deduplicates_and_enforces_budget(self):
        cache = TileCache(cap=2, entries=2)
        barrier = Barrier(4)
        calls, results = [], []

        def work():
            calls.append(1)
            sleep(.04)
            return b"x"

        def req():
            barrier.wait()
            results.append(cache.get("shared", work))

        jobs = [Thread(target=req) for _ in range(4)]
        for job in jobs:
            job.start()
        for job in jobs:
            job.join()
        self.assertEqual(calls, [1])
        self.assertEqual(results, [b"x"]*4)
        cache.get("oversized", lambda: b"123")
        cache.get("other", lambda: b"23")
        self.assertEqual(cache.info()["entries"], 1)
        self.assertEqual(cache.info()["bytes"], 2)
        self.assertEqual(cache.get("transient", lambda: TemporaryTile(b"a")), b"a")
        self.assertEqual(cache.get("transient", lambda: b"b"), b"b")
