"""Pure protocol checks need no database, keys, application or provider calls."""
import json
import unittest

from scriptneko.domain.ai_assistant import decode
from scriptneko.services.edits import EditError


class AiAssistantProtocolTests(unittest.TestCase):
    def test_plain_read_only_answers_normalize_omitted_suggestions(self):
        base = dict(type='answer', text='Three translations were saved in this period.')
        for extra in ({}, dict(proposals=[]), dict(tag_suggestions=[]), dict(graphics_actions=[]),
                      dict(proposals=[], tag_suggestions=[], graphics_actions=[])):
            with self.subTest(extra=extra):
                value = base | extra
                decoded = decode(json.dumps(value), final=True)
                self.assertEqual(decoded, value | dict(proposals=[], tag_suggestions=[]))

    def test_omitted_suggestions_do_not_hide_provided_malformed_collections(self):
        base = dict(type='answer', text='Synthetic answer.')
        for name in ('proposals', 'tag_suggestions', 'graphics_actions'):
            for bad in (None, {}, '', False, 0, [None], [dict(entry_id=999)]):
                with self.subTest(name=name, bad=bad):
                    with self.assertRaises(EditError) as error:
                        decode(json.dumps(base | {name: bad}), final=True)
                    self.assertEqual(error.exception.code, 'response_invalid')

    def test_valid_proposals_normalize_absent_tags_without_changing_provided_collections(self):
        entry = dict(id=1, document_id='d'*32, revision=1, tags_revision=0, tag_ids=[])
        proposal = dict(entry_id=1, expected_revision=1, target_text='Brama jest zamknięta.', rationale='Natural wording.')
        value = dict(type='answer', text='Suggested one translation.', proposals=[proposal])
        for final in (False, True):
            with self.subTest(final=final):
                self.assertEqual(decode(json.dumps(value), final=final, evidence=[entry]), value | dict(tag_suggestions=[]))
        for bad in (None, {}, '', False, 0, [None]):
            with self.subTest(bad=bad), self.assertRaises(EditError):
                decode(json.dumps(value | dict(tag_suggestions=bad)), evidence=[entry])

    def test_valid_tags_normalize_absent_proposals_without_changing_provided_collections(self):
        entry = dict(id=1, document_id='d'*32, revision=1, tags_revision=2, tag_ids=[])
        suggestion = dict(document_id='d'*32, entry_id=1, expected_tag_revision=2, tag_ids=['a'*32])
        value = dict(type='answer', text='Suggested one tag.', tag_suggestions=[suggestion])
        for final in (False, True):
            with self.subTest(final=final):
                self.assertEqual(decode(json.dumps(value), final=final, evidence=[entry], tag_catalog=[dict(id='a'*32)]),
                                 value | dict(proposals=[]))
        for bad in (None, {}, '', False, 0, [None]):
            with self.subTest(bad=bad), self.assertRaises(EditError):
                decode(json.dumps(value | dict(proposals=bad)), evidence=[entry], tag_catalog=[dict(id='a'*32)])

    def test_absent_auxiliary_collections_preserve_action_evidence_checks(self):
        entry = dict(id=1, document_id='d'*32, revision=1, tags_revision=2, tag_ids=[])
        base = dict(type='answer', text='Synthetic answer.')
        proposal = dict(entry_id=1, expected_revision=1, target_text='Replacement', rationale='')
        for changed in (dict(entry_id=999), dict(entry_id=True), dict(expected_revision=2), dict(expected_revision=True)):
            with self.subTest(proposal=changed), self.assertRaises(EditError):
                decode(json.dumps(base | dict(proposals=[proposal | changed])), evidence=[entry])
        for marker in ('source_truncated', 'target_truncated'):
            with self.subTest(marker=marker), self.assertRaises(EditError):
                decode(json.dumps(base | dict(proposals=[proposal])), evidence=[entry | {marker: True}])
        suggestion = dict(document_id='d'*32, entry_id=1, expected_tag_revision=2, tag_ids=['a'*32])
        for changed in (dict(entry_id=999), dict(entry_id=True), dict(document_id='b'*32),
                        dict(expected_tag_revision=3), dict(expected_tag_revision=True), dict(tag_ids=['b'*32])):
            with self.subTest(tag=changed), self.assertRaises(EditError):
                decode(json.dumps(base | dict(tag_suggestions=[suggestion | changed])), evidence=[entry],
                       tag_catalog=[dict(id='a'*32)])

    def test_valid_graphics_only_answer_normalizes_absent_dialogue_collections(self):
        action = dict(name='create_graphic_tag', arguments=dict(name='Menu', color='purple'), rationale='Group menu assets.')
        value = dict(type='answer', text='Suggested a graphics tag.', graphics_actions=[action])
        self.assertEqual(decode(json.dumps(value), final=True, facts=dict(graphic_tag_catalog=dict(tags=[]))),
                         value | dict(proposals=[], tag_suggestions=[]))
        with self.assertRaises(EditError):
            decode(json.dumps(value), final=True)

    def test_plain_answer_compatibility_keeps_strict_json_fields_and_final_phase(self):
        raw = json.dumps(dict(type='answer', text='Synthetic answer.'))
        for invalid in ('```json\n'+raw+'\n```', raw+' trailing', raw+'\n'+raw,
                        json.dumps(dict(type='tools', requests=[dict(name='weekly_progress')])),
                        '{"type":"answer","type":"answer","text":"Synthetic answer."}',
                        json.dumps(dict(type='answer', text='Synthetic answer.', extra=[])),
                        json.dumps(dict(answer=json.loads(raw))),
                        json.dumps(dict(type='tools', requests=[dict(name='weekly_progress')]))):
            with self.subTest(invalid=invalid):
                with self.assertRaises(EditError) as error:
                    decode(invalid, final=True)
                self.assertEqual(error.exception.code, 'response_invalid')

    def test_tag_additions_preserve_existing_tags_including_outside_catalog_page(self):
        document='d'*32
        entry=dict(id=1,document_id=document,revision=0,tags_revision=2,tag_ids=['a'*32])
        suggestion=dict(document_id=document,entry_id=1,expected_tag_revision=2,tag_ids=['b'*32])
        value=dict(type='answer',text='Add a term label.',proposals=[],tag_suggestions=[suggestion])
        with self.assertRaises(EditError):
            decode(json.dumps(value),evidence=[entry],tag_catalog=[dict(id='b'*32)])
        suggestion['tag_ids']=['a'*32,'b'*32]
        self.assertEqual(decode(json.dumps(value),evidence=[entry],tag_catalog=[dict(id='b'*32)])['tag_suggestions'],[suggestion])

    def test_tag_read_tools_require_canonical_id_and_bounded_literal_fields(self):
        valid=dict(type='tools',requests=[dict(name='query_tagged_entries',tag_id='a'*32,limit=10)])
        self.assertEqual(decode(json.dumps(valid)),valid)
        for request in [dict(name='query_tagged_entries',tag_id='../../etc'),dict(name='query_tagged_entries',tag_id='a'*32,limit=11),dict(name='tag_catalog',sql='SELECT 1'),dict(name='recent_dialogues',url='https://example.org')]:
            with self.assertRaises(EditError):
                decode(json.dumps(dict(type='tools',requests=[request])))
