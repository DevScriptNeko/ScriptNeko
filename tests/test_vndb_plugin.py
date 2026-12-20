"""Real HTTP/SDK/core integration; only synthetic cached VNDB transport data."""
from copy import deepcopy
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from PIL import Image
import test_plugin_app as fixture
from fixture_data import insert_entry
from scriptneko.sdk import TranslationResponse
from scriptneko.sdk import Invocation, PluginError
from plugins.vndb.import_plan import Reviews, source_snapshot


class FakeResponse:
    status_code = 200

    def __init__(self, body, mime="application/json"):
        self.body, self.headers = body, {"Content-Type": mime}

    def iter_content(self, size):
        yield self.body

    def close(self):
        pass


class VndbPluginTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.client, self.member, self.second = [self.runtime.app.test_client() for _ in range(3)]
        fixture.authenticate(self.client)
        fixture.authenticate(self.member, admin=False)
        fixture.authenticate(self.second)
        self.pid = fixture.project_id()
        self.base = "/api/v1/projects/" + self.pid
        self.url = self.base + "/plugins/vndb/actions/"
        self.global_url = "/api/v1/plugins/vndb/actions/"
        self.calls = []
        with fixture.data().connection() as connection:
            insert_entry(connection, "Fixture", "script.json", unit_id="one", source_text="Hello", speaker="Alice")
        self.runtime.config.update({"PLUGINS": {"vndb": {"enabled": True}}})
        manager = self.runtime.plugins
        manager.load("vndb")
        module = sys.modules[manager.namespace + "_vndb.kana_client"]
        self.enterContext(patch.object(module._REQUEST_BUDGET, "wait", return_value=None))
        self.enterContext(patch.object(module._IMAGE_BUDGET, "wait", return_value=None))
        self.enterContext(patch("requests.request", side_effect=self.transport))
        # A missed mock must fail loudly instead of reaching the real service.
        for target in ("socket.create_connection", "socket.socket.connect", "socket.socket.connect_ex"):
            self.enterContext(patch(target, side_effect=AssertionError("No live network in VNDB tests")))
        image = BytesIO()
        Image.new("RGB", (3, 2), "red").save(image, "PNG")
        self.picture = image.getvalue()
        self.image = dict(id="ch1", url="https://t.vndb.org/ch/01/1.jpg", dims=[3, 2],
                          sexual=0, violence=0, votecount=1)

    def transport(self, method, url, **options):
        self.calls.append((method, url, deepcopy(options.get("json"))))
        if url == self.image["url"]:
            return FakeResponse(self.picture, "image/png")
        if url.endswith("/vn"):
            rows = [dict(id="v1", title="Synthetic VN", alttitle=None, titles=[], olang="ja",
                         description="An approved setting.", image=self.image)]
        elif url.endswith("/character"):
            rows = [dict(id="c1", name="Alice", original="アリス", aliases=[], description="Quiet speaker.",
                         gender=["f", "f"], sex=["f", "f"], image=self.image,
                         vns=[dict(id="v1", role="primary", spoiler=0, release=None)])]
        elif url.endswith("/release"):
            rows = []
        else:
            self.fail("Unexpected offline request: " + url)
        return FakeResponse(json.dumps(dict(more=False, results=rows)).encode())

    def action(self, name, payload=None, client=None):
        endpoint = self.global_url if name in {"lookup", "image"} else self.url
        return (client or self.client).post(endpoint + name, json={"payload": payload or {}})

    def lookup(self):
        response = self.action("lookup", {"identifier": "v1", "include_descriptions": True})
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["result"]

    def preview(self, lookup):
        response = self.action("preview", dict(lookup_id=lookup["lookup_id"], include_cover=True,
                              include_portraits=True, include_story_context=True, glossary_names=True,
                              characters=[dict(source_id="c1", selected=True, speakers=["Alice"], gender="F",
                                               desc=lookup["characters"][0]["description"])]))
        self.assertEqual(response.status_code, 200, response.json)
        return response.json["result"]

    def test_review_apply_cache_context_and_disabled_plugin_retains_data(self):
        before = self.client.get(self.base + "/configuration").json
        lookup = self.lookup()
        self.assertEqual(len(self.calls), 3)
        self.assertTrue(self.lookup()["cache"]["cached"])
        self.assertEqual(len(self.calls), 3)
        preview = self.preview(lookup)
        self.assertEqual(self.client.get(self.base + "/configuration").json, before)
        self.assertEqual(len(self.calls), 4)  # Cover and portrait share one cached image.
        operation = uuid4().hex
        response = self.action("apply", dict(preview_id=preview["preview_id"], operation_id=operation))
        self.assertEqual(response.status_code, 200, response.json)
        saved = response.json["result"]
        self.assertEqual(self.action("apply", dict(preview_id=preview["preview_id"], operation_id=operation)).json, response.json)
        self.assertEqual(saved["characters"][0]["external_refs"], [{"namespace": "vndb", "id": "c1"}])
        self.assertEqual(saved["characters"][0]["speakers"], ["Alice"])
        self.assertEqual(saved["story_context"], "An approved setting.")
        cid = saved["characters"][0]["id"]
        self.assertEqual(self.client.get(self.base + "/characters/" + cid + "/portrait/content").data, self.picture)
        self.assertEqual(self.client.get(self.base + "/cover/content").data, self.picture)
        self.assertEqual(self.client.get(self.base + "/speakers").json["speakers"][0]["character_id"], cid)
        with patch.object(self.runtime.plugins, "generate", return_value=TranslationResponse("editor_line::Witaj")) as generate:
            translated = self.client.post(self.base + "/translation-suggestions", json={"source": "Hello", "speaker": "Alice", "provider": "deepseek"})
            self.assertEqual(translated.status_code, 200, translated.json)
            request = generate.call_args.args[1]
            self.assertIn("Quiet speaker.", request.system)
            self.assertIn("An approved setting.", request.system)
            self.assertIn("SPEAKER_FEMALE", request.user)
        self.runtime.config.update({"PLUGINS": {"vndb": {"enabled": False}}})
        self.assertEqual(self.action("state").status_code, 404)
        self.assertEqual(self.client.get(self.base + "/configuration").json["characters"][0]["id"], cid)
        self.assertEqual(len(self.calls), 4)

    def test_global_lookup_is_project_independent_and_prepare_remaps_without_requests(self):
        self.assertEqual(self.action("lookup", {"identifier": "v1"}, self.member).status_code, 403)
        self.assertEqual(self.calls, [])
        lookup = self.lookup()
        self.assertEqual(lookup["mapping"], {"proposals": [], "ambiguous": [], "unmatched": []})
        self.assertEqual(lookup["characters"][0]["gender_hint"], "F")
        self.assertIn('"title": "Synthetic VN"', lookup["suggested_prompt"])
        self.assertIn('"description": "An approved setting."', lookup["suggested_prompt"])
        prepared = self.action("prepare", {"lookup_id": lookup["lookup_id"]})
        self.assertEqual(prepared.status_code, 200, prepared.json)
        self.assertEqual(prepared.json["result"]["lookup_id"], lookup["lookup_id"])
        self.assertEqual(prepared.json["result"]["mapping"]["proposals"],
                         [{"speaker": "Alice", "source_id": "c1", "kind": "exact"}])
        self.assertEqual(source_snapshot(lookup), source_snapshot(prepared.json["result"]))
        other = self.runtime.projects.create(1, dict(name="Other", folder="Other", templates=["fixture"]))["id"]
        cross = self.client.post("/api/v1/projects/" + other + "/plugins/vndb/actions/prepare", json={
            "payload": dict(lookup_id=lookup["lookup_id"])})
        self.assertEqual(cross.status_code, 200, cross.json)
        self.assertEqual(cross.json["result"]["mapping"], {"proposals": [], "ambiguous": [], "unmatched": []})
        invalid_binding = self.client.post("/api/v1/projects/" + other + "/plugins/vndb/actions/preview", json={
            "payload": dict(lookup_id=lookup["lookup_id"], characters=[
                dict(source_id="c1", selected=True, speakers=["Alice"])])})
        self.assertEqual((invalid_binding.status_code, invalid_binding.json["code"]), (400, "input"))
        # No project-scoped alias remains for global actions.
        alias = self.client.post(self.url + "lookup", json={"payload": {"identifier": "v1"}})
        self.assertEqual((alias.status_code, alias.json["code"]), (400, "invalid"))
        invalid = self.action("lookup", {"identifier": "https://localhost/private"})
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(len(self.calls), 3)

    def test_global_image_uses_actor_review_and_cache_without_project(self):
        lookup = self.lookup()
        result = self.action("image", {"lookup_id": lookup["lookup_id"], "source_id": "cover"})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json["result"]["mime"], "image/webp")
        self.assertEqual(len(self.calls), 4)
        repeated = self.action("image", {"lookup_id": lookup["lookup_id"], "source_id": "c1"})
        self.assertEqual(repeated.json, result.json)
        self.assertEqual(len(self.calls), 4)

    def test_image_preview_uses_small_profiles_and_original_import_cache(self):
        output = BytesIO()
        Image.new('RGB', (1200, 600), 'purple').save(output, 'PNG')
        self.picture = output.getvalue()
        self.image['dims'] = [1200, 600]
        lookup = self.lookup()
        for source_id, size in (('cover', (640, 320)), ('c1', (256, 128))):
            result = self.action('image', dict(lookup_id=lookup['lookup_id'], source_id=source_id))
            self.assertEqual(result.status_code, 200, result.json)
            data = b64decode(result.json['result']['data'])
            self.assertEqual(result.json['result']['sha256'], sha256(data).hexdigest())
            with Image.open(BytesIO(data)) as image:
                self.assertEqual(image.size, size)
        self.assertEqual(len(self.calls), 4)
        preview = self.preview(lookup)
        applied = self.action('apply', dict(preview_id=preview['preview_id'], operation_id=uuid4().hex))
        self.assertEqual(applied.status_code, 200, applied.json)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.client.get(self.base + '/cover/content').data, self.picture)
        character = applied.json['result']['characters'][0]
        self.assertEqual(self.client.get(self.base + '/characters/' + character['id'] + '/portrait/content').data, self.picture)

    def test_public_thumbnail_service_requires_grant_admin_action_and_valid_scope(self):
        context = self.runtime.plugins.load('vndb')
        # The public facade rechecks authority even after action admission.
        for invocation, code in (
            (Invocation(actor_id=1), 'context'),
            (Invocation(actor_id=2, surface='action', readonly=False), 'forbidden'),
            (Invocation(actor_id=1, project_id='0' * 32, surface='action', readonly=False), 'not_found'),
        ):
            with self.runtime.plugins.operation('vndb', invocation=invocation), self.assertRaises(PluginError) as error:
                context.host.enrichment.image_thumbnail(self.picture)
            self.assertEqual(error.exception.code, code)
        with self.runtime.plugins.operation('vndb', invocation=Invocation(actor_id=1, surface='action', readonly=False)):
            for data, profile in ((b'<svg/>', 'portrait'), (self.picture, '../bad'), (b'', 'cover')):
                with self.assertRaises(PluginError):
                    context.host.enrichment.image_thumbnail(data, profile)
            with patch.object(context.host, '_grants', frozenset()), self.assertRaises(PluginError) as error:
                context.host.enrichment.image_thumbnail(self.picture)
            self.assertEqual(error.exception.code, 'capability')
    def test_lookup_defaults_include_all_metadata_and_allow_explicit_exclusions(self):
        result = self.action('lookup', {'identifier': 'v1'})
        self.assertEqual(result.status_code, 200, result.json)
        self.assertEqual(result.json['result']['characters'][0]['aliases'], ['アリス'])
        self.assertEqual(result.json['result']['characters'][0]['description'], 'Quiet speaker.')
        self.assertEqual(result.json['result']['game']['description'], 'An approved setting.')
        excluded = self.action('lookup', {'identifier': 'v1', 'include_aliases': False,
            'include_descriptions': False, 'include_spoilers': False})
        self.assertEqual(excluded.status_code, 200, excluded.json)
        self.assertEqual(excluded.json['result']['characters'][0]['aliases'], [])
        self.assertEqual(excluded.json['result']['characters'][0]['description'], '')
        self.assertEqual(excluded.json['result']['game']['description'], '')
        self.assertEqual(len(self.calls), 3)

    def test_admin_panel_is_not_bootstrapped_for_project_members(self):
        fixture.data().grant(2, 'Fixture', 1)
        for client, expected in ((self.client, True), (self.member, False)):
            response = client.get('/editor/Fixture/')
            self.assertEqual(response.status_code, 200)
            bootstrap = re.search(r'id="scriptneko-plugin-bootstrap"[^>]*>(.*?)</script>', response.text, re.S)
            self.assertIsNotNone(bootstrap)
            plugins = json.loads(bootstrap[1])["plugins"]
            self.assertEqual(any(row['id'] == 'vndb' for row in plugins), expected)

    def test_invalid_selection_never_fetches_images(self):
        lookup = self.lookup()
        response = self.action('preview', dict(lookup_id=lookup['lookup_id'], include_portraits=True,
            characters=[dict(source_id='c1', selected=True, speakers=['Alice'], selected_fields=['unknown'])]))
        self.assertEqual((response.status_code, response.json['code']), (400, 'input'))
        self.assertEqual(len(self.calls), 3)

    def test_explicit_gender_field_uses_source_hint_without_overriding_neutral_choice(self):
        lookup = self.lookup()
        for selection, expected in (
            ({'selected_fields': ['gender']}, 'F'),
            ({'selected_fields': ['gender'], 'gender': 'N'}, 'N'),
            ({}, 'N'),  # No selected gender field must not expand the import.
        ):
            with self.subTest(selection=selection):
                response = self.action('preview', dict(lookup_id=lookup['lookup_id'],
                    characters=[dict(source_id='c1', selected=True, speakers=['Alice'], **selection)]))
                self.assertEqual(response.status_code, 200, response.json)
                self.assertEqual(response.json['result']['characters'][0]['gender'], expected)
        self.assertEqual(len(self.calls), 3)

    def test_preview_is_rejected_after_another_editor_changes_configuration(self):
        preview = self.preview(self.lookup())
        before = self.second.get(self.base + "/configuration").json
        changed = self.second.patch(self.base + "/configuration", json={"revision": before["revision"], "story_context": "Local change"})
        self.assertEqual(changed.status_code, 200, changed.json)
        rejected = self.action("apply", dict(preview_id=preview["preview_id"], operation_id=uuid4().hex))
        self.assertEqual((rejected.status_code, rejected.json["code"]), (400, "conflict"))
        self.assertEqual(self.client.get(self.base + "/configuration").json["characters"], [])


