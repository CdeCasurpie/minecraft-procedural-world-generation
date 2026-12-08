from io import BytesIO
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from PIL import Image

from worldlab.anvil.chunk import ChunkError, block_state, decode_chunk, unpack
from worldlab.anvil.demo import create_demo, demo_chunk, pack_words, region_bytes
from worldlab.anvil.nbt import IntArray, InvalidNBT, LongArray, read_nbt
from worldlab.anvil.region import Snapshot
from worldlab.core import Status
from worldlab.server import LabHTTPServer
from worldlab.service import Lab


class ObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.a, cls.b = cls.root / "a", cls.root / "b"
        create_demo(cls.a, 1)
        create_demo(cls.b, 1, edited=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_packing_words_and_modified_utf8(self):
        v = [i % 32 for i in range(65)]
        words = LongArray(pack_words(v, 5))
        self.assertEqual(unpack(words, 5, 65).tolist(), v)
        with self.assertRaises(ChunkError):
            unpack(LongArray(words[:-1]), 5, 65)
        raw = b"\x0a\x00\x00\x08\x00\x01k\x00\x08\xc0\x80\xed\xa0\xbd\xed\xb8\x80\x00"
        self.assertEqual(read_nbt(raw), {"k": "\0😀"})
        for invalid in (raw[:-1], raw + b"\0", b"\x01", b"\x0a\x00\x00\x07\x00\x01x\xff\xff\xff\xff\x00"):
            with self.assertRaises(InvalidNBT):
                read_nbt(invalid)

    def test_reject_int_array_as_heightmap(self):
        raw = read_nbt(demo_chunk(0, 0))
        raw["Heightmaps"]["WORLD_SURFACE"] = IntArray([0] * 37)
        with self.assertRaises(ChunkError) as exc:
            decode_chunk(raw, 0, 0)
        self.assertEqual(exc.exception.status, Status.CORRUPT)

    def test_mixed_block_palette_modern_heterogeneous_nbt(self):
        blob = (b"\x0a\x00\x00\x09\x00\x01p\x0a\x00\x00\x00\x02"
                b"\x08\x00\x00\x00\x0fminecraft:stone\x00"
                b"\x08\x00\x04Name\x00\x0fminecraft:water\x0a\x00\x0aProperties\x08"
                b"\x00\x05level\x00\x011\x00\x00\x00")
        self.assertEqual(list(map(block_state, read_nbt(blob)["p"])), ["minecraft:stone", "minecraft:water[level=1]"])

    def test_unavailable_region_is_retried(self):
        snap = Snapshot(self.a)
        folder = snap.regions[(-1,-1)].path.parent
        parked = folder.with_name("parked-region")
        folder.rename(parked)
        try:
            self.assertIs(snap.get(-1,-1).status, Status.UNAVAILABLE)
        finally:
            parked.rename(folder)
        # Moving a parent leaves the .mca identity unchanged.
        self.assertIs(snap.get(-1,-1).status, Status.PRESENT)

    def test_negative_chunk_nbt_and_palette_properties(self):
        snap = Snapshot(self.a)
        res = snap.get(-1, -1)
        self.assertEqual(res.status, Status.PRESENT)
        chunk = res.chunk
        h = chunk.height(15, 15, "OCEAN_FLOOR")
        self.assertEqual(chunk.block(15, h-1, 15), "minecraft:grass_block[snowy=false]")
        self.assertEqual(chunk.block(15, -64, 15), "minecraft:bedrock")
        self.assertEqual(chunk.biome(15, -64, 15), "minecraft:deep_dark")
        self.assertEqual(snap.get(39, 39).status, Status.MISSING)

    def test_data_version_status_and_codec_errors(self):
        with TemporaryDirectory() as temp:
            world = Path(temp)
            region = world / "region"
            region.mkdir()
            a = demo_chunk(0, 0)
            b = demo_chunk(1, 0).replace(b"\x03\x00\x0bDataVersion" + struct.pack(">i", 5023),
                                        b"\x03\x00\x0bDataVersion" + struct.pack(">i", 4903))
            c = demo_chunk(2, 0).replace(b"minecraft:full", b"minecraft:noop")
            raw = bytearray(region_bytes({(0,0):a,(1,0):b,(2,0):c}))
            raw[8196] = 4  # LZ4 declared; intentionally unsupported
            (region / "r.0.0.mca").write_bytes(raw)
            snap = Snapshot(world)
            self.assertIs(snap.get(0, 0).status, Status.UNSUPPORTED)
            self.assertIs(snap.get(1, 0).status, Status.UNSUPPORTED)
            self.assertIs(snap.get(2, 0).status, Status.INCOMPLETE)

    def test_reload_retains_stable_previous_manifest_on_failure(self):
        with TemporaryDirectory() as temp:
            branch = Path(temp) / "current"
            branch.symlink_to(self.a, target_is_directory=True)
            lab = Lab(self.root/"absent.jar", self.root/"absent.json", branch)
            old = lab.snapshot
            branch.unlink()
            branch.symlink_to(self.b, target_is_directory=True)
            self.assertEqual(lab.refresh()["snapshot"]["revision"], 2)
            previous = lab.snapshot
            self.assertNotEqual(old.get(-1,-1).chunk.height(15,15,"OCEAN_FLOOR"),
                                previous.get(-1,-1).chunk.height(15,15,"OCEAN_FLOOR"))
            bad = Path(temp) / "broken/region"
            bad.mkdir(parents=True)
            (bad / "r.-1.-1.mca").write_bytes(b"oops")
            branch.unlink()
            branch.symlink_to(bad.parent, target_is_directory=True)
            with self.assertRaises(ValueError):
                lab.refresh()
            self.assertIs(lab.snapshot, previous)
            self.assertEqual(previous.get(-1,-1).status, Status.PRESENT)

    def test_headless_http_observed_tiles_cut_validation_and_reload(self):
        lab = Lab(self.root/"absent.jar", self.root/"absent.json", self.a)
        with LabHTTPServer(lab, 0) as http:
            thread = Thread(target=http.serve_forever, daemon=True)
            thread.start()
            try:
                def get(route):
                    with urlopen(http.url + route, timeout=12) as response:
                        return response.read()
                pos = json.loads(get("/api/point?mode=observed&x=-1&z=-1&y=-64"))
                self.assertEqual(pos["local"], [15,15])
                self.assertEqual(pos["observed"]["block"], "minecraft:bedrock")
                tile = get("/api/tile?mode=observed&x=-16&z=-16&size=16&step=1&layer=biome&y=64")
                self.assertEqual(Image.open(BytesIO(tile)).size, (16,16))
                cut = get("/api/cut?mode=observed&x=0&z=0&width=16&axis=x&ymin=-64&ymax=160")
                self.assertEqual(Image.open(BytesIO(cut)).size, (16,225))
                for url, code in (("/api/tile?mode=observed&step=3",400),
                                  ("/api/tile?mode=observed&layer=depth",400), ("/../../etc/passwd",404)):
                    with self.assertRaises(HTTPError) as cm:
                        get(url)
                    self.assertEqual(cm.exception.code, code)
                    cm.exception.close()
                req = Request(http.url + "/api/refresh", method="POST", data=b"")
                with self.assertRaises(HTTPError) as cm:
                    urlopen(req, timeout=10)
                self.assertEqual(cm.exception.code, 403)
                cm.exception.close()
                req.add_header("Origin", http.url)
                with urlopen(req, timeout=10) as response:
                    self.assertEqual(json.load(response)["changedRegions"], 0)
            finally:
                http.shutdown()
                thread.join()
