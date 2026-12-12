from gzip import decompress
from threading import Thread
from urllib.request import urlopen
import unittest

import numpy as np

from worldlab.core import MAX_Y, MIN_Y
from worldlab.reference import default_climate, default_jar
from worldlab.server import LabHTTPServer
from worldlab.service import Lab
from worldlab.voxels import SIDE, format_info, volume
from worldlab.worldgen.surface import BEDROCK, DEEPSLATE, GRAVEL, INDEX, SAND, SNOW, STONE, material, shade_indices
from worldlab.worldgen.terrain import Predicted, load_terrain


class MaterialTests(unittest.TestCase):
    def test_elevation_and_biome_palette(self):
        self.assertEqual(material("minecraft:plains", 130), SNOW)
        self.assertEqual(material("minecraft:desert", 85), SAND)
        self.assertEqual(material("minecraft:plains", 42), GRAVEL)
        levels = np.array([-64,-1,0,2])
        values = shade_indices(levels, np.ones((4,1),dtype=bool), np.array([2]), [SNOW])
        self.assertEqual(values.ravel().tolist(), [INDEX[BEDROCK],INDEX[DEEPSLATE],INDEX[STONE],INDEX[SNOW]])


@unittest.skipUnless(default_jar().is_file(), "requiere el JAR vanilla 26.3 local")
class VolumeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.terrain = load_terrain(default_jar(), default_climate(), 42)

    def test_neighbor_halo_identical_and_cut_agrees(self):
        def read(cx,cz):
            return np.frombuffer(volume(self.terrain,cx,cz),dtype=np.uint8).reshape(MAX_Y-MIN_Y+1,SIDE,SIDE)
        a,b,c = read(-2,1),read(-1,1),read(-2,2)
        np.testing.assert_array_equal(a[:,:,-2:],b[:,:,:2])
        np.testing.assert_array_equal(a[:,-2:,:],c[:,:2,:])
        sample = Predicted(self.terrain,"material").section(-32,16,"x",16,1,-64,90)
        actual = np.array([item["id"] for item in format_info()["palette"]],dtype=object)[a[:155,1,1:17]]
        np.testing.assert_array_equal(sample.values, actual)

    def test_http_voxel_package_and_compression(self):
        lab = Lab(default_jar(), default_climate())
        with LabHTTPServer(lab,0) as server:
            worker = Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:
                with urlopen(server.url+"/api/voxels?cx=-2&cz=1&seed=42",timeout=20) as r:
                    self.assertEqual(r.headers["Content-Encoding"],"gzip")
                    raw = decompress(r.read())
                    self.assertEqual(len(raw),SIDE*SIDE*(MAX_Y-MIN_Y+1))
                    self.assertEqual(raw,volume(self.terrain,-2,1))
                for path, expected in (("/3d",b"Explorador 3D"),("/vendor/three-LICENSE.txt",b"MIT License")):
                    with urlopen(server.url+path,timeout=10) as r:
                        self.assertIn(expected,r.read())
                for path in ("/", "/atlas?embed=1", "/3d?renderer=cpu", "/trace-worker.mjs"):
                    with urlopen(server.url+path,timeout=10) as r:
                        self.assertEqual(r.headers.get("Cross-Origin-Embedder-Policy"), "require-corp")
            finally:
                server.shutdown()
                worker.join()
