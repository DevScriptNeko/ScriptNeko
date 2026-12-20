"""Large committed fixture batch must not strand a later realtime notification."""
from threading import Event
from uuid import uuid4
from unittest.mock import patch

import test_plugin_app as fixture
from fixture_data import FixtureData
from scriptneko.services.edits import Actor, Edit
from ui_edit_delivery import start_edit_delivery


class UIEditDeliveryTests(fixture.AppTestCase):
    def test_periodic_receiver_delivers_beyond_one_page_and_closes_with_runtime(self):
        runtime = fixture.application._get_current_object()
        project, document = FixtureData(runtime.paths.database).document('Fixture', 'bulk.json')
        runtime.editing.import_units(Actor(1), project, document,
            [{'unit_id': str(index), 'source_text': 'Synthetic source', 'order': index} for index in range(151)])
        entries = runtime.editing.entries(project)
        last = entries[-1]['id']
        delivered, observed = Event(), []

        def receive(event):
            observed.append(event['entry_id'])
            if event['entry_id'] == last:
                delivered.set()

        with patch.object(runtime.editing, 'observe', receive), patch.object(runtime.jobs, 'tick', side_effect=AssertionError('No jobs in UI fixture')):
            runtime.edits.apply(Actor(1), [Edit(project, document, row['id'], row['revision'],
                {'target_text': 'Target ' + row['unit_id']}) for row in entries], uuid4().hex)
            self.assertEqual(len(observed), 100)
            self.assertFalse(delivered.is_set())
            thread = start_edit_delivery(runtime)
            try:
                self.assertTrue(delivered.wait(10), 'Last page was never delivered without another command')
            finally:
                runtime.close()
            self.assertFalse(thread.is_alive())
        self.assertEqual(set(observed), {row['id'] for row in entries})
