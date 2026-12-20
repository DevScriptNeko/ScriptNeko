"""Reviewed import/export contracts against disposable application data."""
from fixture_data import fixture_project_id
from fixture_data import FixtureData

import json
from unittest.mock import patch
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
