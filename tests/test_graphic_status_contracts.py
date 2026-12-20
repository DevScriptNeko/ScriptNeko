"""Five current work states, strict AI CAS and inert historical evidence."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from jsonschema import Draft202012Validator, ValidationError

from scriptneko.domain.ai_assistant_graphics import validate_actions
from scriptneko.domain.ai_assistant_tools import validate_request
from scriptneko.domain.graphic_actions import ACTION_SCHEMAS, validate
from scriptneko.domain.project_graphics import STATES
from scriptneko.project_packages.graphic_ai_workflow import upgrade_archived_sections
from scriptneko.services.edits import EditError
from scriptneko.services.mcp_graphics import SPECS


class GraphicStatusContractTests(unittest.TestCase):
    def action(self, status='todo'):
        return dict(name='update_graphic_text',arguments=dict(graphic_id='a'*32,locale='pl',
            expected_revision=0,expected_graphic_revision=0,expected_source_version_id='b'*32,
            expected_version_id=None,expected_review_revision=None,status=status))

    def test_ai_and_mcp_accept_only_the_five_current_states_and_require_status_cas(self):
        self.assertEqual(STATES,('not_started','todo','in_progress','in_review','approved'))
        tool=next(spec for spec in SPECS if spec['name']=='update_graphic_text')
        for status in STATES:
            action=self.action(status)
            self.assertEqual(validate(action),action)
            Draft202012Validator(ACTION_SCHEMAS[action['name']]).validate(action['arguments'])
            Draft202012Validator(tool['inputSchema']).validate(action['arguments']|dict(project_id='c'*32,operation_id='d'*32))
            validate_request(dict(name='list_graphics',status=status))
        for status in ('stale','changes_requested','untranslated'):
            with self.subTest(status=status),self.assertRaises(EditError):validate(self.action(status))
            with self.subTest(status=status),self.assertRaises(EditError):validate_request(dict(name='list_graphics',status=status))
        for field in ('expected_version_id','expected_review_revision'):
            action=self.action();del action['arguments'][field]
            with self.subTest(field=field),self.assertRaises(EditError):validate(action)
            with self.subTest(field=field),self.assertRaises(ValidationError):
                Draft202012Validator(tool['inputSchema']).validate(action['arguments']|dict(project_id='c'*32,operation_id='d'*32))

    def test_text_only_action_needs_no_review_cas_and_published_ai_schemas_match(self):
        action=self.action();action['arguments'].pop('status')
        action['arguments'].pop('expected_version_id');action['arguments'].pop('expected_review_revision')
        action['arguments']['notes']='Keep this exact wording'
        validate(action)
        schema=json.loads((Path(__file__).resolve().parents[1]/'schemas/ai-assistant.openapi.json').read_text(encoding='utf-8'))
        for name in ('GraphicAction','GraphicCanonicalAction'):
            self.assertEqual(schema['components']['schemas'][name]['oneOf'][1]['properties']['arguments'],
                             ACTION_SCHEMAS['update_graphic_text'])

    def test_chat_status_is_bound_to_current_version_review_not_a_historical_preview(self):
        action=self.action()|dict(rationale='Move current work to the queue')
        snapshot=dict(graphic_id='a'*32,locale='pl',graphic_revision=0,current_source_version_id='b'*32,
            localization=dict(revision=0,current_version_id='e'*32),
            versions=[dict(id='e'*32,review_revision=3),dict(id='f'*32,review_revision=8)])
        evidence=[dict(id='a'*32,localization={},_snapshot=snapshot)]
        action['arguments'].update(expected_version_id='e'*32,expected_review_revision=3)
        self.assertEqual(validate_actions([action],evidence,{}),[action])
        for values in (dict(expected_version_id='f'*32,expected_review_revision=8),
                       dict(expected_version_id='e'*32,expected_review_revision=2)):
            changed=deepcopy(action);changed['arguments'].update(values)
            with self.subTest(values=values),self.assertRaises(EditError) as caught:
                validate_actions([changed],evidence,{})
            self.assertEqual(caught.exception.code,'response_invalid')

    def test_explicit_old_archive_adoption_changes_live_rows_but_keeps_frozen_evidence(self):
        sections=dict(project_graphics=[dict(id='graphic',current_source_version_id='source2')],
            project_graphic_versions=[dict(id='version',source_version_id='source1')],
            project_graphic_localizations=[dict(graphic_id='graphic',current_version_id='version',status='approved'),
                dict(graphic_id='graphic',current_version_id=None,status='changes_requested')],
            ai_team_runs=[dict(kind='graphics',source=dict(workflow='graphics_localization'),
                snapshot=dict(localization=dict(status='changes_requested')),request='Exact changes_requested text')])
        frozen=deepcopy(sections['ai_team_runs'])
        upgrade_archived_sections(sections,61)
        self.assertEqual([row['status'] for row in sections['project_graphic_localizations']],['todo','todo'])
        self.assertEqual(sections['ai_team_runs'],frozen)
        current=deepcopy(sections);upgrade_archived_sections(current,62)
        self.assertEqual(current,sections)


if __name__ == '__main__':
    unittest.main()
