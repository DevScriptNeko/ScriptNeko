"""Exercise opt-in target fields and font-aware SCR via the editor and export API."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import struct
from uuid import uuid4
from zipfile import ZipFile

from plugin_admin_helpers import post_settings
import test_plugin_app as fixture


ROOT = Path(__file__).parents[1]


def _ok(response, status=200):
    assert response.status_code == status, response.json
    return response.json


def test_target_fields_and_scr_are_distinct(tmp_path):
    shutil.copytree(ROOT / "plugins/engines/vn_rugp", tmp_path / "vn_rugp",
                    ignore=shutil.ignore_patterns("__pycache__"))
    with fixture.application_fixture(plugin_root=tmp_path) as app:
        client = app.test_client()
        fixture.authenticate(client)
        _ok(post_settings(client, "/api/v1/settings/plugins/vn_rugp", json={"enabled": True}))
        for recipe in ("mlt-en", "scr-latin"):
            spec = json.loads((ROOT / "examples/muvluv" / (recipe + ".json")).read_bytes())
            _ok(client.post("/api/v1/recipes", json={"recipe": spec, "operation_id": uuid4().hex,
                                                   "revision": None}))
            project = _ok(client.post("/api/v1/projects", json={
                "folder": recipe, "name": recipe, "templates": [spec["name"]],
                "source_locale": "en", "target_locale": "tr",
            }), 201)
            path = app.extensions["scriptneko"].paths.projects / recipe / ("a" + spec["file_extension"])
            if recipe == "mlt-en":
                raw = b"SCR 1 UTF-8\n2\n[1|en] Morning\n[2|en] Hello\n"
            else:
                raw = struct.pack("<4s8I", b"SCR\0", 11, 2, 36, 7, 1, 44, 5, 2) + b"Morning\0Hello\0"
            path.write_bytes(raw)
            _check_editor(client, project["id"], path, raw)


def _check_editor(client, project, path, raw):
    folder = path.parent.name
    base = f"/api/v1/projects/{project}/import-plans"

    def preview():
        return _ok(client.post(base, json={"source_key": path.name}))["plan"]

    def download():
        with client.get(fixture.export_url(folder)) as response:
            assert response.status_code == 200
            with ZipFile(BytesIO(response.data)) as archive:
                return archive.read(path.name)

    def save(row, value):
        _ok(fixture.patch_entry(client, folder, {"id": row["id"], "expected_revision": row["revision"],
                                                 "operation_id": uuid4().hex, "content": value}))

    plan = preview()
    assert len(plan["changes"]) == 2
    _ok(client.post(base + "/" + plan["id"] + "/apply",
                    json={"choices": {c["key"]: "import" for c in plan["changes"]}}))
    assert download() == raw
    first, second = _ok(client.get(fixture.dialogue_query_url(folder, "entries", path.name)))["dialogues"]
    assert first["target_text"] is None and second["target_text"] is None
    save(first, "İğne łąka")
    changed = download()
    assert path.read_bytes() == raw and preview()["changes"] == []
    if path.suffix == ".mlt":
        assert changed.count(b"|ru]") == 1 and "İğne łąka".encode() in changed
        assert b"[2|ru]" not in changed
        save(second, "Hello")  # Explicit source-identical translation, distinct from absence.
        assert b"[2|ru] Hello" in download() and preview()["changes"] == []
    else:
        assert changed.endswith(bytes.fromhex("f2e3 f2dc") + b"ne " + bytes.fromhex("f2cc f2c9") + b"ka\0Hello\0")
