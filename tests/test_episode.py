"""Offline tests with the packaged casts, scripts, images and API adapters."""
import io
import json
import re
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import episode
from story import cast_info, cuts, image_prompts, read


class EpisodeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.args = Namespace(provider="magi", mode="preview", region="global", part=None,
                              story=ROOT/"examples/sleepy.json", ids=None, resolution=None,
                              cast=ROOT/"examples/cats.json", output=self.work/"out.mp4")

    def make(self, provider):
        self.args.provider = provider
        with redirect_stderr(io.StringIO()):
            return episode.make(self.args)

    def test_offline_examples(self):
        self.assertEqual(len(list(image_prompts(cast_info(self.args.cast)))), 3)
        with patch("episode.upload_sand", side_effect=AssertionError):
            job, = self.make("magi")
            self.assertEqual(job["duration"], 30)
            self.assertTrue(job["generateAudio"])
            self.assertEqual(job["parts"][0]["text"].strip(),
                             (ROOT/"examples/sleepy-prompt.txt").read_text(encoding="utf-8").strip())
        self.assertNotIn("data:image", json.dumps(self.make("openrouter")))

    def test_mcp_references_are_positional(self):
        self.args.ids = [122, 50, 91]
        self.args.resolution = "1080p"
        task = self.make("mcp")[0]["tasks"][0]
        self.assertEqual([r["materialId"] for r in task["references"]], self.args.ids)
        self.assertEqual(re.findall(r"@material:(\d+)", task["prompt"]), ["122", "50", "91"])
        self.assertEqual(task["resolution"], "1080p")
        self.args.ids = [5, 5, 7]
        with self.assertRaises(ValueError):
            self.make("mcp")

    def test_recast_without_changing_story(self):
        self.args.cast = ROOT/"examples/puppy-bunny.json"
        text = self.make("openrouter")[0]["prompt"]
        self.assertIn("我们小动物", text)
        self.assertIn("年糕", text)
        self.assertIn("垂耳兔", text)
        for token in ("团团", "栗子", "小猫", "蝴蝶结", "{group}"):
            self.assertNotIn(token, text)
        self.args.mode = "run"
        with patch("episode.upload_sand", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.make("magi")

    def test_h3_split_preserves_every_line(self):
        for story in ("sleepy", "blanket"):
            self.args.story = ROOT/f"examples/{story}.json"
            whole = self.make("openrouter")[0]["prompt"]
            segments = self.make("minimax")
            self.assertEqual([item["duration"] for item in segments], [15, 15])
            texts = [j["content"][0]["text"] for j in segments]
            for text in texts:
                self.assertIn("00–", text)
                self.assertIn(read(self.args.story)["join"]["pose"], text)
                self.assertNotIn("30秒", text)
            self.assertEqual(re.findall("“(.*?)”", whole), re.findall("“(.*?)”", "".join(texts)))
        self.assertNotIn("咋可能", whole)

    def test_invalid_cut_or_actor(self):
        data = read(self.args.story)
        data["join"]["at"] = 12
        with self.assertRaises(ValueError):
            cuts(data, "minimax")
        self.assertEqual(cuts(data, "magi"), [(0, 30)])
        data["beats"][1]["events"][0][0] = "C"
        with self.assertRaises(ValueError):
            cuts(data, "magi")

    def test_short_h3(self):
        data = read(self.args.story)
        data["seconds"] = 12
        data["beats"] = data["beats"][:2]
        del data["join"]
        self.assertEqual(cuts(data, "minimax"), [(0, 12)])

    def test_one_order_actual_local_files(self):
        self.args.mode = "run"
        with patch("episode.upload_sand", side_effect=["81", "50", "94"]) as fake:
            job, = self.make("magi")
            self.assertEqual([c.args[0].name for c in fake.call_args_list],
                             ["left.png", "right.png", "scene.png"])
            self.assertEqual([p["image"]["assetId"] for p in job["parts"][1:]], ["81", "50", "94"])
        result, = self.make("openrouter")
        self.assertEqual(len(result["input_references"]), 3)
        self.assertTrue(all(p["image_url"]["url"].startswith("data:image/png;base64,")
                            for p in result["input_references"]))
        with self.assertRaises(ValueError):
            self.make("minimax")
        self.args.part = 2
        h3, = self.make("minimax")
        self.assertEqual([i["role"] for i in h3["content"][1:]], ["reference_image"] * 3)
        self.assertEqual(h3["duration"], 15)
        self.assertTrue(h3["generate_audio"])

    def test_existing_job_stops_before_upload(self):
        self.args.mode = "run"
        (self.work/"out.mp4.task.json").write_text("{}")
        with patch("episode.upload_sand", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.make("magi")
