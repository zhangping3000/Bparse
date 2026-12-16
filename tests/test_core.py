import os
import shutil
import subprocess
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from bilibili.download import (
    build_output_stem,
    download_video,
    extract_urls,
    find_page,
    probe_duration,
    quality_label,
    sanitize_filename,
    select_dash_streams,
    unique_path,
)
from bilibili.media import tool_available
from bilibili.paths import get_ffmpeg, get_ffprobe


class FakeClient:
    def __init__(self, logged_in=False):
        self.is_logged_in = logged_in
        self.cookie = "SESSDATA=test" if logged_in else ""
        self.login_verified = None

    def verify_login(self):
        self.login_verified = self.is_logged_in
        return self.is_logged_in


class _FileHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format, *_args):
        return

    def do_GET(self):
        data = self.server.files.get(self.path)
        if data is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _make_test_dir(prefix="core_"):
    base = os.path.join(os.path.dirname(__file__), "_runtime")
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, prefix + uuid.uuid4().hex)
    os.makedirs(path)
    return path


class HelperTests(unittest.TestCase):
    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename('a<b>c:"d/e\\f|g?h*i'), "a_b_c__d_e_f_g_h_i")
        self.assertEqual(sanitize_filename("  ...  "), "untitled")
        self.assertEqual(sanitize_filename("CON"), "_CON")
        self.assertEqual(sanitize_filename("name", 4), "name")
        self.assertEqual(len(sanitize_filename("x" * 300, 120)), 120)

    def test_output_stem_single_page(self):
        info = {"title": "一个视频", "pages": [{"page": 1, "part": "一个视频"}]}
        page = info["pages"][0]
        self.assertEqual(build_output_stem(info, page), "一个视频")
        self.assertEqual(
            build_output_stem(info, page, is_preview=True), "一个视频（试看）",
        )

    def test_output_stem_multi_page(self):
        info = {
            "title": "系列课程",
            "pages": [
                {"page": 1, "part": "系列课程"},
                {"page": 2, "part": "第二课"},
            ],
        }
        self.assertEqual(
            build_output_stem(info, info["pages"][0]), "系列课程 - P1",
        )
        self.assertEqual(
            build_output_stem(info, info["pages"][1]), "系列课程 - P2 第二课",
        )

    def test_quality_label(self):
        self.assertEqual(quality_label(80), "1080P 高清")
        self.assertEqual(quality_label("64"), "720P 高清")
        self.assertEqual(quality_label(9999), "未知清晰度")
        self.assertEqual(quality_label(None), "未知清晰度")

    def test_find_page(self):
        pages = [{"page": 1, "cid": 1}, {"page": 3, "cid": 3}]
        self.assertEqual(find_page(pages, 3)["cid"], 3)
        with self.assertRaises(Exception):
            find_page(pages, 2)

    def test_extract_urls_dedup_and_backup(self):
        entry = {
            "baseUrl": "http://a/v",
            "backupUrl": ["http://b/v", "http://a/v", "", None],
            "base_url": "http://c/v",
        }
        self.assertEqual(
            extract_urls(entry),
            ["http://a/v", "http://c/v", "http://b/v"],
        )
        self.assertEqual(extract_urls({"url": "http://x"}), ["http://x"])
        self.assertEqual(extract_urls({}), [])

    def test_select_dash_streams_prefers_requested_quality_and_avc(self):
        dash = {
            "video": [
                {"id": 32, "codecid": 7, "baseUrl": "http://cdn/v32"},
                {"id": 80, "codecid": 12, "baseUrl": "http://cdn/v80-hevc"},
                {"id": 80, "codecid": 7, "baseUrl": "http://cdn/v80-avc"},
                {"id": 80, "codecid": 13, "baseUrl": "http://cdn/v80-av1"},
            ],
            "audio": [
                {"id": 30216, "baseUrl": "http://cdn/a16"},
                {"id": 30280, "baseUrl": "http://cdn/a80"},
            ],
        }
        video, audio = select_dash_streams(dash, 80)
        self.assertEqual(video["baseUrl"], "http://cdn/v80-avc")
        self.assertEqual(audio["id"], 30280)

        video, _audio = select_dash_streams(dash, 64)
        self.assertEqual(video["id"], 32)

        video, _audio = select_dash_streams(dash, 127)
        self.assertEqual(video["id"], 80)
        self.assertEqual(video["codecid"], 7)

        only_high = {"video": [{"id": 80, "codecid": 12, "baseUrl": "http://cdn/v"}]}
        video, audio = select_dash_streams(only_high, 64)
        self.assertEqual(video["id"], 80)
        self.assertIsNone(audio)

    def test_select_dash_streams_missing_video(self):
        with self.assertRaises(Exception):
            select_dash_streams({"audio": []}, 80)

    def test_unique_path(self):
        tmp = _make_test_dir()
        try:
            path = os.path.join(tmp, "视频.mp4")
            with open(path, "wb") as f:
                f.write(b"x")
            self.assertEqual(unique_path(path), os.path.join(tmp, "视频 (2).mp4"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class DownloadVideoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = _make_test_dir("video_")
        self.out_dir = os.path.join(self.tmp, "out")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _FileHandler)
        self.server.files = {}
        self.thread = threading.Thread(
            target=self.server.serve_forever, daemon=True,
        )
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_source_media(self):
        ffmpeg = get_ffmpeg()
        video_path = os.path.join(self.tmp, "source_video.mp4")
        audio_path = os.path.join(self.tmp, "source_audio.m4a")
        video_cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "color=c=blue:s=64x64:d=1:r=10",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", video_path,
        ]
        audio_cmd = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:a", "aac", audio_path,
        ]
        for cmd in (video_cmd, audio_cmd):
            subprocess.run(cmd, check=True, capture_output=True, timeout=60)
        with open(video_path, "rb") as f:
            video_bytes = f.read()
        with open(audio_path, "rb") as f:
            audio_bytes = f.read()
        return video_bytes, audio_bytes

    @unittest.skipUnless(
        tool_available(get_ffmpeg()) and tool_available(get_ffprobe()),
        "需要本机 FFmpeg/ffprobe",
    )
    def test_dash_download_merges_to_mp4(self):
        video_bytes, audio_bytes = self._make_source_media()
        self.server.files = {"/video.m4s": video_bytes, "/audio.m4s": audio_bytes}
        page = {"cid": 111, "page": 1, "part": "正片", "duration": 1}
        info = {
            "bvid": "BV1test",
            "title": "DASH 测试视频",
            "is_upower_exclusive": False,
            "pages": [page],
        }
        play = {
            "quality": 80,
            "dash": {
                "video": [{
                    "id": 80, "codecid": 7, "baseUrl": self.base + "/video.m4s",
                }],
                "audio": [{
                    "id": 30280, "baseUrl": self.base + "/audio.m4s",
                }],
            },
        }
        events = []
        with mock.patch(
            "bilibili.download.get_playurl_dash", return_value=play,
        ) as dash_mock, mock.patch(
            "bilibili.download.get_playurl_html5",
            side_effect=AssertionError("已登录应优先使用 DASH"),
        ):
            result = download_video(
                FakeClient(logged_in=True), info, page, 80, self.out_dir,
                progress_cb=events.append,
                ffmpeg_bin=get_ffmpeg(), ffprobe_bin=get_ffprobe(),
            )
        self.assertEqual(dash_mock.call_count, 1)
        self.assertEqual(result["quality"], 80)
        self.assertEqual(result["quality_label"], "1080P 高清")
        self.assertEqual(result["channel"], "DASH")
        self.assertFalse(result["is_preview"])
        self.assertTrue(os.path.isfile(result["path"]))
        self.assertTrue(result["path"].endswith(".mp4"))
        self.assertGreater(result["size"], 0)
        self.assertGreater(probe_duration(result["path"], get_ffprobe()), 0.5)
        self.assertIn("视频", [event["phase"] for event in events])
        self.assertIn("音频", [event["phase"] for event in events])
        self.assertIn("合并", [event["phase"] for event in events])
        self.assertIn("完成", [event["phase"] for event in events])
        leftovers = [
            name for name in os.listdir(self.out_dir) if name.startswith(".bparse_")
        ]
        self.assertEqual(leftovers, [])

    def test_anonymous_charging_video_marks_preview(self):
        data = b"preview-bytes" * 1000
        self.server.files = {"/preview.mp4": data}
        page = {"cid": 222, "page": 1, "part": "正片", "duration": 100}
        info = {
            "bvid": "BV1preview",
            "title": "充电专属测试",
            "is_upower_exclusive": True,
            "pages": [page],
        }
        play = {
            "quality": 64,
            "durl": [{
                "url": self.base + "/preview.mp4",
                "size": len(data),
                "length": 25000,
            }],
        }
        with mock.patch(
            "bilibili.download.get_playurl_html5", return_value=play,
        ) as html5_mock, mock.patch(
            "bilibili.download.get_playurl_dash",
            side_effect=AssertionError("免登录 html5 成功后不应请求 DASH"),
        ):
            result = download_video(
                FakeClient(logged_in=False), info, page, 127, self.out_dir,
                ffmpeg_bin=get_ffmpeg(), ffprobe_bin=get_ffprobe(),
            )
        self.assertEqual(html5_mock.call_args.kwargs.get("qn"), 64)
        self.assertTrue(result["is_preview"])
        self.assertIn("试看", result["warning"])
        self.assertIn("充电", result["warning"])
        self.assertEqual(result["channel"], "HTML5")
        self.assertTrue(result["path"].endswith("（试看）.mp4"))
        with open(result["path"], "rb") as f:
            self.assertEqual(f.read(), data)

    def test_html5_failure_falls_back_to_dash_durl(self):
        data = b"fallback-bytes" * 1000
        self.server.files = {"/fallback.mp4": data}
        page = {"cid": 333, "page": 1, "part": "", "duration": 25}
        info = {
            "bvid": "BV1fallback",
            "title": "兜底测试",
            "is_upower_exclusive": False,
            "pages": [page],
        }
        play = {
            "quality": 64,
            "durl": [{
                "url": self.base + "/fallback.mp4",
                "size": len(data),
                "length": 25000,
            }],
        }
        from bilibili.client import BiliApiError

        with mock.patch(
            "bilibili.download.get_playurl_html5",
            side_effect=BiliApiError(-404, "html5 不可用"),
        ), mock.patch(
            "bilibili.download.get_playurl_dash", return_value=play,
        ) as dash_mock:
            result = download_video(
                FakeClient(logged_in=False), info, page, 64, self.out_dir,
                ffmpeg_bin=get_ffmpeg(), ffprobe_bin=get_ffprobe(),
            )
        self.assertEqual(dash_mock.call_count, 1)
        self.assertFalse(result["is_preview"])
        self.assertEqual(result["channel"], "整段 MP4")
        self.assertTrue(os.path.isfile(result["path"]))


if __name__ == "__main__":
    unittest.main()
