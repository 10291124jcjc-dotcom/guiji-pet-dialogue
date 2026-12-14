"""Offline provider contracts. No account, network, or paid job is needed."""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import transport as t

VIDEO = b"\x00\x00\x00\x18ftypisom" + bytes(32)
SIGNED = "https://media.example.test/a.mp4?token=private"


def reply(data):
    raw = data if isinstance(data, bytes) else json.dumps(data).encode()
    stream = io.BytesIO(raw)
    stream.headers = {"Content-Length": str(len(raw))}
    return stream


class TransportTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.output = self.root / "clip.mp4"
        self.record = self.root / "clip.mp4.task.json"
        self.log = io.StringIO()
        capture = redirect_stderr(self.log)
        capture.__enter__()
        self.addCleanup(capture.__exit__, None, None, None)
        env = patch.dict(os.environ, {v[0]: "private-key" for v in t._JOBS.values()})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("OPENROUTER_API_ORIGIN", None)
        self.api = self.hook(t._API, "open")
        self.cdn = self.hook(t._MEDIA, "open")
        self.sleep = self.hook(t.time, "sleep")
        self.cdn.return_value = reply(VIDEO)

    def hook(self, obj, attr):
        mock = patch.object(obj, attr)
        self.addCleanup(mock.stop)
        return mock.start()

    def tearDown(self):
        self.assertNotIn("private", self.log.getvalue())

    def test_sand_upload_precision_and_order(self):
        path = self.root / "猫.png"
        path.write_bytes(b"image-data")
        self.api.return_value = reply({"id": 9223372036854775807})
        self.assertEqual(t.upload_sand(path, "cn"), "9223372036854775807")
        req = self.api.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.sandai.cn/v1/assets")
        self.assertIn(b'name="file"; filename="reference.png"', req.data)
        self.assertIn(b"\r\n\r\nimage-data\r\n--", req.data)
        self.assertEqual(req.get_header("Authorization"), "Bearer private-key")

    def test_magi_job_poll_download_and_protection(self):
        self.api.side_effect = [reply({"id": "109"}), reply({"status": "processing"}),
                                reply({"status": "succeeded", "output": {"videoUrl": SIGNED}})]
        t.generate("magi", {"model": "magi-2"}, self.output)
        reqs = [c.args[0] for c in self.api.call_args_list]
        self.assertEqual([r.get_method() for r in reqs], ["POST", "GET", "GET"])
        self.assertEqual(reqs[0].full_url, "https://api.sand.ai/v2/generations")
        self.assertEqual(reqs[-1].full_url, reqs[0].full_url + "/109")
        self.assertEqual(self.output.read_bytes(), VIDEO)
        self.assertEqual(json.loads(self.record.read_text()),
                         {"provider": "magi", "region": "global", "task_id": "109"})
        media_req = self.cdn.call_args.args[0]
        self.assertEqual(media_req.full_url, SIGNED)
        self.assertFalse(media_req.has_header("Authorization"))
        self.assertIn("109", self.log.getvalue())
        self.assertIn(str(self.output), self.log.getvalue())
        with self.assertRaises(RuntimeError):
            t.generate("magi", {"model": "magi-2"}, self.output)
        self.assertEqual(self.api.call_count, 3)

    def test_minimax_task_and_flat(self):
        for region, host in (("cn", "api.minimax.cn"), ("global", "api.minimax.io")):
            success = {"id": "189", "content": {"url": SIGNED}, "status": "succeeded"}
            self.api.side_effect = [reply({"task_id": "189"}), reply({"task": {"status": "running"}}),
                                    reply({"task": success} if region == "cn" else success)]
            self.cdn.return_value = reply(VIDEO)
            t.generate("minimax", {"model": "MiniMax-H3"}, self.root / f"{region}.mp4", region)
            self.assertEqual(self.api.call_args_list[-3].args[0].full_url,
                             f"https://{host}/v2/video_generation")
            self.assertEqual(self.api.call_args.args[0].full_url,
                             f"https://{host}/v2/query/video_generation/189")
            self.assertFalse(self.cdn.call_args.args[0].has_header("Authorization"))

    def test_openrouter_regional_job_and_output_index(self):
        os.environ["OPENROUTER_API_ORIGIN"] = "https://eu.openrouter.ai"
        url = "https://eu.openrouter.ai/api/v1/videos/job-a"
        poll = url + "?route=private%2Bopaque"
        media = url + "/content?index=3&v=2"
        self.api.side_effect = [reply({"id": "job-a", "polling_url": poll}),
                                reply({"status": "in_progress"}),
                                reply({"status": "completed", "unsigned_urls": [media], "urls": [SIGNED]})]
        t.generate("openrouter", {"model": "demo"}, self.output)
        self.assertEqual([c.args[0].full_url for c in self.api.call_args_list],
                         ["https://eu.openrouter.ai/api/v1/videos", poll, poll])
        self.assertNotIn("private", self.record.read_text())
        req = self.cdn.call_args.args[0]
        self.assertEqual(req.full_url, media)
        self.assertEqual(req.get_header("Authorization"), "Bearer private-key")
        with self.assertRaises(RuntimeError):
            t._DownloadRedirect().redirect_request(req, None, 302, "", {}, SIGNED)
        with self.assertRaises(RuntimeError):
            t._ApiRedirect().redirect_request(Request("https://openrouter.ai"), None, 302, "", {}, SIGNED)

    def test_openrouter_resume_and_relative_content(self):
        relative = "/api/v1/videos/job-a/content?index=7"
        self.api.return_value = reply({"status": "completed", "unsigned_urls": [relative]})
        t.generate("openrouter", None, self.output, task_id="job-a")
        self.assertEqual(self.api.call_args.args[0].full_url, "https://openrouter.ai/api/v1/videos/job-a")
        self.assertEqual(self.cdn.call_args.args[0].full_url, "https://openrouter.ai" + relative)

    def test_openrouter_refuses_untrusted_links_before_sending_credentials(self):
        self.api.return_value = reply({"id": "job-a", "polling_url": SIGNED})
        with self.assertRaises(RuntimeError):
            t.generate("openrouter", {"model": "demo"}, self.output)
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(json.loads(self.record.read_text())["task_id"], "job-a")
        for url in ("https://openrouter.ai.evil.test/api/v1/videos/job-a/content",
                    "https://us.openrouter.ai/api/v1/videos/job-a/content",
                    "https://openrouter.ai:8123/api/v1/videos/job-a/content",
                    "https://openrouter.ai@evil.test/api/v1/videos/job-a/content",
                    "https://openrouter.ai/api/v1/videos/job-b/content",
                    "http://openrouter.ai/api/v1/videos/job-a/content",
                    "/api/v1/videos/job-a/content/../other"):
            self.api.return_value = reply({"status": "completed", "unsigned_urls": [url]})
            with self.subTest(url=url), self.assertRaises(RuntimeError):
                t.generate("openrouter", None, self.output, task_id="job-a")
        self.api.return_value = reply({"status": "completed", "urls": [SIGNED]})
        with self.assertRaises(RuntimeError):
            t.generate("openrouter", None, self.output, task_id="job-a")
        self.cdn.assert_not_called()

    def test_resume_never_submits_or_exposes_error_data(self):
        self.api.return_value = reply({"status": "failed", "error": SIGNED})
        with self.assertRaises(RuntimeError) as error:
            t.generate("magi", None, self.output, task_id="109")
        self.assertNotIn("private", str(error.exception))
        self.assertEqual(self.api.call_count, 1)
        self.assertEqual(self.api.call_args.args[0].get_method(), "GET")
        self.assertFalse(self.output.exists())

    def test_lost_submission_does_not_repost(self):
        self.api.side_effect = TimeoutError("private")
        for _ in range(2):
            with self.assertRaises(RuntimeError) as error:
                t.generate("magi", {"model": "magi-2"}, self.output)
            self.assertNotIn("private", str(error.exception))
        self.assertIsNone(json.loads(self.record.read_text())["task_id"])
        self.assertEqual(self.api.call_count, 1)

    def test_sand_error_with_existing_id_is_queried(self):
        self.api.side_effect = [HTTPError("https://api.sand.ai/v2/generations", 500, "", {},
                                          reply({"details": {"generation_id": "97"}})),
                                reply({"status": "succeeded", "output": {"videoUrl": SIGNED}})]
        t.generate("magi", {"model": "magi-2"}, self.output)
        self.assertEqual(self.api.call_args.args[0].get_method(), "GET")
        self.assertTrue(self.api.call_args.args[0].full_url.endswith("/97"))

    def test_download_validation_and_resume(self):
        self.api.return_value = reply({"status": "succeeded", "output": {"videoUrl": "http://test"}})
        with self.assertRaises(RuntimeError):
            t.generate("magi", None, self.output, task_id="109")
        self.cdn.assert_not_called()
        self.api.side_effect = [reply({"status": "succeeded", "output": {"videoUrl": SIGNED}})
                                for _ in range(3)]
        short = reply(VIDEO)
        short.headers["Content-Length"] = "128"
        self.cdn.side_effect = [reply(b"<html>invalid</html>"), short, reply(VIDEO)]
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                t.generate("magi", None, self.output, task_id="109")
            self.assertFalse(self.output.exists())
        t.generate("magi", None, self.output, task_id="109")
        self.assertEqual(self.output.read_bytes(), VIDEO)
