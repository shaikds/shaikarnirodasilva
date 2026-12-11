import http.server
import threading
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf


class _RangeHandler(http.server.SimpleHTTPRequestHandler):
    """Static files with HTTP Range support (for resume tests)."""

    def log_message(self, *a):
        pass

    def send_head(self):
        rng = self.headers.get("Range")
        path = Path(self.translate_path(self.path))
        if not rng or not path.is_file():
            if self.command == "HEAD" and path.is_file():
                self.send_response(200)
                self.send_header("Content-Length", str(path.stat().st_size))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                return None
            return super().send_head()
        data = path.read_bytes()
        first, _, last = rng.split("=")[1].partition("-")
        start = int(first)
        end = min(int(last), len(data) - 1) if last else len(data) - 1
        self.send_response(206)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Content-Range", f"bytes {start}-{end}/{len(data)}")
        self.end_headers()
        import io
        return io.BytesIO(data[start:end + 1])


@pytest.fixture
def http_dir(tmp_path):
    """Serve tmp_path/'srv' over HTTP; yields (dir, base_url)."""
    srv_dir = tmp_path / "srv"
    srv_dir.mkdir()
    handler = lambda *a, **k: _RangeHandler(*a, directory=str(srv_dir), **k)  # noqa: E731
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    yield srv_dir, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def write_wav():
    def _write(path: Path, seconds: float = 0.5, sr: int = 16000, channels: int = 1):
        path.parent.mkdir(parents=True, exist_ok=True)
        x = 0.1 * np.random.default_rng(0).standard_normal((int(seconds * sr), channels)).astype("float32")
        sf.write(path, x, sr)
        return path
    return _write
