"""Run with python test_studio.py. No GPU, network downloads or model weights."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, build_opener, ProxyHandler
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pipeline
import studio


class Tests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)

    def test_sampling(self):
        video = str(self.path/"v.avi")
        writer = cv2.VideoWriter(video, cv2.VideoWriter_fourcc(*"MJPG"), 24, (160, 96))
        self.assertTrue(writer.isOpened())
        for i in range(24):
            writer.write(np.full((96, 160, 3), i*10, np.uint8))
        writer.release()
        pipeline.sample(video, 12, 80, self.path)
        files = sorted(self.path.glob("*.png"))
        self.assertEqual(len(files), 12)
        last = cv2.imdecode(np.fromfile(str(files[-1]), np.uint8), 1)
        self.assertEqual(last.shape, (48, 80, 3))
        self.assertAlmostEqual(last.mean(), 220, delta=2)
        with self.assertRaises(ValueError):
            pipeline.sample(video, 25, 80, self.path)

    def test_config(self):
        video = self.path/"demo.mkv"
        video.touch()
        cfg = dict(video=str(video), frames=96, resolution=3840, steps=50000, limit=500000)
        with patch.multiple(pipeline, BRUSH=video, COLMAP=video):
            self.assertEqual(pipeline.parse_config(cfg)["resolution"], 3840)
            for key, val in [("frames", 0), ("focal", -2), ("resolution", 99999),
                             ("video", "//example.invalid/demo.mkv"), ("steps", 0)]:
                with self.assertRaises(ValueError):
                    pipeline.parse_config({**cfg, key: val})

    def test_checkpoint_order(self):
        folder = self.path/"models"
        folder.mkdir()
        for name in ["export_900.ply", "export_10000.ply", "export_other.ply"]:
            (folder/name).touch()
        self.assertEqual(pipeline.iteration(pipeline.latest(self.path)), 10000)

    def test_loopback(self):
        with patch.object(studio, "PROJECTS", self.path), patch.dict("os.environ", LH_LIBRARY=""):
            server = studio.ThreadingHTTPServer(("127.0.0.1", 0), studio.Handler)
            server.address = "127.0.0.1:"+str(server.server_port)
            url = "http://"+server.address
            threading.Thread(target=server.serve_forever, daemon=True).start()
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            opener = build_opener(ProxyHandler({}))
            headers = {"Origin": url, "X-LH-Key": studio.KEY}
            def call(extra):
                return opener.open(Request(url+"/api", b'{"op":"status"}', extra), timeout=4)
            for bad in [{}, {**headers, "Origin": "https://example.invalid"}]:
                with self.assertRaises(HTTPError) as cm:
                    call(bad)
                self.assertEqual(cm.exception.code, 403)
            with call(headers) as response:
                self.assertEqual(json.load(response)["jobs"], [])


if __name__ == "__main__":
    unittest.main()
