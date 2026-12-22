"""Historical SN01 imports in a disposable, deliberately small SQLite copy."""
from contextlib import closing
import json
import sqlite3
from unittest.mock import patch

import pytest

from audit_import_pairs import main, suspect_pairs


PLAN = "a" * 32
OTHER = "b" * 32
LEFT, RIGHT = "Go left", "Go right"


@pytest.fixture
def history(tmp_path):
    with closing(sqlite3.connect(tmp_path / "translator.db")) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            CREATE TABLE documents(id PRIMARY KEY, project_id, file_key);
            CREATE TABLE translator_editor_entries(id PRIMARY KEY, document_id, unit_id, source_text, target_text);
            CREATE TABLE translator_editor_history(
                entry_id, revision, operation_id, old_source_text, new_source_text,
                old_text, new_text, edited_at DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE document_import_plans(id PRIMARY KEY, document_id, applied_result);
            CREATE TABLE translator_translation_memory(
                id PRIMARY KEY, project_id, source_text, target_text, source_locale, target_locale,
                UNIQUE(project_id, source_locale, target_locale, source_text)
            );
            INSERT INTO documents VALUES ('doc', 'project', 'directions.json');
            INSERT INTO translator_editor_entries VALUES
                (1, 'doc', 'a', 'Hello', 'Hi'), (2, 'doc', 'b', 'Go right', 'Go left');
            INSERT INTO translator_translation_memory VALUES
                (3, 'project', 'Go right', 'Go left', 'en', 'pl'),
                (4, 'different', 'Go right', 'Go left', 'en', 'pl'),
                (5, 'project', 'Go right', 'Right', 'en', 'it');
        """)
        db.executemany("INSERT INTO document_import_plans VALUES (?,?,?)", [
            (PLAN, "doc", "{}"), (OTHER, "doc", "{}"),
            ("pending", "doc", None), ("foreign", "other", "{}"),
        ])
        yield db


def record(db, revision, operation, old_source, new_source, target=None, *, old=None, entry=2):
    db.execute("""INSERT INTO translator_editor_history(
        entry_id, revision, operation_id, old_source_text, new_source_text, old_text, new_text)
        VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (entry, revision, operation, old_source, new_source, old, target))


def test_stale_source_accepted_on_later_import(history):
    record(history, 1, PLAN, LEFT, RIGHT)
    record(history, 1, "manual", "Hello", "Hello", "Hi", entry=1)
    record(history, 2, OTHER, RIGHT, RIGHT, LEFT)
    before = history.total_changes
    pair, = suspect_pairs(history)
    assert history.total_changes == before
    assert (pair["entry_id"], pair["unit_id"], pair["steps"], pair["revision"]) == (2, "b", 2, 2)
    assert (pair["source_text"], pair["target_text"]) == (RIGHT, LEFT)
    assert (pair["memory_id"], pair["still_in_entry"]) == (3, 1)
    assert pair["category"] == "applied_plans"


@pytest.mark.parametrize(("translation", "sources"), [
    pytest.param("Cześć", [LEFT, "Go ahead", RIGHT], id="two-changes"),
    pytest.param("Hello", [LEFT, RIGHT], id="explicit-same-as-source"),
])
def test_historical_pair_saved_after_transfer(history, translation, sources, tmp_path, capsys):
    # Format 4 retained the entry history but omitted the import plans.
    # Recreate an already accepted bad pair independently of the current importer.
    history.execute("DELETE FROM document_import_plans WHERE id=?", (PLAN,))
    history.execute("UPDATE translator_editor_entries SET target_text=? WHERE id=1", (translation,))
    record(history, 1, "edit-a", "Hello", "Hello", translation, entry=1)
    for rev, (old, new) in enumerate(zip(sources, sources[1:]), 1):
        record(history, rev, f"{rev:032x}", old, new)
    record(history, len(sources), OTHER, RIGHT, RIGHT, LEFT)
    history.commit()
    before = history.total_changes
    pair, = suspect_pairs(history)
    assert (pair["category"], pair["unit_id"], pair["steps"]) == ("missing_source_plans", "b", len(sources))
    assert (pair["source_text"], pair["target_text"], pair["memory_id"]) == (RIGHT, LEFT, 3)
    assert pair["still_in_entry"] == 1
    assert history.total_changes == before
    path = tmp_path / "translator.db"
    original = path.read_bytes()
    main([str(path)])
    result = json.loads(capsys.readouterr().out)
    assert result == {k: v for k, v in pair.items() if k not in {"source_text", "target_text"}}
    assert path.read_bytes() == original


