import os
import shutil
import threading
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from downloader import (
    DownloadCancelled,
    DownloadError,
    download_stream,
)


class _RangeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, _format, *_args):
        return

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        headers = {key.lower(): value for key, value in self.headers.items()}
        self.server.requests.append((path, headers))

        if path == "/fail":
            self.send_response(500)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if path != "/file.bin":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        data = self.server.data
        range_header = headers.get("range")
        if range_header and not self.server.ignore_range:
            try:
                start = int(range_header.split("=", 1)[1].split("-", 1)[0])
            except (IndexError, ValueError):
                start = 0
            if start >= len(data):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(data)}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            chunk = data[start:]
            self.send_response(206)
            self.send_header(
                "Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}",
            )
            self.send_header("Content-Length", str(len(chunk)))
            self.end_headers()
            self.wfile.write(chunk)
            return

        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def _make_test_dir():
    base = os.path.join(os.path.dirname(__file__), "_runtime")
    os.makedirs(base, exist_ok=True)
    path = os.path.join(base, "dl_" + uuid.uuid4().hex)
    os.makedirs(path)
    return path


class DownloaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = _make_test_dir()
        self.data = bytes(range(256)) * 4096  # 1 MiB
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
        self.server.data = self.data
        self.server.ignore_range = False
        self.server.requests = []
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

    def test_full_download(self):
        out_path = os.path.join(self.tmp, "full.bin")
        progress = []
        download_stream(
            self.base + "/file.bin", out_path,
            expected_size=len(self.data),
            progress_cb=lambda done, total: progress.append((done, total)),
            chunk_size=8192,
        )
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertEqual(progress[-1], (len(self.data), len(self.data)))
        self.assertEqual(progress[0], (0, len(self.data)))

    def test_resume_from_partial_file(self):
        out_path = os.path.join(self.tmp, "resume.bin")
        with open(out_path, "wb") as f:
            f.write(self.data[:12345])
        download_stream(
            self.base + "/file.bin", out_path,
            expected_size=len(self.data), chunk_size=8192,
        )
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertEqual(len(self.server.requests), 1)
        self.assertEqual(
            self.server.requests[0][1].get("range"), "bytes=12345-",
        )

    def test_server_ignoring_range_does_not_duplicate_data(self):
        out_path = os.path.join(self.tmp, "ignored_range.bin")
        with open(out_path, "wb") as f:
            f.write(self.data[:12345])
        self.server.ignore_range = True
        download_stream(
            self.base + "/file.bin", out_path,
            expected_size=len(self.data), chunk_size=8192,
        )
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertEqual(len(self.server.requests), 1)

    def test_backup_url_is_used_after_failure(self):
        out_path = os.path.join(self.tmp, "backup.bin")
        download_stream(
            [self.base + "/fail", self.base + "/file.bin"], out_path,
            expected_size=len(self.data), retries=1, chunk_size=8192,
        )
        with open(out_path, "rb") as f:
            self.assertEqual(f.read(), self.data)
        self.assertEqual(
            [path for path, _headers in self.server.requests],
            ["/fail", "/file.bin"],
        )

    def test_incomplete_download_raises(self):
        out_path = os.path.join(self.tmp, "incomplete.bin")
        with self.assertRaises(DownloadError):
            download_stream(
                self.base + "/file.bin", out_path,
                expected_size=len(self.data) + 100, retries=1, chunk_size=8192,
            )

    def test_all_failures_raise(self):
        out_path = os.path.join(self.tmp, "fail.bin")
        with self.assertRaises(DownloadError):
            download_stream(
                self.base + "/fail", out_path, retries=1,
            )

    def test_cancel_interrupts_download(self):
        out_path = os.path.join(self.tmp, "cancel.bin")
        cancel_event = threading.Event()

        def on_progress(done, _total):
            if done > 0:
                cancel_event.set()

        with self.assertRaises(DownloadCancelled):
            download_stream(
                self.base + "/file.bin", out_path,
                expected_size=len(self.data),
                progress_cb=on_progress,
                cancel_event=cancel_event,
                chunk_size=4096,
            )


if __name__ == "__main__":
    unittest.main()
