"""Synthetic isolated-worker variant separation and fail-closed tests."""
from dataclasses import replace
import base64
from pathlib import Path
from unittest.mock import patch
import importlib
import sys
import types
import unittest

from scriptneko.sdk import FormatError
from tests.test_rewrite_rpyc import fixture, record, sequence, text

from plugins.vn_renpy_container import large_rpyc_adapter as module


def make_fixture():
    row = text('Owned [person] choice') + text('owned condition') + sequence([]) + b'\x87'
    menu = record('Menu', [('statement_start', b'h\x01'), ('items', sequence([row]))], memo=b'q\x01')
    return fixture([menu], variant='rpyc-7.4.4.1439-unlocked-literals-v1')


class VariantTests(unittest.TestCase):
    def setUp(self):
        self.codec = module.LargeCandidate()
        self.raw = make_fixture()
        self.old = {'variant': module.VARIANT}
        self.new = {'variant': module.VARIANT_V2}

    def test_old_variant_stays_readonly_new_variant_roundtrips(self):
        old = self.codec.parse(self.raw, self.old)
        new = self.codec.parse(self.raw, self.new)
        self.assertEqual(len(old.units), 0)
        self.assertEqual(len(new.units), 1)
        self.assertEqual(self.codec.render(old, {}, self.old), self.raw)
        self.assertEqual(self.codec.render(new, {}, self.new), self.raw)
        revised = self.codec.render(new, {new.units[0].key: 'Owned [person] revised'}, self.new)
        self.assertEqual(self.codec.parse(revised, self.new).units[0].source, 'Owned [person] revised')
        with self.assertRaises(FormatError):
            self.codec.render(new, {new.units[0].key: 'Deleted control'}, self.new)

    def test_variant_is_pinned_to_snapshot(self):
        document = self.codec.parse(self.raw, self.new)
        with patch.object(self.codec, '_run', side_effect=AssertionError('must not start worker')):
            with self.assertRaises(FormatError):
                self.codec.render(document, {}, self.old)
            with self.assertRaises(FormatError):
                self.codec.render(replace(document, state=replace(document.state, variant=module.VARIANT)), {}, self.new)

    def test_unknown_variant_refused_before_worker(self):
        with patch.object(self.codec, '_run', side_effect=AssertionError('must not start worker')):
            for value in ('unknown', module.VARIANT + '-extra', None, 2):
                with self.subTest(value=value), self.assertRaises(FormatError):
                    self.codec.parse(self.raw, {'variant': value})

    def test_old_worker_request_defaults_to_v1_and_unknown_worker_variant_is_refused(self):
        encoded = base64.b64encode(self.raw).decode('ascii')
        old = self.codec.parse(self.raw, self.old)
        legacy = self.codec._run({'op': 'parse', 'raw': encoded})
        self.assertEqual(legacy['projection_sha256'], old.state.projection_digest)
        with self.assertRaises(FormatError):
            self.codec._run({'op': 'parse', 'variant': 'unknown', 'raw': encoded})

    def test_configuration_validator_retains_public_none_contract(self):
        self.assertIsNone(self.codec.validate_config(self.old))
        self.assertIsNone(self.codec.validate_config(self.new))


if __name__ == '__main__':
    unittest.main()