def test_transfer_with_no_saved_pair_is_clean(history):
    history.execute("UPDATE document_import_plans SET document_id='original' WHERE id=?", (PLAN,))
    history.execute("UPDATE translator_editor_entries SET target_text=NULL WHERE id=2")
    history.execute("DELETE FROM translator_translation_memory")
    record(history, 1, "edit-a", "Hello", "Hello", "Cześć", entry=1)
    record(history, 1, PLAN, LEFT, RIGHT)
    assert list(suspect_pairs(history)) == []


def test_missing_old_operation_with_continuous_history_and_no_memory(history):
    history.execute("DELETE FROM translator_translation_memory")
    record(history, 1, None, LEFT, RIGHT)
    record(history, 2, OTHER, RIGHT, RIGHT, LEFT)
    record(history, 3, "manual", RIGHT, RIGHT, "W prawo", old=LEFT)
    history.execute("UPDATE translator_editor_entries SET target_text='W prawo' WHERE id=2")
    pair, = suspect_pairs(history)
    assert (pair["category"], pair["steps"]) == ("missing_source_plans", 2)
    assert pair["memory_id"] is None and not pair["still_in_entry"]


def test_original_project_plan_does_not_confirm_a_restored_document(history):
    history.execute("UPDATE document_import_plans SET document_id='original' WHERE id=?", (PLAN,))
    record(history, 1, PLAN + "_10000", LEFT, RIGHT)
    record(history, 2, "metadata", RIGHT, RIGHT)
    record(history, 3, OTHER + "_10000", RIGHT, RIGHT, LEFT)
    pair, = suspect_pairs(history)
    assert (pair["category"], pair["steps"]) == ("missing_source_plans", 3)


@pytest.mark.parametrize("manual", ["", RIGHT, "W prawo"])
def test_transfer_cannot_cross_an_explicit_translation(history, manual):
    record(history, 1, "c" * 32, LEFT, RIGHT)
    record(history, 2, "manual", RIGHT, RIGHT, manual)
    record(history, 3, "clear", RIGHT, RIGHT, None, old=manual)
    record(history, 4, OTHER, RIGHT, RIGHT, LEFT)
    assert list(suspect_pairs(history)) == []


@pytest.mark.parametrize("old", ["", "W prawo", RIGHT])
def test_transfer_does_not_flag_replacing_a_previous_target(history, old):
    record(history, 1, "c" * 32, LEFT, RIGHT)
    record(history, 2, OTHER, RIGHT, RIGHT, LEFT, old=old)
    assert list(suspect_pairs(history)) == []


def test_transfer_does_not_flag_explicit_blank_equal_to_former_source(history):
    record(history, 1, "c" * 32, "", RIGHT)
    record(history, 2, OTHER, RIGHT, RIGHT, "")
    assert list(suspect_pairs(history)) == []


@pytest.mark.parametrize(("revision", "source", "operation", "target"), [
    (3, RIGHT, OTHER, LEFT), (None, RIGHT, OTHER, LEFT), (2, "Go ahead", OTHER, LEFT),
    (2, RIGHT, "manual", LEFT), (2, RIGHT, "d" * 32, LEFT), (2, RIGHT, "pending", LEFT),
    (2, RIGHT, "foreign", LEFT), (2, RIGHT, OTHER, ""), (2, RIGHT, OTHER, RIGHT),
])
def test_missing_plans_require_continuity_and_final_receipt(history, revision, source, operation, target):
    record(history, 1, "c" * 32, LEFT, RIGHT)
    record(history, revision, operation, source, source, target)
    assert list(suspect_pairs(history)) == []


