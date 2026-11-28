import contextlib
import io
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image

import app as studio


def png(color):
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), color).save(buffer, format="PNG")
    return buffer.getvalue()


class FakePipeline:
    def __init__(self):
        self.calls = []

    def __call__(self, **kwargs):
        images = kwargs.get("image", [])
        if not isinstance(images, list):
            images = [images]
        self.calls.append({
            "width": kwargs["width"],
            "height": kwargs["height"],
            "prompt": kwargs["prompt"],
            "colors": [image.getpixel((0, 0)) for image in images],
            "negative_prompt": kwargs.get("negative_prompt"),
        })
        kwargs["callback_on_step_end"](self, 0, 0, {})
        return types.SimpleNamespace(images=[Image.new("RGB", (8, 8), "purple")])


class AppTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(studio.app)

    def test_dimensions_and_prompt(self):
        self.assertEqual(studio.dimensions("16:9", "1K"), (1376, 768))
        self.assertEqual(studio.dimensions("1:1", "2K"), (2048, 2048))
        self.assertIn("RGBA", studio.build_prompt("a cat", True))
        with self.assertRaises(ValueError):
            studio.dimensions("7:5", "1K")

    def test_home_and_validation(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/api/status").status_code, 200)
        response = self.client.post("/api/generate", data={"prompt": " ", "ratio": "1:1"})
        self.assertEqual(response.status_code, 422)
        response = self.client.post("/api/generate", data={"prompt": "cat", "steps": "81"})
        self.assertEqual(response.status_code, 422)

    def test_multi_reference_generation(self):
        pipe = FakePipeline()
        fake_torch = types.SimpleNamespace(
            Generator=lambda device: types.SimpleNamespace(manual_seed=lambda seed: seed),
            inference_mode=contextlib.nullcontext,
        )
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(studio, "GENERATED_DIR", Path(folder)), \
                 patch.object(studio, "_load_pipeline", return_value=pipe), \
                 patch.dict(sys.modules, {"torch": fake_torch}):
                response = self.client.post(
                    "/api/generate",
                    data={"prompt": "图1的人物穿图2的衣服", "ratio": "16:9", "resolution": "1K", "steps": "10", "seed": "42", "cfg": "2"},
                    files=[
                        ("references", ("first.png", png("red"), "image/png")),
                        ("references", ("second.png", png("blue"), "image/png")),
                    ],
                )
                self.assertEqual(response.status_code, 200, response.text)
                job_id = response.json()["job_id"]
                for _ in range(50):
                    job = self.client.get(f"/api/jobs/{job_id}").json()
                    if job["status"] in {"done", "error"}:
                        break
                    time.sleep(0.05)
                self.assertEqual(job["status"], "done", job)
                self.assertEqual(pipe.calls[0]["colors"], [(255, 0, 0), (0, 0, 255)])
                self.assertEqual(pipe.calls[0]["width"], 1376)
                self.assertEqual(pipe.calls[0]["negative_prompt"], " ")
                self.assertTrue((Path(folder) / job["filename"]).is_file())
                metadata = json.loads((Path(folder) / job["filename"].replace(".png", ".json")).read_text(encoding="utf-8"))
                self.assertEqual(metadata["reference_count"], 2)
                self.assertEqual(metadata["seed"], 42)


if __name__ == "__main__":
    unittest.main()

