"""Semantic adoption checks for historical JSON recipes, not a runtime fallback.

The expected units and edited tree locations come from the historical contract
and explicit scenario data. A write destination is not evidence of a saved
translation: original source-only files must retain zero imported progress.
"""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scriptneko.adapters.format_files import GenericFileTemplate
from scriptneko.formats.builtins import default_registry
from scriptneko.formats.json_mapping import upgrade_flat_json_config


MISSING = object()


def fixture_recipe(config):
    return {"schema_version": 2, "name": "Adopted JSON fixture", "description": "Synthetic",
            "file_extension": ".json", "template_type": "json", "config": config}


class JsonRecipeMigrationMatrixTests(unittest.TestCase):
    def setUp(self):
        self.registry = default_registry()

    def assert_adoption(self, old_config, tree, expected_units, edits):
        raw = json.dumps(tree, ensure_ascii=False, indent=2).encode()
        adopted = upgrade_flat_json_config(old_config)
        document = self.registry.parse("json", raw, adopted)
        self.assertEqual(
            [(u.key, u.source, u.target, u.speaker, u.gender) for u in document.units],
            expected_units,
        )
        self.assertEqual(self.registry.render(document, {}, adopted), raw)
        expected = deepcopy(tree)
        changes = {}
        for key, path, translation in edits:
            current = expected
            for token in path[:-1]:
                current = current[token]
            current[path[-1]] = translation
            changes[key] = translation
        rendered = self.registry.render(document, changes, adopted)
        self.assertEqual(json.loads(rendered), expected)
        self.assertEqual(json.loads(document.raw), tree)
        return adopted, document, rendered

    def test_source_only_recipe_keeps_target_absent_and_import_progress_zero(self):
        old = {"text_path": "entries", "id_field": "id", "text_field": "text",
               "speaker_field": "speaker", "skip_existing_targets": True}
        tree = {"entries": [
            {"id": "one", "text": "Hello.", "speaker": "Karen", "voice": "k1"},
            {"id": "narration", "text": "The sun rose.", "speaker": "", "timing": [0, 1]},
            {"id": "blank", "text": ""},
        ], "build": {"revision": 9}}
        adopted, before, rendered = self.assert_adoption(old, tree, [
            ("one", "Hello.", None, "Karen", "unknown"),
            ("narration", "The sun rose.", None, "", "unknown"),
            ("blank", "", None, None, "unknown"),
        ], [("one", ["entries", 0, "text"], "Cześć.")])
        self.assertEqual(adopted["mapping"]["target_mode"], "overwrite")
        self.assertEqual(adopted["mapping"]["targets"], ["/text"])
        with TemporaryDirectory() as directory:
            source, output = Path(directory) / "source.json", Path(directory) / "output.json"
            source.write_bytes(before.raw)
            template = GenericFileTemplate(fixture_recipe(adopted))
            self.assertEqual(template.get_progress(source), (0, 3))
            self.assertEqual([row[0] for row in template.extract_texts(source)], ["one", "narration", "blank"])
            template.save_translations(source, {"one": "Cześć."}, output)
            self.assertEqual(source.read_bytes(), before.raw)
            self.assertEqual(output.read_bytes(), rendered)
            self.assertEqual(template.get_progress(output), (0, 3))
            self.assertEqual([u.target for u in template.read(output).units], [None, None, None])

    def test_source_fallback_does_not_relocate_historical_primary_write(self):
        old = {"text_path": "rows", "id_field": "id", "text_field": "source",
               "fallback_text_fields": ["fallback"], "skip_existing_targets": True}
        scenarios = [
            ("primary", {"source": "Original", "fallback": "Ignored"}, "Original"),
            ("missing", {"fallback": "Fallback"}, "Fallback"),
            ("null", {"source": None, "fallback": "Fallback"}, "Fallback"),
            ("empty", {"source": "", "fallback": "Fallback"}, "Fallback"),
            ("blank", {"source": "", "fallback": ""}, ""),
        ]
        for identity, values, expected_source in scenarios:
            tree = {"rows": [{"id": identity, **values, "voice": "keep"}], "metadata": [True, None, 0]}
            with self.subTest(identity=identity):
                adopted, _, rendered = self.assert_adoption(old, tree,
                    [(identity, expected_source, None, None, "unknown")],
                    [(identity, ["rows", 0, "source"], "Translated")])
                self.assertEqual(adopted["mapping"]["target_mode"], "overwrite")
                reparsed = self.registry.parse("json", rendered, adopted)
                self.assertEqual(reparsed.units[0].source, "Translated")
                self.assertIsNone(reparsed.units[0].target)

    def test_target_presence_priority_null_empty_and_whitespace_keep_old_semantics(self):
        old = {"text_path": "rows", "id_field": "id", "text_field": "source",
               "target_text_fields": ["target"], "target_text_field": "legacy",
               "speaker_field": "speaker", "gender_field": "gender",
               "gender_map": {"f": "F"}, "skip_existing_targets": True}
        values = [MISSING, None, "", "Previous", " "]
        for first in values:
            for second in values:
                record = {"id": "one", "source": "Original", "speaker": "Karen", "gender": "f",
                          "voice": "keep", "unknown": {"revision": 2}}
                candidates = []
                for name, value in [("target", first), ("legacy", second)]:
                    if value is not MISSING:
                        record[name] = value
                        candidates.append((name, value))
                # Historical ordered-field semantics, independent of the new
                # adapter's destination references and target_mode handling.
                nonempty = [(name, value) for name, value in candidates if value not in (None, "")]
                expected_field, expected_target = nonempty[0] if nonempty else candidates[0] if candidates else ("target", None)
                tree = {"rows": [record], "preserved": "metadata"}
                with self.subTest(target=first, legacy=second):
                    adopted, document, rendered = self.assert_adoption(old, tree,
                        [("one", "Original", expected_target, "Karen", "F")],
                        [("one", ["rows", 0, expected_field], "Translated")])
                    self.assertNotEqual(adopted["mapping"].get("target_mode"), "overwrite")
                    self.assertEqual(self.registry.parse("json", rendered, adopted).units[0].target, "Translated")
                    with TemporaryDirectory() as directory:
                        path = Path(directory) / "source.json"
                        path.write_bytes(document.raw)
                        template = GenericFileTemplate(fixture_recipe(adopted))
                        expected_progress = int(bool(expected_target and expected_target.strip()))
                        self.assertEqual(template.get_progress(path), (expected_progress, 1))
                        self.assertEqual(len(template.extract_texts(path)), 0 if expected_progress else 1)

    def test_literal_fields_and_dictionary_identity_survive_adoption(self):
        old = {"id_field": "__key_id", "text_field": "source.text",
               "target_text_fields": ["translation/pl"], "speaker_field": "speaker/name",
               "gender_field": "gender~value", "gender_map": {"f": "F"}}
        tree = {"1.2/雪~": {"source.text": "Original", "translation/pl": "", "speaker/name": "枢都 夏蓮",
                           "gender~value": "f", "preserved": {"001": "kept"}}}
        self.assert_adoption(old, tree,
            [("1.2/雪~", "Original", "", "枢都 夏蓮", "F")],
            [("1.2/雪~", ["1.2/雪~", "translation/pl"], "Translated")])

    def test_numeric_nested_container_and_required_false_zero_are_preserved(self):
        old = {"text_path": "chapters.0.rows", "id_field": "id", "text_field": "text",
               "required_fields": ["ready"], "target_text_fields": ["translation"]}
        tree = {"chapters": [{"rows": [
            {"id": "skip", "text": "Skip", "ready": None},
            {"id": 0, "text": "Zero", "ready": False, "translation": None},
            {"id": "blank", "text": "Blank", "ready": 0, "translation": ""},
        ]}, {"rows": [{"id": "other", "text": "Do not change"}]}], "build": 2}
        self.assert_adoption(old, tree,
            [("0", "Zero", None, None, "unknown"), ("blank", "Blank", "", None, "unknown")],
            [("0", ["chapters", 0, "rows", 1, "translation"], "Translated")])

    def test_empty_target_list_and_empty_target_name_do_not_create_saved_translations(self):
        for extras in ({}, {"target_text_fields": []}, {"target_text_field": ""},
                       {"target_text_fields": [], "target_text_field": ""}):
            old = {"id_field": "id", "text_field": "text", **extras}
            with self.subTest(extras=extras):
                adopted, _, _ = self.assert_adoption(old, [{"id": "one", "text": "Original"}],
                    [("one", "Original", None, None, "unknown")], [("one", [0, "text"], "Translated")])
                self.assertEqual(adopted["mapping"]["target_mode"], "overwrite")


if __name__ == "__main__":
    unittest.main()
