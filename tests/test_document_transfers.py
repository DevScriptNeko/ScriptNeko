"""Reviewed import/export contracts against disposable application data."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData

import json
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile
from audit_import_pairs import suspect_pairs
from scriptneko.services.edits import Actor, EditError
from scriptneko.formats import FormatError
import test_plugin_app as fixture


class TransferTests(fixture.AppTestCase):
    def setUp(self):
        self.runtime = fixture.application._get_current_object()
        self.actor = Actor(user_id=1)
        self.project = fixture.project_id()
        self.source = self.runtime.paths.projects / "Fixture/a.json"
        self.write("Hello")

    def write(self, text, **extra):
        self.source.write_text(
            json.dumps(
                {"entries": [{"id": "54.660", "text": text, **extra}], "keep": 42}
            ),
            encoding="utf-8",
        )

    def preview(self):
        return self.runtime.transfers.preview(self.actor, self.project, {"source_key": "a.json"})

    def apply(self, plan, choice="import"):
        return self.runtime.transfers.apply(
            self.actor, self.project,
            plan["id"],
            {c["key"]: choice for c in plan["changes"]},
        )

    def test_preview_has_no_entry_writes_and_apply_retry_preserves_ids(self):
        plan = self.preview()
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture")), [])
        self.apply(plan)
        entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        self.apply(plan)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["id"], entry["id"])
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["revision"], 0)
        with self.assertRaises(EditError):
            self.apply(plan, "keep")

    def test_old_scalar_context_requires_preview_but_applied_receipt_still_retries(self):
        # V21 changes project metadata only. Never rewrite approvals or receipts.
        plan = self.preview()
        with self.runtime.edit_work(write=True) as work:
            old = dict(plan, context=plan['context'] | {'templates': 'fixture'})
            work.connection.execute('UPDATE document_import_plans SET payload=? WHERE id=?', (json.dumps(old), plan['id']))
            work.commit()
        with self.assertRaises(EditError) as error:
            self.apply(plan)
        self.assertEqual(error.exception.code, 'conflict')
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id('Fixture')), [])
        fresh = self.preview()
        self.assertNotEqual(fresh['id'], plan['id'])
        result = self.apply(fresh)
        with self.runtime.edit_work(write=True) as work:
            old = dict(fresh, context=fresh['context'] | {'templates': 'fixture'})
            work.connection.execute('UPDATE document_import_plans SET payload=? WHERE id=?', (json.dumps(old), fresh['id']))
            work.commit()
        self.assertEqual(self.apply(fresh), result)

    def test_source_update_requires_review_preserves_history_and_invalidates_status(
        self,
    ):
        self.apply(self.preview())
        self.write("Changed source")
        plan = self.preview()
        self.assertEqual(plan["changes"][0]["kind"], "source_changed")
        self.assertEqual(
            self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["source_text"], "Hello"
        )
        self.apply(plan)
        entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        self.assertEqual(
            (entry["source_text"], entry["revision"]), ("Changed source", 1)
        )
        with self.runtime.edit_work() as work:
            row = work.connection.execute(
                "SELECT old_source_text,new_source_text FROM translator_editor_history"
            ).fetchone()
            self.assertEqual(tuple(row), ("Hello", "Changed source"))

    def save_target(self, key, target):
        entry = next(e for e in self.runtime.editing.entries(self.project) if e["unit_id"] == key)
        self.runtime.edits.update_entry(self.actor, self.project, entry["document_id"], entry["id"], {
            "changes": {"target_text": target}, "expected_revision": entry["revision"],
            "operation_id": uuid4().hex,
        })

    def rows(self, *rows):
        self.source.write_text(json.dumps({"entries": list(rows)}), encoding="utf-8")

    def test_projected_original_never_becomes_a_translation_or_memory_pair(self):
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go left"))
        self.apply(self.preview())
        self.save_target("a", "Hi")
        self.save_target("a", "Cześć")  # second incremental export still tracks b
        with self.runtime.edit_work() as work:
            latest = work.connection.execute(
                "SELECT revisions FROM export_artifacts ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
            self.assertEqual(list(json.loads(latest[0])), ["a"])
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go right"))
        plan = self.runtime.document_imports.preview(self.actor, self.project, {"source_key": "a.json"})["plan"]
        self.assertEqual([c["key"] for c in plan["changes"]], ["b"])
        self.assertIsNone(plan["changes"][0]["incoming"]["target"])
        self.apply(plan)
        second = self.runtime.editing.entries(self.project)[1]
        self.assertEqual((second["source_text"], second["target_text"], second["entry_status"]),
                         ("Go right", None, "untranslated"))
        for kind in ("edited", "output"):
            stream, _ = self.runtime.project_exports.build(self.actor, self.project, kind)
            with stream, ZipFile(stream) as archive:
                body = json.loads(archive.read("a.json"))
                self.assertEqual([e["text"] for e in body["entries"]], ["Cześć", "Go right"])
        self.assertEqual(self.runtime.document_imports.preview(
            self.actor, self.project, {"source_key": "a.json"})["plan"]["changes"], [])
        # A ZIP refreshes B from the database, but the next edit to A still
        # inherits the older local B. Do not mix the two projection chains.
        self.save_target("a", "Witaj")
        self.assertEqual(self.preview()["changes"], [])
        for kind in ("edited", "output"):
            stream, _ = self.runtime.project_exports.build(self.actor, self.project, kind)
            with stream, ZipFile(stream) as archive:
                body = json.loads(archive.read("a.json"))
                self.assertEqual([e["text"] for e in body["entries"]], ["Witaj", "Go right"])
        with self.runtime.edit_work() as work:
            self.assertEqual(list(suspect_pairs(work.connection)), [])
            self.assertIsNone(work.connection.execute(
                "SELECT 1 FROM translator_translation_memory WHERE source_text='Go right'"
            ).fetchone())

    def test_pre_upgrade_sparse_output_inherits_the_local_fallback_across_a_zip(self):
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go left"))
        self.apply(self.preview())
        self.save_target("a", "Hi")
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go right"))
        self.apply(self.preview())
        stream, _ = self.runtime.project_exports.build(self.actor, self.project, "output")
        stream.close()
        self.save_target("a", "Hi again")
        for rc1 in (False, True):
            with self.runtime.edit_work(write=True) as work:
                for row in work.connection.execute("SELECT id,revisions FROM export_artifacts").fetchall():
                    stamps = json.loads(row["revisions"])
                    for stamp in stamps.values():
                        stamp.pop("base", None)
                        stamp.pop("local", None)
                        if rc1:
                            stamp.pop("fallback", None)
                    work.connection.execute("UPDATE export_artifacts SET revisions=? WHERE id=?",
                                            (json.dumps(stamps), row["id"]))
                work.commit()
            self.assertEqual(self.preview()["changes"], [])

    def test_label_change_retains_projection_but_invalidates_preview(self):
        from scriptneko.adapters.format_files import GenericFileTemplate
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go left"))
        self.apply(self.preview())
        self.save_target("a", "Hi")
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go right"))
        stale = self.preview()
        recipe = self.runtime.templates.get_template("fixture").recipe
        self.runtime.templates.register_template("fixture", GenericFileTemplate(recipe | {"description": "Revised"}))
        with self.assertRaises(EditError):
            self.apply(stale)
        plan = self.preview()
        self.assertEqual([c["incoming"]["target"] for c in plan["changes"]], [None])
        self.apply(plan)
        self.assertIsNone(self.runtime.editing.entries(self.project)[1]["target_text"])
        self.assertEqual(self.preview()["changes"], [])

    def test_previous_previews_must_be_refreshed_but_receipts_can_replay(self):
        def downgrade(plan, version):
            payload = plan | {"context": plan["context"] | {"import_version": version}}
            with self.runtime.edit_work(write=True) as work:
                work.connection.execute("UPDATE document_import_plans SET payload=? WHERE id=?",
                                        (json.dumps(payload), plan["id"]))
                work.commit()
        plan = self.preview()
        for version in (2, 3):
            downgrade(plan, version)
            with self.assertRaises(EditError) as error:
                self.apply(plan)
            self.assertEqual(error.exception.code, "conflict")
        fresh = self.preview()
        receipt = self.apply(fresh)
        for version in (2, 3):
            downgrade(fresh, version)
            self.assertEqual(self.apply(fresh), receipt)

    def test_separate_destination_without_a_translation_cannot_import_the_old_source(self):
        from scriptneko.adapters.format_files import GenericFileTemplate
        recipe = self.runtime.templates.get_template("fixture").recipe
        mapping = recipe["config"]["mapping"] | {"targets": ["/tr"], "target_mode": "separate"}
        self.runtime.templates.register_template("fixture", GenericFileTemplate(
            recipe | {"config": {"mapping": mapping}}))
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go left"), dict(id="c", text="Stay"))
        self.apply(self.preview())
        output = self.source.parent / "output/a.json"
        output.parent.mkdir(exist_ok=True)
        data = json.loads(self.source.read_bytes())
        data["entries"][2]["tr"] = ""
        output.write_text(json.dumps(data), encoding="utf-8")
        self.save_target("a", "Hi")
        self.rows(dict(id="a", text="Hello"), dict(id="b", text="Go right"), dict(id="c", text="Stay"))
        plan = self.preview()
        self.assertEqual([(c["key"], c["incoming"]["target"]) for c in plan["changes"]],
                         [("b", None), ("c", "")])
        self.apply(plan)
        self.assertEqual([e["target_text"] for e in self.runtime.editing.entries(self.project)], ["Hi", None, ""])

    def test_rebase_stamps_other_new_units_and_blocks_unreviewed_additions(self):
        a = dict(id="a", text="Hello")
        b = dict(id="b", text="Stay")
        self.rows(a)
        self.apply(self.preview())
        self.save_target("a", "Hi")
        self.rows(a, b, dict(id="c", text="Go left"))
        plan = self.preview()
        self.runtime.transfers.apply(self.actor, self.project, plan["id"], {"b": "import", "c": "keep"})
        output = self.source.parent / "output/a.json"
        old = output.read_bytes()
        self.save_target("b", "Wait")
        self.assertEqual(output.read_bytes(), old)
        plan = self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": "a.json"}, include_reviewed=True)
        self.apply(plan)
        self.runtime.editing.deliver()
        self.assertEqual([r["text"] for r in json.loads(output.read_bytes())["entries"]],
                         ["Hi", "Wait", "Go left"])
        self.rows(a, b, dict(id="c", text="Go right"))
        plan = self.preview()
        self.assertEqual([(c["key"], c["incoming"]["target"]) for c in plan["changes"]], [("c", None)])

    def test_rc1_projection_without_row_hash_and_explicit_targets_survive_update(self):
        self.rows(*(dict(id=k, text="Before") for k in ("empty", "equal", "missing")))
        self.apply(self.preview())
        self.save_target("empty", "")
        self.save_target("equal", "Before")
        with self.runtime.edit_work(write=True) as work:
            for record in work.connection.execute("SELECT id,revisions FROM export_artifacts").fetchall():
                stamps = json.loads(record["revisions"])
                for stamp in stamps.values():
                    stamp.pop("fallback", None)
                work.connection.execute("UPDATE export_artifacts SET revisions=? WHERE id=?",
                                        (json.dumps(stamps), record["id"]))
            work.commit()
        self.rows(*(dict(id=k, text="After") for k in ("empty", "equal", "missing")))
        self.apply(self.preview())
        self.assertEqual([e["target_text"] for e in self.runtime.editing.entries(self.project)], ["", "Before", None])
        self.assertEqual(self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": "a.json"}, include_reviewed=True)["changes"], [])

    def test_manual_output_preserves_untouched_placeholders_and_allows_separate_decisions(self):
        keys = ("a", "b", "c", "d", "e")
        self.rows(*(dict(id=k, text="Old") for k in keys))
        self.apply(self.preview())
        self.save_target("a", "Edited")
        output = self.source.parent / "output/a.json"
        data = json.loads(output.read_bytes())
        for row in data["entries"][2:]:
            row["text"] = "Manual"
        output.write_text(json.dumps(data), encoding="utf-8")
        self.rows(*(dict(id=k, text="New") for k in keys))
        plan = self.preview()
        self.assertEqual([c["incoming"]["target"] for c in plan["changes"]],
                         [None, None, "Manual", "Manual", "Manual"])
        with self.assertRaises(EditError):
            self.apply(plan, "target")
        choices = dict(a="import", b="import", c="source", d="target", e="import")
        self.runtime.transfers.apply(self.actor, self.project, plan["id"], choices)
        self.assertEqual([(e["source_text"], e["target_text"]) for e in self.runtime.editing.entries(self.project)],
                         [("New", "Edited"), ("New", None), ("New", None), ("Old", "Manual"), ("New", "Manual")])
        self.assertEqual(self.preview()["changes"], [])

    def test_old_suspicious_pair_report_is_read_only(self):
        self.apply(self.preview())
        self.write("New")
        output = self.source.parent / "output/a.json"
        output.parent.mkdir(exist_ok=True)
        output.write_text(json.dumps({"entries": [dict(id="54.660", text="Hello")]}), encoding="utf-8")
        plan = self.preview()
        self.assertTrue(plan["changes"][0]["possible_previous_source"])
        self.apply(plan)  # intentionally selected external target matching old source
        with self.runtime.edit_work() as work:
            before = work.connection.total_changes
            pair, = suspect_pairs(work.connection)
            self.assertEqual(work.connection.total_changes, before)
            self.assertEqual((pair["source_text"], pair["target_text"]), ("New", "Hello"))
            self.assertIsNotNone(pair["memory_id"])
            self.assertTrue(pair["still_in_entry"])

    def test_reviewed_order_and_speaker_updates_keep_targets_and_manual_attribution(self):
        from scriptneko.adapters.format_files import GenericFileTemplate
        recipe = self.runtime.templates.get_template("fixture").recipe
        mapping = recipe["config"]["mapping"] | {"speaker": {"pointer": "/name"}}
        self.runtime.templates.register_template("cast", GenericFileTemplate(
            recipe | {"name": "cast", "config": {"mapping": mapping}}))
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"templates": ["cast"]})
        self.rows(dict(id="one", text="Left", name="Alice"), dict(id="two", text="Right", name="Bob"))
        self.apply(self.preview())
        self.save_target("one", "Lewo")
        self.rows(dict(id="two", text="Right", name="Bob"), dict(id="one", text="Left", name="Bob"))
        selector = {"source_key": "a.json"}
        sync = self.runtime.document_imports.sync(self.actor, self.project, {"sources": [selector]})
        self.assertEqual(sync["results"][0]["status"], "review")
        plan = self.runtime.document_imports.preview(self.actor, self.project, selector)["plan"]
        self.assertEqual([c["kind"] for c in plan["changes"]], ["source_changed"] * 2)
        self.assertEqual(plan["changes"][1]["current"]["speaker"], "Alice")
        self.assertEqual(plan["changes"][1]["incoming"]["speaker"], "Bob")
        self.apply(plan)
        entries = self.runtime.editing.entries(self.project)
        self.assertEqual([(e["unit_id"], e["speaker"], e["target_text"], e["revision"]) for e in entries],
                         [("two", "Bob", None, 1), ("one", "Bob", "Lewo", 2)])
        with self.runtime.edit_work(write=True) as work:
            history = work.connection.execute(
                "SELECT changes FROM translator_editor_history WHERE entry_id=? AND revision=2",
                (entries[1]["id"],)).fetchone()
            self.assertEqual(json.loads(history[0]), {"speaker": "Bob", "unit_order": 1})
            work.connection.execute("UPDATE translator_editor_entries SET speaker='Local' WHERE id=?",
                                    (entries[1]["id"],))
            work.commit()
        self.rows(dict(id="two", text="Right", name="Bob"), dict(id="mid", text="New", name="Eve"),
                  dict(id="one", text="Left", name="Alice"))
        self.apply(self.preview())
        self.assertEqual([(e["unit_id"], e["speaker"]) for e in self.runtime.editing.entries(self.project)],
                         [("two", "Bob"), ("mid", "Eve"), ("one", "Local")])
        self.assertEqual(self.runtime.document_imports.preview(self.actor, self.project, selector)["plan"]["changes"], [])

    def test_changed_file_or_database_rejects_old_plan_without_partial_import(self):
        plan = self.preview()
        self.write("Other")
        with self.assertRaises(EditError):
            self.apply(plan)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture")), [])
        self.apply(self.preview())
        self.write("Third")
        stale = self.preview()
        entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        self.runtime.edits.update_entry(self.actor, entry['project_id'], entry['document_id'], entry['id'], {'changes':{'target_text': 'Manual'}, 'expected_revision':0, 'operation_id':'fixture-operation-123'})
        with self.assertRaises(EditError):
            self.apply(stale)
        self.assertEqual(
            self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["target_text"], "Manual"
        )

    def test_target_import_veto_rolls_back_new_sources_and_plan_can_retry(self):
        output = self.source.parent / "output/a.json"
        output.parent.mkdir()
        output.write_text(
            json.dumps({"entries": [{"id": "54.660", "text": "Translated"}]})
        )
        plan = self.preview()
        with patch.object(
            self.runtime.edits, "validate", side_effect=EditError("invalid", "veto")
        ):
            with self.assertRaises(EditError):
                self.apply(plan)
        self.assertEqual(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture")), [])
        self.apply(plan)
        self.assertEqual(
            self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["target_text"], "Translated"
        )

    def test_missing_keys_are_reported_without_deleting_history(self):
        self.apply(self.preview())
        self.source.write_text('{"entries":[]}', encoding="utf-8")
        # Explicit recipe works for an empty but valid document.
        plan = self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": "a.json"}, "fixture"
        )
        self.assertEqual(plan["changes"][0]["kind"], "missing")
        self.apply(plan, "keep")
        self.assertEqual(len(self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))), 1)

    def test_export_records_exact_revision_and_keeps_snapshot_immutable(self):
        self.apply(self.preview())
        entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        self.runtime.edits.update_entry(self.actor, entry['project_id'], entry['document_id'], entry['id'], {'changes':{'target_text': ''}, 'expected_revision':0, 'operation_id':'fixture-operation-123'})
        artifact = self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))
        self.assertEqual(json.loads(artifact["bytes"])["entries"][0]["text"], "")
        self.assertEqual(artifact["revisions"]["54.660"]["revision"], 1)
        self.assertEqual(artifact["path"].read_bytes(), artifact["bytes"])
        self.assertEqual(json.loads(artifact["bytes"])["keep"], 42)
        self.write("External source change")
        with self.assertRaises(FormatError):
            self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))
        self.assertEqual(artifact["path"].read_bytes(), artifact["bytes"])

    def test_plan_actor_and_route_cannot_be_forged(self):
        plan = self.preview()
        with self.assertRaises(EditError):
            self.runtime.transfers.apply(
                Actor(user_id=2), self.project, plan["id"], {"54.660": "import"}
            )
        with self.assertRaises(EditError):
            self.runtime.transfers.apply(
                self.actor, "other-project", plan["id"], {"54.660": "import"}
            )

    def test_reviewed_keep_is_not_proposed_again_and_noop_does_not_grow_plans(self):
        self.apply(self.preview())
        self.write("External text")
        plan = self.preview()
        self.assertEqual(self.preview()["id"], plan["id"])
        self.apply(plan, "keep")
        for _ in range(3):
            preview = self.preview()
            self.assertEqual(preview["changes"], [])
            self.assertIsNone(preview["id"])
        with self.runtime.edit_work() as work:
            self.assertEqual(
                work.connection.execute(
                    "SELECT COUNT(*) FROM document_import_plans"
                ).fetchone()[0],
                2,
            )
        self.write("A different external text")
        self.assertEqual(self.preview()["changes"][0]["kind"], "source_changed")

    def test_source_review_does_not_restore_unchanged_stale_target(self):
        output = self.source.parent / "output/a.json"
        output.parent.mkdir(exist_ok=True)
        output.write_text(
            json.dumps({"entries": [{"id": "54.660", "text": "Old target"}]})
        )
        self.apply(self.preview())
        entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        # Simulate an accepted DB edit with a pending output projection.
        with patch.object(
            self.runtime.editing, "observe", side_effect=OSError("offline")
        ):
            self.runtime.edits.update_entry(self.actor, entry['project_id'], entry['document_id'], entry['id'], {'changes':{'target_text': 'New target'}, 'expected_revision':entry['revision'], 'operation_id':'fixture-pending-target'})
        self.write("Changed source")
        plan = self.preview()
        self.assertIsNone(plan["changes"][0]["incoming"]["target"])
        self.apply(plan)
        self.assertEqual(
            self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["target_text"], "New target"
        )

    def test_zip_uses_canonical_empty_text_and_fails_on_changed_source(self):
        import zipfile

        self.apply(self.preview())
        entry = self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]
        self.runtime.edits.update_entry(self.actor, entry['project_id'], entry['document_id'], entry['id'], {'changes':{'target_text': ''}, 'expected_revision':0, 'operation_id':'fixture-empty-zip'})
        project = self.runtime.projects.get(1, fixture_project_id(self.runtime, 'Fixture'))['id']
        result, _ = self.runtime.project_exports.build(self.actor, project, 'edited')
        with result, zipfile.ZipFile(result) as archive:
            self.assertEqual(
                json.loads(archive.read("a.json"))["entries"][0]["text"], ""
            )
        self.write("Changed source")
        with self.assertRaises(EditError):
            self.runtime.project_exports.build(self.actor, project, "edited")

    def test_ambiguous_recipe_requires_explicit_choice_and_is_used_by_export(self):
        from scriptneko.adapters.format_files import GenericFileTemplate

        recipe = self.runtime.templates.get_template("fixture").recipe | {
            "name": "other"
        }
        recipe["config"] = {"mapping": recipe["config"]["mapping"] | {"targets": ["/translation"]}}
        self.runtime.templates.register_template("other", GenericFileTemplate(recipe))
        FixtureData(self.runtime.paths.database).patch_project_metadata(
            "Fixture", {"templates": ["fixture", "other"]}
        )
        with self.assertRaises(FormatError) as error:
            self.preview()
        self.assertEqual(error.exception.diagnostic.code, "ambiguous_recipe")
        plan = self.runtime.transfers.preview(self.actor, self.project, {"source_key": "a.json"}, "other")
        self.apply(plan)
        self.assertEqual(
            self.runtime.templates.get_template_for_file(FixtureData(self.runtime.paths.database).project_id("Fixture"), self.source).name,
            "other",
        )
        self.assertEqual(self.preview()["recipe_name"], "other")
        output = json.loads(
            self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))["bytes"]
        )
        self.assertEqual(output["entries"][0]["translation"], "Hello")

    def test_new_source_keys_extend_output_without_losing_other_output_text(self):
        self.apply(self.preview())
        output = self.source.parent / "output/a.json"
        output.parent.mkdir(exist_ok=True)
        output.write_text(
            json.dumps({"entries": [{"id": "54.660", "text": "Keep external target"}]})
        )
        source = {
            "entries": [
                {"id": "54.660", "text": "Hello"},
                {"id": "new", "text": "New source"},
            ]
        }
        self.source.write_text(json.dumps(source))
        with self.assertRaises(FormatError):
            self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"))
        plan = self.preview()
        self.runtime.transfers.apply(
            self.actor, self.project,
            plan["id"],
            {
                change["key"]: "import" if change["kind"] == "new" else "keep"
                for change in plan["changes"]
            },
        )
        entry = next(
            row
            for row in self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))
            if row["unit_id"] == "new"
        )
        self.runtime.edits.update_entry(self.actor, entry['project_id'], entry['document_id'], entry['id'], {'changes':{'target_text': 'New target'}, 'expected_revision':0, 'operation_id':'fixture-new-key-export'})
        self.assertEqual(
            [row["text"] for row in json.loads(output.read_text())["entries"]],
            ["Keep external target", "New target"],
        )

    def test_missing_output_rebuilds_all_saved_targets_including_blank(self):
        self.source.write_text(json.dumps({"entries": [
            {"id": "first", "text": "First source"},
            {"id": "blank", "text": "Blank source"},
            {"id": "last", "text": "Last source"},
        ], "keep": 42}), encoding="utf-8")
        self.apply(self.preview())
        entries = {e["unit_id"]: e for e in self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))}

        def save(key, target, revision=0):
            entry = entries[key]
            self.runtime.edits.update_entry(self.actor, entry["project_id"],
                entry["document_id"], entry["id"], {
                    "changes": {"target_text": target},
                    "expected_revision": revision,
                    "operation_id": f"fixture-rebuild-{key}-{revision}",
                })

        save("first", "First translation")
        save("blank", "")
        save("last", "Last translation")
        output = self.source.parent / "output/a.json"
        before = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual([e["text"] for e in before["entries"]],
                         ["First translation", "", "Last translation"])
        output.unlink()  # Only this test's temporary generated file.
        save("last", "Updated translation", 1)
        after = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual([e["text"] for e in after["entries"]],
                         ["First translation", "", "Updated translation"])
        self.assertEqual(after["keep"], 42)
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json")), 0)
        from hashlib import sha256
        import zipfile

        with self.runtime.edit_work() as work:
            provenance = work.connection.execute(
                "SELECT revisions FROM export_artifacts WHERE output_hash=?",
                (sha256(output.read_bytes()).hexdigest(),),
            ).fetchone()
        self.assertEqual({key: value["revision"] for key, value in
                          json.loads(provenance["revisions"]).items()},
                         {"first": 1, "blank": 1, "last": 2})
        stream, _ = self.runtime.project_exports.build(self.actor, self.project, "output")
        with stream, zipfile.ZipFile(stream) as archive:
            self.assertEqual(json.loads(archive.read("a.json")), after)

    def test_rebuild_rejects_unreviewed_source_changes_and_retries_saved_edits(self):
        original = {"entries": [{"id": "first", "text": "First source"},
                                {"id": "last", "text": "Last source"}]}
        self.source.write_text(json.dumps(original), encoding="utf-8")
        self.apply(self.preview())
        entries = {e["unit_id"]: e for e in self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))}
        entry = entries["last"]
        for revision, (changed, code) in enumerate([
            ({"entries": [{"id": "first", "text": "Changed source"},
                          original["entries"][1]]}, "source_changed"),
            ({"entries": original["entries"] + [{"id": "new", "text": "New"}]},
             "new_source"),
        ]):
            with self.subTest(code=code):
                self.source.write_text(json.dumps(changed), encoding="utf-8")
                target = f"Saved translation {revision}"
                self.runtime.edits.update_entry(self.actor, entry["project_id"],
                    entry["document_id"], entry["id"], {
                        "changes": {"target_text": target},
                        "expected_revision": revision,
                        "operation_id": f"fixture-rebuild-conflict-{revision}",
                    })
                self.assertFalse((self.source.parent / "output/a.json").exists())
                self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json")),
                                 revision + 1)
                with self.assertRaises(FormatError) as error:
                    self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"),
                        only_ids={entry["id"]}, publish=True)
                self.assertEqual(error.exception.diagnostic.code, code)
        self.source.write_text(json.dumps(original), encoding="utf-8")
        self.runtime.editing.deliver()
        output = json.loads((self.source.parent / "output/a.json").read_text(encoding="utf-8"))
        self.assertEqual([e["text"] for e in output["entries"]],
                         ["First source", "Saved translation 1"])
        self.assertEqual(self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json")), 0)
        with self.runtime.edit_work() as work:
            self.assertEqual(work.connection.execute(
                "SELECT COUNT(*) FROM translator_editor_history").fetchone()[0], 2)

    def test_rebuild_does_not_resurrect_removed_units_or_ignore_missing_edited_key(self):
        self.source.write_text(json.dumps({"entries": [
            {"id": "keep", "text": "Keep"}, {"id": "removed", "text": "Removed"},
        ]}), encoding="utf-8")
        self.apply(self.preview())
        entries = {e["unit_id"]: e for e in self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))}
        self.source.write_text('{"entries":[{"id":"keep","text":"Keep"}]}', encoding="utf-8")
        self.apply(self.preview(), "keep")
        artifact = self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"),
            only_ids={entries["keep"]["id"]})
        self.assertEqual(json.loads(artifact["bytes"])["entries"],
                         [{"id": "keep", "text": "Keep"}])
        with self.assertRaises(FormatError) as error:
            self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.json"),
                only_ids={entries["removed"]["id"]}, publish=True)
        self.assertEqual(error.exception.diagnostic.code, "missing_source")
        self.assertFalse((self.source.parent / "output/a.json").exists())

    def test_text_id_csv_can_repeat_export_and_clear_target_without_losing_key(self):
        from scriptneko.adapters.format_files import GenericFileTemplate

        self.runtime.templates.register_template(
            "csv",
            GenericFileTemplate(
                {'schema_version': 2,
                    "name": "csv",
                    "file_extension": ".csv",
                    "template_type": "csv",
                    "config": {'gender_column': 1, "id_column": 0, "text_column": 0},
                }
            ),
        )
        FixtureData(self.runtime.paths.database).patch_project_metadata("Fixture", {"templates": ["csv"]})
        source = self.source.parent / "a.csv"
        source.write_bytes(b"Hello;m\r\nOther;f\r\n")
        plan = self.runtime.transfers.preview(self.actor, self.project, {"source_key": "a.csv"})
        self.runtime.transfers.apply(
            self.actor, self.project, plan["id"], {c["key"]: "import" for c in plan["changes"]}
        )
        entry = next(
            row
            for row in self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))
            if row["unit_id"] == "Hello"
        )
        for revision, target in enumerate(["Same", ""]):
            self.runtime.edits.update_entry(self.actor, entry['project_id'], entry['document_id'], entry['id'], {'changes':{'target_text': target}, 'expected_revision':revision, 'operation_id':f'fixture-csv-export-{revision}'})
            self.assertEqual(
                self.runtime.editing.pending_exports(*FixtureData(self.runtime.paths.database).document("Fixture", "a.csv")), 0
            )
        self.assertEqual(
            (self.source.parent / "output/a.csv").read_bytes(), b";m\r\nOther;f\r\n"
        )
        plan = self.runtime.transfers.preview(self.actor, self.project, {"source_key": "a.csv"})
        self.assertEqual(plan["changes"], [])
        self.assertEqual(
            self.runtime.edit_exporter.artifact(*FixtureData(self.runtime.paths.database).document("Fixture", "a.csv"))["bytes"],
            b";m\r\nOther;f\r\n",
        )
        source.write_bytes(b"Hello;m\r\nChanged;f\r\n")
        plan = self.runtime.transfers.preview(self.actor, self.project, {"source_key": "a.csv"})
        change = next(c for c in plan["changes"] if c["kind"] == "new")
        self.assertIsNone(change["incoming"]["target"])
        (self.source.parent / "output/a.csv").write_bytes(b"Manual;m\r\nOther;f\r\n")
        with self.assertRaises(FormatError) as error:
            self.runtime.transfers.preview(self.actor, self.project, {"source_key": "a.csv"})
        self.assertEqual(error.exception.diagnostic.code, "mutable_id")

    def test_explicit_review_can_reconsider_an_earlier_keep(self):
        self.apply(self.preview())
        self.write("Changed source")
        self.apply(self.preview(), "keep")
        self.assertEqual(self.preview()["changes"], [])
        plan = self.runtime.transfers.preview(
            self.actor, self.project, {"source_key": "a.json"}, include_reviewed=True
        )
        self.assertEqual(plan["changes"][0]["kind"], "source_changed")
        self.apply(plan)
        self.assertEqual(
            self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))[0]["source_text"], "Changed source"
        )

    def test_recipe_reload_never_exposes_an_empty_registry_to_other_requests(self):
        import threading
        import scriptneko.adapters.recipe_store as recipe_storage

        entered, release = threading.Event(), threading.Event()
        original = recipe_storage.decode

        def slow_load(raw):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("fixture timeout")
            return original(raw)

        errors = []
        # Resolve the runtime proxy on the owning thread before creating a worker.
        runtime = (
            self.runtime._get_current_object()
            if hasattr(self.runtime, "_get_current_object")
            else self.runtime
        )

        def reload():
            try:
                runtime.templates.load_definitions()
            except Exception as exc:
                errors.append(exc)

        with patch.object(recipe_storage, "decode", side_effect=slow_load):
            worker = threading.Thread(target=reload)
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertIsNotNone(runtime.templates.get_template("fixture"))
            finally:
                release.set()
                worker.join(5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])

    def test_earlier_skipped_new_unit_stays_skipped_after_another_import(self):
        self.apply(self.preview(), "keep")
        self.source.write_text(
            json.dumps(
                {
                    "entries": [
                        {"id": "54.660", "text": "Hello"},
                        {"id": "second", "text": "Another"},
                    ]
                }
            )
        )
        plan = self.preview()
        self.assertEqual([change["key"] for change in plan["changes"]], ["second"])
        self.apply(plan)
        self.assertEqual(self.preview()["changes"], [])
        self.assertEqual(
            [entry["unit_id"] for entry in self.runtime.editing.entries(FixtureData(self.runtime.paths.database).project_id("Fixture"))],
            ["second"],
        )


if __name__ == "__main__":
    import unittest

    unittest.main()
