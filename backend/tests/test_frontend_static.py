from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import mount_frontend


def _client(tmp_path: Path) -> TestClient:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>INDEX</html>")
    (tmp_path / "assets" / "app-abc.js").write_text("console.log(1)")
    (tmp_path / "favicon.svg").write_text("<svg/>")
    (tmp_path.parent / "secret.txt").write_text("nope")
    app = FastAPI()

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    mount_frontend(app, tmp_path)
    return TestClient(app)


def test_spa_routes_and_assets(tmp_path: Path) -> None:
    c = _client(tmp_path)
    assert c.get("/api/health").json() == {"status": "ok"}

    r = c.get("/")
    assert r.status_code == 200 and "INDEX" in r.text and r.headers["cache-control"] == "no-cache"
    assert "INDEX" in c.get("/settings").text  # client-side route -> index.html

    r = c.get("/assets/app-abc.js")
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    assert c.get("/favicon.svg").text == "<svg/>"


def test_missing_api_and_assets_are_404_and_no_traversal(tmp_path: Path) -> None:
    c = _client(tmp_path)
    assert c.get("/api/does-not-exist").status_code == 404
    assert c.get("/assets/missing.js").status_code == 404
    r = c.get("/..%2Fsecret.txt")
    assert "nope" not in r.text
