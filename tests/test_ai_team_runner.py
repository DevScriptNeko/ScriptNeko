from concurrent.futures import Future
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
import unittest

from scriptneko.adapters.ai_team_runner import AiTeamRunner
from scriptneko.sdk import PluginError


class AiTeamRunnerTests(unittest.TestCase):
    def setUp(self):
        self.runtime = SimpleNamespace(closing=Event(), error_logger=Mock(), executor=Mock(), ai_team_presence=Mock())
        self.team, self.provider = Mock(), Mock()
        self.claim = dict(run=dict(id='r', project_id='p', actor_id=1),
            attempt=dict(id='a', role='translator', number=1), context={}, roleplan={},
            entries=[dict(id=1, source_text='Hello!', target_text='', candidate_text='Cześć!')])
        self.team.claim.return_value = self.claim
        self.team.should_cancel.return_value = False
        self.runner = AiTeamRunner(self.runtime, self.team, self.provider)

    def test_one_worker_and_no_backlog_or_submission_after_close(self):
        future = Future()
        self.runtime.executor.return_value.submit.return_value = future
        self.runner.tick()
        self.runner.tick()
        self.runtime.executor.assert_called_once_with(1)
        self.runtime.executor.return_value.submit.assert_called_once()
        future.set_result(None)
        self.runtime.closing.set()
        self.runner.tick()
        self.runtime.executor.return_value.submit.assert_called_once()

    def test_persists_request_and_response_before_completion(self):
        order = []
        self.team.capture_request.side_effect = lambda *args: order.append('request')
        self.team.capture_response.side_effect = lambda *args: order.append('response')
        self.team.complete_attempt.side_effect = lambda *args: order.append('complete')
        results = [dict(entry_id=1, target_text='Cześć!', rationale='', issues=[], verdict='revise')]
        def execute(*args, on_request, on_response):
            on_request('system', 'user')
            on_response('1::Cześć!', 14)
            order.append('parse')
            return results
        self.provider.execute.side_effect = execute
        self.assertEqual(self.runner.run_once(), 'r')
        self.assertEqual(order, ['request', 'response', 'parse', 'complete'])
        self.assertEqual(self.team.complete_attempt.call_args.args[-1], results)
        self.team.fail_attempt.assert_not_called()

    def test_timeout_uncertain_and_no_paid_retry(self):
        self.provider.execute.side_effect = TimeoutError('contains-private-key')
        self.runner.run_once()
        args, kwargs = self.team.fail_attempt.call_args
        self.assertEqual(args[-1], 'uncertain')
        self.assertTrue(kwargs['uncertain'])
        self.provider.execute.assert_called_once()
        self.team.complete_attempt.assert_not_called()

    def test_received_response_recovery_never_calls_provider_or_reserves_again(self):
        self.claim['recovered'] = True
        self.provider.parse_saved.return_value = [dict(entry_id=1,target_text='Cześć!',rationale='')]
        self.runner.run_once()
        self.provider.parse_saved.assert_called_once()
        self.provider.execute.assert_not_called()
        self.team.capture_request.assert_not_called()
        self.team.capture_response.assert_not_called()
        self.team.complete_attempt.assert_called_once()

    def test_known_output_failure_is_held_for_manual_review(self):
        self.provider.execute.side_effect = PluginError('private model detail', code='invalid')
        self.runner.run_once()
        args, kwargs = self.team.fail_attempt.call_args
        self.assertEqual(args[-1], 'invalid')
        self.assertFalse(kwargs['uncertain'])
        self.team.complete_attempt.assert_not_called()

    def test_unknown_error_does_not_copy_private_exception(self):
        self.provider.execute.side_effect = RuntimeError('private-key')
        self.runner.run_once()
        self.assertEqual(self.team.fail_attempt.call_args.args[-1], 'provider')

    def test_idle_and_closing_do_not_claim_paid_work(self):
        self.runtime.closing.set()
        self.assertIsNone(self.runner.run_once())
        self.team.claim.assert_not_called()
        self.runtime.closing.clear()
        self.team.claim.return_value = None
        self.assertIsNone(self.runner.run_once())
        self.provider.execute.assert_not_called()

    def test_control_cancel_between_claim_and_dispatch_does_not_call_provider(self):
        self.team.should_cancel.return_value = True
        self.runner.run_once()
        self.provider.execute.assert_not_called()
        self.assertEqual(self.team.fail_attempt.call_args.args[-1], 'cancelled')

    def test_provider_scope_cannot_write_host_documents(self):
        from scriptneko.adapters.plugin_host import PluginHost
        from scriptneko.sdk._scope import current
        host = PluginHost(self.runtime, 'fixture', ('documents.write',), None)
        def execute(*args, **kwargs):
            scope = current.get()
            self.assertEqual(scope.surface, 'ai_team')
            self.assertTrue(scope.readonly)
            with self.assertRaises(PluginError) as denied:
                host.guard('documents.write', write=True)
            self.assertEqual(denied.exception.code, 'context')
            return []
        self.provider.execute.side_effect = execute
        self.runner.run_once()


if __name__ == '__main__':
    unittest.main()
