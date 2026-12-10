import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.app import create_app  # noqa: E402
from server.config import WorkbenchConfig  # noqa: E402
from server.github import GitHub  # noqa: E402


@pytest.fixture()
def data_dir(tmp_path):
    return tmp_path / "data"


@pytest.fixture()
def config(data_dir):
    env = {
        "WB_DATA_DIR": str(data_dir),
        "WB_REPO": "",
        "WB_BRIDGE_DIR": "",
        "GITHUB_TOKEN": "",
    }
    return WorkbenchConfig.load(data_dir=data_dir, env=env)


@pytest.fixture()
def app(config):
    return create_app(config, github=GitHub(use_gh=False))


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def sample():
    return json.loads((ROOT / "workbench" / "data.json").read_text(encoding="utf-8"))


class FakeGitHub:
    """Small in-memory GitHub for live-mode tests."""

    available = True

    def __init__(self, files=None):
        self.files = dict(files or {})
        self.calls = []

    def list_files(self, slug, path, ref="main", refresh=False):
        prefix = path.rstrip("/") + "/"
        out = []
        for key in self.files:
            if key.startswith(prefix) and "/" not in key[len(prefix):]:
                out.append({"path": key, "name": key.split("/")[-1], "type": "file", "size": len(self.files[key])})
        return out

    def read_file(self, slug, path, ref="main", refresh=False):
        self.calls.append(("read", path))
        return self.files.get(path)

    def file_sha(self, slug, path, ref="main"):
        return "sha-" + path if path in self.files else None

    def put_file(self, slug, path, content, message, branch="main", sha=None):
        self.calls.append(("put", path))
        self.files[path] = content
        return {"content": {"path": path}}


@pytest.fixture()
def fake_github():
    return FakeGitHub()
