# SPDX-License-Identifier: GPL-3.0-only
"""Manual subtitle API using synthetic data and a disposable installation."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import unittest
import json
from jsonschema import Draft202012Validator
import test_plugin_app as fixture
from fixture_data import fixture_project_id


def contract(name, payload):
    schema = json.loads(
        (
            Path(__file__).resolve().parents[1] / "schemas/video-subtitles.openapi.json"
        ).read_text()
    )
    Draft202012Validator.check_schema(schema["components"]["schemas"][name])
    Draft202012Validator(
        {"$ref": "#/components/schemas/" + name, "components": schema["components"]}
    ).validate(payload)


def draft():
    return dict(
        name="movies/intro.webm",
        size=1256,
        fingerprint="b" * 64,
        duration_ms=3500,
        expected_revision=0,
        cues=[
            dict(start_ms=5, end_ms=2300, text="", source_text="Good day"),
            dict(start_ms=2400, end_ms=3500, text="Goodbye"),
        ],
        style=dict(
            fontSize=36,
            color="#ffffff",
            outlineColor="#000000",
            outline=2,
            alignment=2,
            bold=False,
        ),
    )


class VideoSubtitlesTests(unittest.TestCase):
    def setUp(self):
        plugins = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(fixture.application_fixture(plugin_root=plugins))
        self.runtime = fixture.application._get_current_object()
        self.admin = self.runtime.app.test_client()
        self.member = self.runtime.app.test_client()
        self.guest = self.runtime.app.test_client()
        fixture.authenticate(self.admin)
        fixture.authenticate(self.member, admin=False)
        self.pid = fixture_project_id(self.runtime, "Fixture")
        self.base = f"/api/v1/projects/{self.pid}/video-subtitles"

    def test_roundtrip_conflicts_validation_and_permissions(self):
        admin, member, url = self.admin, self.member, self.base
        self.assertEqual(self.guest.get(url).status_code, 401)
        self.assertEqual(
            admin.put(url, json=draft(), headers={"X-CSRF-Token": "wrong"}).status_code,
            403,
        )
        self.assertEqual(
            admin.put(
                url, data=b'{"name":"a","name":"b"}', content_type="application/json"
            ).status_code,
            400,
        )
        self.assertEqual(
            admin.put(
                url, data=b"x" * (4 * 1024**2 + 1), content_type="application/json"
            ).status_code,
            413,
        )
        for override in (
            dict(name="../file"),
            dict(size=True),
            dict(fingerprint="xxx"),
            dict(duration_ms=3499),
            dict(duration_ms=360000000),
            dict(style=draft()["style"] | dict(color="url(file)")),
            dict(cues=list(reversed(draft()["cues"]))),
            dict(cues=[dict(start_ms=0, end_ms=1, text=" ")]),
            dict(expected_revision=1.5),
            dict(file="xx"),
        ):
            with self.subTest(override=override):
                self.assertEqual(
                    admin.put(url, json=draft() | override).status_code, 400
                )
        response = admin.put(url, json=draft())
        self.assertEqual(response.status_code, 200, response.data)
        contract("Save", draft())
        contract("Detail", response.json)
        contract("Index", admin.get(url).json)
        first = response.json["track"]
        self.assertEqual(first["cues"], draft()["cues"])
        self.assertEqual(first["style"], draft()["style"])
        self.assertEqual(first["cue_count"], 2)
        item = url + "/" + first["id"]
        self.assertEqual(admin.get(item).json["track"], first)
        self.assertNotIn("cues", admin.get(url).json["tracks"][0])
        self.assertEqual(admin.put(url, json=draft()).status_code, 409)
        self.assertEqual(member.get(url).status_code, 403)
        with self.runtime.project_work(write=True) as work:
            other = work.projects.create(
                dict(name="Other", folder="Other", templates=[])
            )
            work.projects.grant(self.pid, 2, 1)
            work.projects.set_roles(self.pid, 2, [])
            work.connection.execute("DELETE FROM translator_user_roles WHERE user_id=2")
            work.commit()
        foreign = item.replace(self.pid, other.id)
        self.assertEqual(admin.get(foreign).status_code, 404)
        self.assertEqual(member.get(foreign).status_code, 403)
        self.assertFalse(member.get(url).json["can_edit"])
        self.assertEqual(member.get(item).json["track"], first)
        self.assertEqual(member.put(url, data="invalid").status_code, 403)
        self.assertEqual(
            member.delete(
                item, json=dict(expected_revision=first["revision"])
            ).status_code,
            403,
        )
        with self.runtime.project_work(write=True) as work:
            work.projects.set_roles(self.pid, 2, ["translator"])
            work.commit()
        self.assertTrue(member.get(url).json["can_edit"])
        data = draft()
        data["cues"][0]["text"] = "Translated"
        data["expected_revision"] = first["revision"]
        saved = member.put(url, json=data).json["track"]
        self.assertEqual(saved["id"], first["id"])
        self.assertGreater(saved["revision"], first["revision"])
        self.assertEqual(admin.put(url, json=data).status_code, 409)
        self.assertEqual(
            admin.delete(
                item, json=dict(expected_revision=first["revision"])
            ).status_code,
            409,
        )
        self.assertEqual(
            admin.delete(
                item, json=dict(expected_revision=saved["revision"])
            ).status_code,
            200,
        )
        self.assertEqual(admin.get(item).status_code, 404)
        self.assertEqual(admin.put(url, json=draft()).status_code, 200)
        self.assertEqual(member.put(url, json=data).status_code, 409)
        config = "/api/v1/settings/module-access/projects/" + self.pid
        policy = admin.get(config).json
        changed = admin.patch(
            config,
            json=dict(
                operation_id=uuid4().hex,
                revision=policy["revision"],
                modules=policy["modules"] | {"movies": False},
            ),
        )
        self.assertEqual(changed.status_code, 200, changed.data)
        self.assertEqual(admin.get(url).status_code, 403)
        self.assertEqual(member.get(url).status_code, 403)
        with self.runtime.project_work(write=True) as work:
            work.projects.retire(work.projects.get(self.pid))
            for table in (
                "project_video_subtitles",
                "project_video_subtitle_revisions",
            ):
                self.assertIsNone(
                    work.connection.execute(
                        f"SELECT 1 FROM {table} WHERE project_id=?", (self.pid,)
                    ).fetchone()
                )
            work.commit()

    def test_motion_roundtrip_validation_and_removal(self):
        first = dict(t=0, x=0, y=10000, scale=10, rotation=-360, opacity=0)
        last = dict(t=10000, x=10000, y=0, scale=500, rotation=360, opacity=100)
        motion = dict(layer=99, easing="smooth", keys=[first, last])
        data = draft()
        data["cues"][0]["motion"] = motion
        data["cues"][1]["motion"] = dict(layer=0, easing="linear", keys=[first])
        contract("Save", data)
        result = self.admin.put(self.base, json=data)
        self.assertEqual(result.status_code, 200, result.data)
        saved = result.json["track"]
        url = self.base + "/" + saved["id"]
        contract("Detail", result.json)
        self.assertEqual(self.admin.get(url).json["track"]["cues"], data["cues"])
        data["expected_revision"] = saved["revision"]

        invalid = [
            None,
            {},
            [],
            motion | dict(extra=True),
            motion | dict(easing="unsafe"),
            motion | dict(layer=-1),
            motion | dict(layer=100),
            motion | dict(layer=True),
            motion | dict(keys={}),
            motion | dict(keys=[]),
            motion | dict(keys=[None]),
            motion | dict(keys=[first, first]),
            motion | dict(keys=[last, first]),
            motion | dict(keys=[dict(first, t=i) for i in range(65)]),
        ]
        for change in (
            dict(t=-1),
            dict(t=10001),
            dict(t=1.5),
            dict(x=-1),
            dict(y=10001),
            dict(scale=9),
            dict(scale=501),
            dict(rotation=-361),
            dict(rotation=361),
            dict(opacity=-1),
            dict(opacity=101),
            dict(opacity=False),
            dict(url="bad"),
        ):
            invalid.append(motion | dict(keys=[first | change]))
        for candidate in invalid:
            with self.subTest(candidate=candidate):
                data["cues"][0]["motion"] = candidate
                response = self.admin.put(self.base, json=data)
                self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(self.admin.get(url).json["track"], saved)

        data["cues"][0]["motion"] = motion | dict(
            keys=[dict(first, t=i) for i in range(64)]
        )
        response = self.admin.put(self.base, json=data)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json["track"]["cues"], data["cues"])
        clean = draft() | dict(expected_revision=response.json["track"]["revision"])
        self.assertEqual(self.admin.put(self.base, json=clean).status_code, 200)
        self.assertEqual(self.admin.get(url).json["track"]["cues"], clean["cues"])

    def test_stream_is_pinned_and_admin_only(self):
        media = self.runtime.video_subtitles.media
        blob = b"\x00\x00\x00\x18ftypisom" + bytes(range(256))
        pin = sha256(blob).hexdigest()
        identity = uuid4().hex
        directory = media.imports._directory(identity)
        root = directory / "workspace"
        original = "originals/" + sha256(b"intro.mp4").hexdigest()[:16] + ".bin"
        path = root / original
        path.parent.mkdir(parents=True)
        path.write_bytes(blob)
        archive = dict(codec_id="fixture:standalone", version="1.0.0", config={})
        source = dict(
            name="intro.mp4",
            size=len(blob),
            sha256=pin,
            original_path=original,
            archive=archive,
        )
        profile = dict(
            profile_id="fixture:movies",
            version="1.0.0",
            name="Fixture",
            engine="Fixture",
            edition="Test",
            description="",
            sources=[
                dict(
                    name="intro.mp4",
                    archive=archive,
                    sha256=pin,
                    rules=[dict(kind="passthrough", pattern="*", codec=None)],
                )
            ],
        )
        context = dict(source_locale="ja", target_locale="en")
        manifest = dict(
            api_version=2,
            workspace_id=uuid4().hex,
            native_export_supported=False,
            profile=profile,
            sources=[source],
            assets=[],
            native_context=context,
        )
        (root / "workspace.json").write_text(json.dumps(manifest), encoding="utf-8")
        job = dict(
            import_id=identity,
            actor_id=1,
            state="ready",
            kind="import",
            project=dict(id=self.pid, folder="Fixture"),
            profile=profile,
            intent=dict(
                import_kinds=["dialogue", "image"],
                folder="Fixture",
                profile_id=profile["profile_id"],
                profile_version=profile["version"],
                sources=["intro.mp4"],
                files=[dict(name="intro.mp4", size=len(blob))],
                **context,
            ),
            inspection=dict(import_kinds=["dialogue", "image"], dialogue=0, image=0),
            input_fingerprints={"intro.mp4": dict(sha256=pin, size=len(blob))},
        )
        (directory / "job.json").write_text(json.dumps(job), encoding="utf-8")
        with self.runtime.project_work(write=True) as work:
            work.projects.grant(self.pid, 2, 1)
            work.projects.patch(self.pid, {"_game_assets_import": identity, **context})
            work.commit()
        videos = self.admin.get(self.base).json["videos"]
        self.assertEqual(len(videos), 1)
        contract("Video", videos[0])
        self.assertEqual(videos[0]["fingerprint"], pin)
        url = videos[0]["url"]
        self.assertEqual(self.member.get(self.base).json["videos"], [])
        self.assertEqual(self.member.get(url).status_code, 403)
        self.assertEqual(self.guest.get(url).status_code, 401)
        self.assertEqual(self.admin.head(url).content_length, len(blob))
        response = self.admin.get(url, headers={"Range": "bytes=2-10"})
        self.assertEqual(response.status_code, 206)
        self.assertEqual(response.headers["Content-Range"], f"bytes 2-10/{len(blob)}")
        self.assertEqual(response.data, blob[2:11])
        self.assertEqual(
            self.admin.get(url, headers={"Range": "bytes=-8"}).data, blob[-8:]
        )
        self.assertEqual(
            self.admin.get(url, headers={"Range": "bytes=1000-"}).status_code,
            416,
        )
        self.assertEqual(self.admin.get(url).data, blob)
        path.write_bytes(blob[:-1] + b"x")
        self.assertEqual(self.admin.get(url).status_code, 404)
        job["project"]["id"] = uuid4().hex
        (directory / "job.json").write_text(json.dumps(job), encoding="utf-8")
        self.assertEqual(self.admin.get(self.base).json["videos"], [])
        self.assertEqual(self.admin.get(url).status_code, 404)
