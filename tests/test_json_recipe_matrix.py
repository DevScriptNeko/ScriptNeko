"""JSON import fixtures exercise edits without damaging unrelated game data.

All input is synthetic and local. Expectations describe explicit game-data
locations independently of the parser's internal write references.
"""

from copy import deepcopy
import json
from pathlib import Path
import random
import unittest

from scriptneko.formats import FormatError
from scriptneko.formats.builtins import default_registry


FIXTURES = Path(__file__).parent / "fixtures" / "json_recipes"


def read_fixture(name):
    return (FIXTURES / name).read_bytes()


def set_at(tree, path, value):
    current = tree
    for part in path[:-1]:
        current = current[part]
    current[path[-1]] = value


def ref(pointer, scope="record", **options):
    return {"scope": scope, "pointer": pointer, **options}


def recipe(records, *, identity=None, source="/source", targets=None,
           speaker=None, gender=None, **options):
    mapping = {
        "records": records,
        "id": identity or {"mode": "field", "value": ref("/id")},
        "sources": [ref(source)],
        **options,
    }
    if targets is not None:
        mapping["targets"] = targets
    if speaker is not None:
        mapping["speaker"] = ref(speaker)
    if gender is not None:
        mapping["gender"] = ref(gender)
    return {"mapping": mapping, "gender_map": {"female": "F", "male": "M", "f": "F", "m": "M"}}


EACH = {"each": True}


