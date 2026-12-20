"""Fixture setup and teardown failures remain attributed to their unittest case."""
from contextlib import contextmanager
import unittest
from unittest.mock import patch
import test_plugin_app as fixture


class FixtureLifecycleTests(unittest.TestCase):
    def test_fixture_failure_reports_error_and_suite_continues_with_cleanup(self):
        events = []

        @contextmanager
        def application():
            events.append('enter')
            if len(events) == 1:
                raise RuntimeError('synthetic startup failure')
            try:
                yield
            finally:
                events.append('exit')

        class Case(fixture.AppTestCase):
            def setUp(self):
                self.addCleanup(events.append, 'case cleanup')

            def test_work(self):
                events.append('body')

        first, second = Case('test_work'), Case('test_work')
        result = unittest.TestResult()
        with patch.object(fixture, 'application_fixture', application):
            unittest.TestSuite([first, second]).run(result)
        self.assertEqual(result.testsRun, 2)
        self.assertEqual(len(result.errors), 1)
        self.assertIs(result.errors[0][0], first)
        self.assertIn('synthetic startup failure', result.errors[0][1])
        self.assertEqual(events, ['enter', 'enter', 'body', 'case cleanup', 'exit'])

    def test_failed_subclass_setup_closes_entered_application(self):
        events = []

        @contextmanager
        def application():
            try:
                yield
            finally:
                events.append('exit')

        class Case(fixture.AppTestCase):
            def setUp(self):
                self.addCleanup(events.append, 'case cleanup')
                raise RuntimeError('synthetic setup failure')

            def test_work(self):
                events.append('unexpected body')

        result = unittest.TestResult()
        with patch.object(fixture, 'application_fixture', application):
            Case('test_work').run(result)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(events, ['case cleanup', 'exit'])