class ReviewSnapshotTests(unittest.TestCase):
    def test_corrupt_expired_and_other_actor_reviews_require_a_new_lookup(self):
        actor = SimpleNamespace(project_id='a' * 32, actor_id=1)
        with tempfile.TemporaryDirectory() as directory:
            reviews = Reviews(directory, clock=lambda: 1000)
            identity = reviews.save(actor, {'source': 'synthetic'})
            self.assertEqual(reviews.read(actor, identity), {'source': 'synthetic'})
            another_project = SimpleNamespace(project_id='b' * 32, actor_id=1)
            global_scope = SimpleNamespace(project_id=None, actor_id=1)
            self.assertEqual(reviews.read(another_project, identity), {'source': 'synthetic'})
            self.assertEqual(reviews.read(global_scope, identity), {'source': 'synthetic'})
            other = SimpleNamespace(project_id=actor.project_id, actor_id=2)
            with self.assertRaises(PluginError) as caught:
                reviews.read(other, identity)
            self.assertEqual(caught.exception.code, 'review_expired')
            for record in ([], None, {'expires_at': float('nan')},
                           dict(actor_id=1, expires_at=2000),
                           dict(actor_id=1, expires_at=999, result={}),
                           dict(project_id=actor.project_id, actor_id=1, expires_at=2000, result={})): 
                (Path(directory) / (identity + '.json')).write_text(json.dumps(record), encoding='utf-8')
                with self.assertRaises(PluginError) as caught:
                    reviews.read(actor, identity)
                self.assertEqual(caught.exception.code, 'review_expired')
