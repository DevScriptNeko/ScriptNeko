# SPDX-License-Identifier: GPL-3.0-only
from unittest import TestCase
from unittest.mock import patch
from threading import Thread

from scriptneko.sdk import GameAssetError
from plugins.vn_unity_container import investigations_validated_blocks as subject
from plugins.vn_unity_container.circus_storage import pack


class PrivateValidatedBlocks(TestCase):
    def setUp(self):
        self.body = bytes(range(251)) * 900
        self.raw = pack(self.body)
        self.cache = subject.ValidatedBlocks(2)
        self.enterContext(self.cache.operation())

    def decode(self, raw=None, **kw):
        return self.cache.decode(self.raw if raw is None else raw,
            kw.get('expected', len(self.body)), kw.get('method', 3),
            kw.get('limit', 1024 * 1024), kw.get('check', lambda: None))

    def test_exact_native_bytes_and_metadata_only_bounded_lru(self):
        self.assertEqual(self.decode(), self.body)
        self.assertEqual(self.decode(), self.body)
        self.assertEqual(self.decode(method=2), self.body)
        self.assertEqual(self.decode(limit=2 * 1024 * 1024), self.body)
        self.assertEqual(len(self.cache._seen), 2)
        for key, value in self.cache._seen.items():
            self.assertEqual(tuple(type(v) for v in key), (int, int, int, int, bytes))
            self.assertEqual(len(key[-1]), 32)
            self.assertIs(value, True)

    def test_hit_reuses_only_previously_accepted_grammar(self):
        try:
            import lz4.block
        except ImportError:
            self.skipTest('Optional native acceleration is unavailable')
        with patch.object(subject, 'strict_decode', wraps=subject.strict_decode) as strict:
            self.assertEqual(self.decode(), self.body)
            self.assertEqual(self.decode(), self.body)
            self.assertEqual(strict.call_count, 1)
            # Changed method/limit require their own independent validation.
            self.assertEqual(self.decode(method=2), self.body)
            self.assertEqual(strict.call_count, 2)
            with self.assertRaises(GameAssetError):
                self.decode(self.raw + b'\0')
            self.assertEqual(strict.call_count, 3)

    def test_fallback_and_malformed_inputs_are_not_promoted_to_trusted_cache(self):
        self.decode()
        with patch.dict('sys.modules', {'lz4': None, 'lz4.block': None}):
            self.assertEqual(self.decode(), self.body)
        before = tuple(self.cache._seen)
        for raw in (self.raw[:-1], b'\0\0', b''):
            with self.assertRaises(GameAssetError):
                self.decode(raw)
        for kw in ({'expected': True}, {'expected': len(self.body) + 1},
                   {'limit': len(self.body) - 1}, {'method': 0}):
            with self.assertRaises(GameAssetError):
                self.decode(**kw)
        self.assertEqual(tuple(self.cache._seen), before)

    def test_cancellation_is_checked_on_hits_and_native_size_is_still_verified(self):
        self.decode()
        class Cancelled(Exception):
            pass
        def stop():
            raise Cancelled()
        with self.assertRaises(Cancelled):
            self.decode(check=stop)
        try:
            import lz4.block
        except ImportError:
            return
        with patch('lz4.block.decompress', return_value=b'wrong'):
            with self.assertRaises(GameAssetError):
                self.decode()

    def test_zero_output_and_strict_type_or_ratio_budgets(self):
        self.assertEqual(self.cache.decode(b'\0', 0, 3, 1, lambda: None), b'')
        self.assertEqual(self.cache.decode(b'\0', 0, 3, 1, lambda: None), b'')
        for args in ((bytearray(self.raw), len(self.body), 3, 1024**2),
                     (self.raw, len(self.body), True, 1024**2),
                     (b'\0', 2048, 3, 4096)):
            with self.assertRaises(GameAssetError):
                self.cache.decode(*args, lambda: None)
        for bound in (True, 0, 131073):
            with self.assertRaises(GameAssetError):
                subject.ValidatedBlocks(bound)

    def test_no_validation_claim_survives_an_operation_or_is_loaded_externally(self):
        other = subject.ValidatedBlocks(2)
        with other.operation():
            self.assertEqual(other.decode(self.raw, len(self.body), 3, 1024**2, lambda: None), self.body)
            with other.operation():
                self.assertEqual(len(other._seen), 1)
            self.assertEqual(len(other._seen), 1)
        self.assertEqual(len(other._seen), 0)
        self.assertEqual(other.decode(self.raw, len(self.body), 3, 1024**2, lambda: None), self.body)
        self.assertEqual(len(other._seen), 0)
        with self.assertRaises(RuntimeError):
            with other.operation():
                other.decode(self.raw, len(self.body), 3, 1024**2, lambda: None)
                raise RuntimeError('Owned cancellation')
        self.assertEqual(len(other._seen), 0)
        self.assertIsNone(other._owner)

    def test_another_operation_can_cancel_while_waiting_for_the_instance(self):
        # setUp owns the first operation in this thread. The waiting caller
        # must still observe cancellation without taking or clearing its cache.
        errors=[];calls=[]
        class Cancelled(Exception):
            pass
        def check():
            calls.append(1)
            if len(calls)>=2:
                raise Cancelled()
        def waiting():
            try:
                with self.cache.operation(check):
                    errors.append('Unexpectedly acquired another thread operation')
            except Cancelled:
                errors.append('cancelled')
        self.decode();original=tuple(self.cache._seen)
        worker=Thread(target=waiting);worker.start();worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors,['cancelled'])
        self.assertEqual(tuple(self.cache._seen),original)