def test_unapplied_source_plan_is_not_a_missing_receipt(history):
    history.execute("UPDATE document_import_plans SET applied_result=NULL WHERE id=?", (PLAN,))
    record(history, 1, PLAN, LEFT, RIGHT)
    record(history, 2, OTHER, RIGHT, RIGHT, LEFT)
    assert list(suspect_pairs(history)) == []


def test_old_source_across_revisions_and_large_batches_survives_only_in_memory(history):
    record(history, 4, PLAN + "_10000", LEFT, "Go ahead")
    record(history, 5, "speaker-edit", "Go ahead", "Go ahead")
    record(history, 6, "third-plan", "Go ahead", RIGHT)
    history.execute("INSERT INTO document_import_plans VALUES ('third-plan','doc','{}')")
    record(history, 7, OTHER + "_20000", RIGHT, RIGHT, LEFT)
    record(history, 8, "manual", RIGHT, RIGHT, "Right", old=LEFT)
    history.execute("UPDATE translator_editor_entries SET target_text='Right' WHERE id=2")
    history.execute("INSERT INTO translator_translation_memory VALUES (7,'project', ?, ?, 'en','de')", (RIGHT, LEFT))
    pairs = list(suspect_pairs(history))
    assert [(p["memory_id"], p["target_locale"], p["still_in_entry"], p["steps"]) for p in pairs] == [
        (3, "pl", 0, 4), (7, "de", 0, 4)]


@pytest.mark.parametrize("operation", ["manual", "pending", "foreign", PLAN + "_1", PLAN + "_1x0000"])
def test_both_changes_require_confirmed_imports_for_this_document(history, operation):
    record(history, 1, operation, LEFT, RIGHT)
    record(history, 2, OTHER, RIGHT, RIGHT, LEFT)
    record(history, 1, PLAN, LEFT, RIGHT, entry=1)
    record(history, 2, operation, RIGHT, RIGHT, LEFT, entry=1)
    assert list(suspect_pairs(history)) == []


@pytest.mark.parametrize("manual", ["", RIGHT, "W prawo"])
def test_never_match_another_unit_or_cross_an_explicit_translation(history, manual):
    record(history, 1, PLAN, LEFT, RIGHT, entry=1)
    record(history, 1, OTHER, RIGHT, RIGHT, LEFT)
    record(history, 2, "manual", RIGHT, RIGHT, manual, entry=1)
    record(history, 3, "clear", RIGHT, RIGHT, None, old=manual, entry=1)
    record(history, 4, OTHER, RIGHT, RIGHT, LEFT, entry=1)
    assert list(suspect_pairs(history)) == []


def test_repeated_source_and_explicit_targets_are_not_collisions(history):
    record(history, 1, PLAN, LEFT, RIGHT)
    record(history, 2, OTHER, RIGHT, LEFT, LEFT)
    record(history, 1, PLAN, LEFT, RIGHT, LEFT, old="", entry=1)
    assert list(suspect_pairs(history)) == []


def test_match_with_unknown_revision_preserves_evidence(history):
    record(history, None, PLAN, LEFT, RIGHT, LEFT)
    pair, = suspect_pairs(history)
    assert pair["steps"] == 1
    assert pair["revision"] is None


def test_one_step_match_without_memory_and_cli_privacy(history, tmp_path, capsys):
    record(history, 1, PLAN, LEFT, RIGHT, LEFT)
    history.execute("DELETE FROM translator_translation_memory")
    history.commit()
    path = tmp_path / "translator.db"
    original = path.read_bytes()
    def verify_connection(db):
        assert db.execute("PRAGMA query_only").fetchone()[0] == 1
        return suspect_pairs(db)

    with patch("audit_import_pairs.suspect_pairs", verify_connection):
        main([str(path)])
    public = json.loads(capsys.readouterr().out)
    assert (public["unit_id"], public["steps"], public["memory_id"]) == ("b", 1, None)
    assert "source_text" not in public and "target_text" not in public
    main(["--include-text", str(path)])
    assert json.loads(capsys.readouterr().out) == {**public, "source_text": RIGHT, "target_text": LEFT}
    assert path.read_bytes() == original