class JsonRecipeMatrixTests(unittest.TestCase):
    def setUp(self):
        self.registry = default_registry()

    def assert_edit_only(self, name, config, edits):
        """Expected output comes from explicit fixture paths, not adapter state."""
        raw = read_fixture(name)
        original = json.loads(raw)
        expected = deepcopy(original)
        document = self.registry.parse("json", raw, config)
        self.assertEqual(self.registry.render(document, {}, config), raw)
        changes = {}
        for key, path, translation in edits:
            changes[key] = translation
            set_at(expected, path, translation)
        rendered = self.registry.render(document, changes, config)
        self.assertEqual(json.loads(rendered), expected)
        self.assertEqual(json.loads(document.raw), original)
        reparsed = self.registry.parse("json", rendered, config)
        before = [(u.key, u.speaker, u.gender, u.order) for u in document.units]
        after = [(u.key, u.speaker, u.gender, u.order) for u in reparsed.units]
        self.assertEqual(before, after)
        self.assertEqual(self.registry.render(document, changes, config), rendered)
        return document, reparsed

    def test_keyed_records_separate_source_target_and_preserve_voice_metadata(self):
        config = recipe(["lines", EACH], identity={"mode": "key"},
                        targets=["/target"], speaker="/speaker", gender="/gender")
        before, after = self.assert_edit_only("flat_records.json", config, [
            ("54.660", ["lines", "54.660", "target"], "Ale tu gorąco…"),
            ("54.661", ["lines", "54.661", "target"], ""),
        ])
        self.assertEqual([(u.key, u.source, u.speaker, u.gender) for u in before.units], [
            ("54.660", "It's scorching out here...", "Karen", "F"),
            ("54.661", "Stay under the shade.", "Rinne", "M"),
        ])
        self.assertEqual([u.source for u in after.units], [u.source for u in before.units])
        self.assertEqual([u.target for u in after.units], ["Ale tu gorąco…", ""])

    def test_root_array_numeric_identity_and_inplace_text_remain_ordered(self):
        config = recipe([EACH], source="/text", speaker="/speaker", gender="/sex")
        _, after = self.assert_edit_only("root_records.json", config, [
            ("one", [0, "text"], "Cześć, {player_name}!"),
            ("0", [1, "text"], "Poczekaj\nna mnie."),
        ])
        self.assertEqual([u.key for u in after.units], ["one", "0", "choice"])
        self.assertEqual([u.gender for u in after.units], ["F", "M", "unknown"])
        self.assertIsNone(after.units[-1].speaker)
        self.assertEqual(after.units[-1].source, "[color=red]Leave[/color]")

    def test_explicit_nested_container_does_not_modify_other_chapter(self):
        config = recipe(["game", "chapters", 1, "events", EACH], source="/message",
                        targets=["/translated"], speaker="/name", gender="/gender")
        before, after = self.assert_edit_only("nested_fixed_container.json", config, [
            ("c2:1", ["game", "chapters", 1, "events", 0, "translated"], "Wiatr od morza."),
            ("c2:2", ["game", "chapters", 1, "events", 1, "translated"], "Co przyniesie jutro?"),
        ])
        self.assertEqual([u.key for u in before.units], ["c2:1", "c2:2"])
        self.assertEqual([u.source for u in before.units], [u.source for u in after.units])

    def test_literal_record_keys_and_field_names_are_not_path_expressions(self):
        config = recipe([EACH], identity={"mode": "path"}, source="/source.text",
                        targets=["/translation~1pl"], speaker="/speaker~1name", gender="/gender~0value")
        before, after = self.assert_edit_only("literal_keys.json", config, [
            ("json:/1.2", ["1.2", "translation/pl"], "Klucz zawiera kropkę."),
            ("json:/a~1b~0c", ["a/b~c", "translation/pl"], "Ukośnik i tylda."),
            ("json:/000", ["000", "translation/pl"], "Zera są istotne."),
            ("json:/*", ["*", "translation/pl"], "Dosłowna gwiazdka."),
            ("json:/", ["", "translation/pl"], "Pusty klucz."),
        ])
        self.assertEqual(before.units[0].speaker, "枢都 夏蓮")
        self.assertEqual(after.units[0].speaker, "枢都 夏蓮")
        self.assertEqual(after.units[0].gender, "F")
        self.assertIn("json:/000", [u.key for u in after.units])
        self.assertIn("json:/", [u.key for u in after.units])

    def test_fallback_target_selection_preserves_explicit_empty_and_null(self):
        config = recipe(["rows", EACH], targets=["/target", "/raw"],
                        required=[ref("/ready")])
        config["mapping"]["sources"] = [ref("/source"), ref("/fallback")]
        before, after = self.assert_edit_only("fallback_and_empty.json", config, [
            ("blank", ["rows", 1, "target"], "Tekst zapasowy"),
            ("translated", ["rows", 2, "raw"], ""),
            ("target-null", ["rows", 3, "target"], "Nowy tekst"),
            ("blank-source", ["rows", 4, "target"], ""),
        ])
        self.assertEqual([u.key for u in before.units], ["blank", "translated", "target-null", "blank-source"])
        self.assertEqual([u.source for u in before.units], ["Fallback line", "A source", "Null has a fallback", ""])
        self.assertEqual([u.target for u in before.units], ["", "Earlier translation", None, None])
        self.assertEqual([u.target for u in after.units], ["Tekst zapasowy", "", "Nowy tekst", ""])

    def test_mixed_event_stream_keeps_commands_and_null_entries_unchanged(self):
        config = recipe(["events", EACH], targets=["/translation"], speaker="/speaker", gender="/gender")
        before, after = self.assert_edit_only("mixed_commands.json", config, [
            ("d1", ["events", 1, "translation"], "Witaj na wyspie!"),
            ("choice1", ["events", 4, "translation"], "Idź za nią"),
        ])
        self.assertEqual([u.key for u in before.units], ["d1", "choice1"])
        self.assertEqual([u.speaker for u in after.units], ["Karen", "player"])

    def test_each_wrong_text_type_fails_without_coercing_to_dialogue(self):
        source = json.loads(read_fixture("wrong_text_types.json"))
        config = recipe(["rows", EACH])
        for row in source["rows"]:
            raw = json.dumps({"rows": [row]}, ensure_ascii=False).encode()
            with self.subTest(row=row["id"]), self.assertRaises(FormatError):
                self.registry.parse("json", raw, config)

    def test_ambiguous_or_nonstandard_json_cannot_be_silently_overwritten(self):
        config = recipe(["rows", EACH])
        for name in ("duplicate_member.invalid.json", "nonfinite.invalid.json", "duplicate_ids.json"):
            with self.subTest(name=name), self.assertRaises(FormatError):
                self.registry.parse("json", read_fixture(name), config)

    def test_preview_is_detached_and_follows_actual_filtered_unit_order(self):
        config = recipe(["events", EACH])
        document = self.registry.parse("json", read_fixture("mixed_commands.json"), config)
        preview = self.registry.get("json").preview_rows(document, config)
        self.assertEqual([row["id"] for row in preview], ["d1", "choice1"])
        preview[0]["type"] = "changed-by-preview-consumer"
        preview[1]["next"] = -1
        subsequent = self.registry.get("json").preview_rows(document, config)
        self.assertEqual(subsequent[0]["type"], "dialogue")
        self.assertEqual(subsequent[1]["next"], 42)

    def test_dictionary_of_strings_uses_location_identity_and_inplace_write(self):
        config = recipe(["dialogues", EACH], identity={"mode": "path"}, source="")
        before, after = self.assert_edit_only("object_strings.json", config, [
            ("json:/dialogues/54.660", ["dialogues", "54.660"], "Ale tu gorąco…"),
            ("json:/dialogues/54.662", ["dialogues", "54.662"], ""),
        ])
        self.assertEqual([u.key for u in before.units], ["json:/dialogues/54.660", "json:/dialogues/54.661", "json:/dialogues/54.662"])
        self.assertEqual(after.units[0].source, "Ale tu gorąco…")
        self.assertEqual(after.units[-1].source, "")

    def test_array_of_strings_retains_empty_dialogue_and_other_arrays(self):
        config = recipe(["lines", EACH], identity={"mode": "path"}, source="")
        before, after = self.assert_edit_only("list_strings.json", config, [
            ("json:/lines/1", ["lines", 1], "Piasek jest gorący."),
            ("json:/lines/3", ["lines", 3], "Poszukajmy cienia."),
        ])
        self.assertEqual(len(before.units), 4)
        self.assertEqual(after.units[2].source, "")

    def test_repeated_local_ids_across_chapters_use_distinct_location_ids(self):
        config = recipe(["chapters", EACH, "events", EACH], identity={"mode": "path"},
                        source="/text", targets=["/translation"], speaker="/speaker", gender="/gender",
                        filters=[{"value": ref("/type"), "equals": "line"}])
        before, after = self.assert_edit_only("chapter_events.json", config, [
            ("json:/chapters/0/events/0", ["chapters", 0, "events", 0, "translation"], "Pierwszy poranek."),
            ("json:/chapters/1/events/0", ["chapters", 1, "events", 0, "translation"], "Później tego ranka."),
            ("json:/chapters/1/events/1", ["chapters", 1, "events", 1, "translation"], "Chodźmy."),
        ])
        self.assertEqual(len(before.units), 3)
        self.assertEqual(len({u.key for u in before.units}), 3)
        self.assertEqual([u.target for u in after.units], ["Pierwszy poranek.", "Później tego ranka.", "Chodźmy."])

    def test_deep_text_name_gender_and_explicit_id_paths(self):
        config = recipe(["payload", "scenes", EACH, "entries", EACH],
                        identity={"mode": "field", "value": ref("/key/local")},
                        source="/dialogue/original/text", targets=["/dialogue/translations/pl/text"],
                        speaker="/actor/name", gender="/actor/profile/sex")
        before, after = self.assert_edit_only("deep_record_fields.json", config, [
            ("l1", ["payload", "scenes", 0, "entries", 0, "dialogue", "translations", "pl", "text"], "Mało brakowało."),
            ("l2", ["payload", "scenes", 0, "entries", 1, "dialogue", "translations", "pl", "text"], "Nic ci nie jest?"),
        ])
        self.assertEqual([(u.key, u.speaker, u.gender) for u in before.units], [("l1", "Setsuna", "F"), ("l2", "Rinne", "M")])
        self.assertEqual([u.source for u in after.units], ["That was close.", "Are you all right?"])

    def test_tuple_rows_use_explicit_indexes_without_losing_voice_or_column_order(self):
        config = recipe(["rows", EACH], identity={"mode": "field", "value": ref("/0")},
                        source="/3", targets=["/4"], speaker="/1", gender="/2")
        before, after = self.assert_edit_only("tuple_rows.json", config, [
            ("1", ["rows", 0, 4], "Witaj."), ("2", ["rows", 1, 4], ""),
        ])
        self.assertEqual([(u.key, u.source, u.speaker, u.gender) for u in before.units], [
            ("1", "Hello there.", "Karen", "F"), ("2", "Hello!", "Rinne", "M"),
        ])
        self.assertEqual([u.target for u in after.units], ["Witaj.", ""])

    def test_character_catalog_resolves_name_gender_and_preserves_catalog(self):
        config = recipe(["dialogues", EACH], source="/text", targets=["/translation"],
                        characters={"records": ["cast", EACH], "id": {"mode": "key"},
                                    "link": ref("/actor_id"), "name": ref("/name"), "gender": ref("/gender")})
        before, after = self.assert_edit_only("catalog_join.json", config, [
            ("d1", ["dialogues", 0, "translation"], "Pewnie jesteś zmęczony."),
            ("d2", ["dialogues", 1, "translation"], "W porządku."),
            ("narration", ["dialogues", 2, "translation"], "Morze było spokojne."),
        ])
        self.assertEqual([(u.speaker, u.gender) for u in before.units], [("Karen", "F"), ("Rinne", "M"), (None, "unknown")])
        self.assertEqual([u.source for u in before.units], [u.source for u in after.units])

    def test_locale_maps_create_only_missing_target_leaf(self):
        config = recipe(["entries", EACH], source="/text/en", targets=["/text/pl"],
                        speaker="/speaker", gender="/sex")
        before, after = self.assert_edit_only("locale_maps.json", config, [
            ("one", ["entries", 0, "text", "pl"], "Witaj!"),
            ("two", ["entries", 1, "text", "pl"], "Do widzenia."),
        ])
        self.assertEqual([u.source for u in before.units], ["Welcome", "Goodbye"])
        self.assertEqual([u.target for u in before.units], ["Witaj", None])
        self.assertEqual([u.target for u in after.units], ["Witaj!", "Do widzenia."])

    def test_literal_container_tokens_handle_dots_slashes_tilde_and_unicode(self):
        config = recipe(["scene.data", "lines/a~b", EACH], identity={"mode": "path"},
                        source="/text", speaker="/speaker", gender="/gender")
        before, after = self.assert_edit_only("unusual_container_keys.json", config, [
            ("json:/scene.data/lines~1a~0b/01", ["scene.data", "lines/a~b", "01", "text"], "Dokładne ścieżki są ważne."),
            ("json:/scene.data/lines~1a~0b/line.2~1雪~0", ["scene.data", "lines/a~b", "line.2/雪~", "text"], "Unicode i znaki przetrwały."),
        ])
        self.assertEqual(len(before.units), 2)
        self.assertEqual(after.units[-1].speaker, "Rinne")

    def test_ancestor_references_use_explicit_parent_depth(self):
        config = recipe(["chapters", EACH, "lines", EACH], source="/text", targets=["/target"])
        config["mapping"]["speaker"] = ref("/speaker/name", "ancestor", levels=2)
        config["mapping"]["gender"] = ref("/speaker/gender", "ancestor", levels=2)
        before, _ = self.assert_edit_only("inherited_speaker.json", config, [
            ("k1", ["chapters", 0, "lines", 0, "target"], "Witaj z powrotem."),
            ("r1", ["chapters", 1, "lines", 0, "target"], "Odpocznijmy."),
        ])
        self.assertEqual([(u.speaker, u.gender) for u in before.units], [("Karen", "F"), ("Karen", "F"), ("Rinne", "M")])

    def test_recursive_selection_with_typed_filter_ignores_metadata_text(self):
        config = recipe([{"descendants": True}], source="/text", targets=["/target"], speaker="/speaker",
                        filters=[{"value": ref("/type"), "equals": "line"}])
        before, after = self.assert_edit_only("recursive_events.json", config, [
            ("opening", ["scene", "dialogue", "target"], "Spokojny wieczór."),
            ("door", ["scene", "branches", 0, "nested", "event", "target"], "Drzwi są otwarte."),
        ])
        self.assertEqual([u.key for u in before.units], ["opening", "door"])
        self.assertEqual([u.target for u in after.units], ["Spokojny wieczór.", "Drzwi są otwarte."])

    def test_filter_does_not_confuse_boolean_zero_or_text_false(self):
        for value, expected in [(False, "bool"), (0, "zero"), ("false", "string"), (None, "null")]:
            config = recipe(["rows", EACH], source="/text",
                            filters=[{"value": ref("/enabled"), "equals": value}])
            with self.subTest(value=value):
                document = self.registry.parse("json", read_fixture("typed_filters.json"), config)
                self.assertEqual([u.key for u in document.units], [expected])

    def test_explicit_root_metadata_can_supply_character_name(self):
        raw = b'{"speaker":"Narrator","rows":[{"id":"one","text":"The sun rose."}]}'
        config = recipe(["rows", EACH], source="/text")
        config["mapping"]["speaker"] = ref("/speaker", "root")
        document = self.registry.parse("json", raw, config)
        self.assertEqual(document.units[0].speaker, "Narrator")
        rendered = self.registry.render(document, {"one": "Wzeszło słońce."}, config)
        self.assertEqual(json.loads(rendered), {"speaker": "Narrator", "rows": [{"id": "one", "text": "Wzeszło słońce."}]})

    def test_single_root_string_and_single_root_record_are_writable(self):
        scalar_config = recipe([], identity={"mode": "path"}, source="")
        scalar = self.registry.parse("json", b'"Hello"', scalar_config)
        self.assertEqual([(u.key, u.source) for u in scalar.units], [("json:", "Hello")])
        self.assertEqual(json.loads(self.registry.render(scalar, {"json:": "Cześć"}, scalar_config)), "Cześć")
        object_config = recipe([], source="/text", targets=["/translation"], speaker="/speaker")
        raw = b'{"id":"root","text":"Hello","speaker":"Karen","revision":4}'
        document = self.registry.parse("json", raw, object_config)
        output = self.registry.render(document, {"root": "Cześć"}, object_config)
        self.assertEqual(json.loads(output), {"id": "root", "text": "Hello", "speaker": "Karen", "revision": 4, "translation": "Cześć"})

    def test_embedded_speaker_markers_can_be_imported_intact_without_guessing(self):
        config = recipe(["rows", EACH], source="/message", targets=["/target"])
        before, after = self.assert_edit_only("regex_speaker.json", config, [
            ("line-1", ["rows", 0, "target"], "[Karen|F] Cześć, {player_name}!"),
            ("line-2", ["rows", 1, "target"], "[Rinne|M] Jesteś tam?"),
        ])
        self.assertEqual(before.units[0].source, "[Karen|F] Hello, {player_name}!")
        self.assertEqual([(u.speaker, u.gender) for u in before.units], [(None, "unknown"), (None, "unknown")])
        self.assertEqual(after.units[0].target, "[Karen|F] Cześć, {player_name}!")

    def test_ascii_json_can_translate_unicode_without_losing_escaped_metadata(self):
        config = recipe(["rows", EACH], source="/text", targets=["/target"])
        config["encoding"] = "ascii"
        original = {"rows": [{"id": "one", "text": "Hello", "target": ""}],
                    "character_metadata": {"name": "枢都 夏蓮", "portrait": "日本語.png"}}
        raw = json.dumps(original, ensure_ascii=True).encode("ascii")
        document = self.registry.parse("json", raw, config)
        translated = "Cześć! Świeży śnieg ❄"
        rendered = self.registry.render(document, {"one": translated}, config)
        rendered.decode("ascii")
        expected = deepcopy(original)
        expected["rows"][0]["target"] = translated
        self.assertEqual(json.loads(rendered), expected)
        reparsed = self.registry.parse("json", rendered, config)
        self.assertEqual(reparsed.units[0].source, "Hello")
        self.assertEqual(reparsed.units[0].target, translated)

    def test_explicit_empty_narrator_is_distinct_from_missing_character_metadata(self):
        config = recipe(["rows", EACH], source="/text", targets=["/translation"], speaker="/speaker")
        raw = json.dumps({"rows": [
            {"id": "narrator", "text": "The sea was calm.", "speaker": ""},
            {"id": "null", "text": "No speaker declared.", "speaker": None},
            {"id": "missing", "text": "No speaker property."},
            {"id": "named", "text": "Hello.", "speaker": "Karen"},
        ]}).encode()
        document = self.registry.parse("json", raw, config)
        self.assertEqual([u.speaker for u in document.units], ["", None, None, "Karen"])
        rendered = self.registry.render(document, {"narrator": "Morze było spokojne."}, config)
        reparsed = self.registry.parse("json", rendered, config)
        self.assertEqual([u.speaker for u in reparsed.units], ["", None, None, "Karen"])

    def test_preview_has_absolute_record_and_actual_target_pointers(self):
        config = recipe(["rows", EACH], targets=["/target", "/raw"], required=[ref("/ready")])
        config["mapping"]["sources"] = [ref("/source"), ref("/fallback")]
        document = self.registry.parse("json", read_fixture("fallback_and_empty.json"), config)
        adapter = self.registry.get("json")
        self.assertEqual(adapter.preview_targets(document), ["/rows/1/target", "/rows/2/raw", "/rows/3/target", "/rows/4/target"])
        self.assertEqual(adapter.preview_records(document), ["/rows/1", "/rows/2", "/rows/3", "/rows/4"])

    def test_generated_nested_records_preserve_every_non_target_value(self):
        """Varied key spelling/nesting exposes accidental path or metadata edits."""
        rng = random.Random(20261014)
        keys = ["scene.data", "dialogues/a", "~source", "雪", "*", "", "01", "metadata", "text"]
        for case in range(40):
            count = rng.randint(1, 6)
            rows = []
            translations = {}
            for index in range(count):
                identity = f"case-{case}:line-{index}"
                rows.append({
                    "identity": identity,
                    "line": {"en": f"Source {case}:{index} {{player}}\n[tag]雪", "pl": "" if index % 2 else None},
                    "actor": {"name": "枢都 夏蓮" if index % 2 else "Rinne", "gender": "female" if index % 2 else "male"},
                    "voice": {"id": f"v{index}", "enabled": bool(index % 2), "settings": [None, 0, 0.125]},
                })
                translations[identity] = f"Translation {case}:{index} {{player}}\n[tag]Śnieg"
            selected = rng.sample(keys, rng.randint(1, 5))
            tree = rows
            for key in reversed(selected):
                tree = {key: tree, "preserved side branch": {"source": "Never translate this label", "values": [False, None, 0, [1, 2]], "case": case}}
            config = recipe([*selected, EACH], identity={"mode": "field", "value": ref("/identity")},
                            source="/line/en", targets=["/line/pl"], speaker="/actor/name", gender="/actor/gender")
            raw = json.dumps(tree, ensure_ascii=False).encode()
            document = self.registry.parse("json", raw, config)
            expected = deepcopy(tree)
            current = expected
            for key in selected:
                current = current[key]
            for row in current:
                row["line"]["pl"] = translations[row["identity"]]
            with self.subTest(case=case, path=selected):
                rendered = self.registry.render(document, translations, config)
                self.assertEqual(json.loads(rendered), expected)
                reparsed = self.registry.parse("json", rendered, config)
                self.assertEqual([u.source for u in reparsed.units], [u.source for u in document.units])
                self.assertEqual([(u.key, u.speaker, u.gender) for u in reparsed.units], [(u.key, u.speaker, u.gender) for u in document.units])
                self.assertEqual([u.target for u in reparsed.units], list(translations.values()))


if __name__ == "__main__":
    unittest.main()
