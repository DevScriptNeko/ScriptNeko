# SPDX-License-Identifier: GPL-3.0-only
"""Original scalar/inert-frame fixtures; no pickle runtime or game inputs."""
from io import BytesIO
import struct
import unittest
from unittest.mock import patch
import zlib

from plugins.vn_renpy_container import compiled as C, compiled_graph as G, paired_source as P
from scriptneko.sdk import Cancellation, FormatError, GameAssetError, NativePackageContext
from tests.test_renpy_framed85 import frame as protocol5_frame, say, word
import test_rewrite_rpyc as F

CONFIG = {'variant': C.ASCII_INT_VARIANT}


def scalar(token, *, enabled=True):
    graph = G.parse_graph(b'\x80\x02I' + token + b'\n.', ascii_int=enabled)
    return graph.nodes[graph.root]


def owned_frame(token=b'1611876338180604'):
    active = F.payload([F.say(F.text('Owned editable'), tail=[('serial', b'I' + token + b'\n')]),
        F.say(F.text('Owned untouched'))])
    return F.fixture([], variant=C.ASCII_INT_VARIANT, inner=active)


def owned_framed_version(encoded_version):
    meta = b'}(' + word('version') + encoded_version + word('key') + word('unlocked') + b'u'
    body = meta + b'](' + say('Owned editable') + b'e\x86.'
    return F.fixture([], variant=C.FRAMED_VARIANT, inner=b'\x80\x05' + protocol5_frame(body))


class IntTests(unittest.TestCase):
    def test_canonical_integer_bounds_and_distinct_bool_types(self):
        for value in (0, 1, -1, (1 << 127) - 1, -(1 << 127), 1611876338180604):
            node = scalar(str(value).encode())
            self.assertEqual((node.kind, node.value, type(node.value)), ('int', value, int))
        for token, value in ((b'00', False), (b'01', True)):
            node = scalar(token)
            self.assertEqual(node.kind, 'bool'); self.assertIs(node.value, value)
        self.assertEqual(scalar(b'+42').value, 42)
        self.assertEqual(scalar(b'-0').value, 0)

    def test_old_default_and_every_other_dialect_stay_strict(self):
        with self.assertRaises(FormatError) as caught: scalar(b'123', enabled=False)
        self.assertEqual(caught.exception.diagnostic.code, 'pickle_opcode')
        raw = owned_frame()
        codec = C.CompiledRpycLiterals()
        for variant in ({C.LEGACY_VARIANT, C.RPC2_VARIANT} | C.ADDED_VARIANTS) - C.ASCII_INT_VARIANTS:
            with self.subTest(variant=variant):
                config = {'variant': variant}
                if variant == C.FRAMED_VARIANT:
                    with self.assertRaises(FormatError) as caught:
                        codec.parse(raw, config)
                    self.assertEqual(caught.exception.diagnostic.code, 'pickle_protocol')
                    # Keep protocol 5 and the integer value fixed, changing only BININT to INT.
                    control = owned_framed_version(b'J' + struct.pack('<i', 5003000))
                    self.assertEqual([u.source for u in codec.parse(control, config).units], ['Owned editable'])
                    frame = owned_framed_version(b'I5003000\n')
                elif variant in C.LEGACY_VARIANTS:
                    frame = zlib.compress(C._frame(raw, C.ASCII_INT_VARIANT).payload) + raw[-16:]
                else:
                    frame = raw
                with self.assertRaises(FormatError) as caught:
                    codec.parse(frame, config)
                self.assertEqual(caught.exception.diagnostic.code, 'pickle_opcode')

    def test_line_terminator_whitespace_base_suffix_and_nonASCII_refuse(self):
        for token in (b'', b'+', b'-', b' 1', b'1 ', b'1\r', b'0x10', b'12L', b'001', b'+01', b'-01', b'1\x002', b'\xff'):
            with self.subTest(token=token), self.assertRaises(FormatError) as caught: scalar(token)
            self.assertEqual(caught.exception.diagnostic.code, 'pickle_integer')
        for raw in (b'\x80\x02I1', b'\x80\x02I' + b'1' * 41 + b'\n.'):
            with self.assertRaises(FormatError): G.parse_graph(raw, ascii_int=True)

    def test_overflow_and_type_flags_are_bounded(self):
        for value in (1 << 127, -(1 << 127) - 1):
            with self.assertRaises(FormatError) as caught: scalar(str(value).encode())
            self.assertEqual(caught.exception.diagnostic.code, 'limit')
        for wrong in (1, None, 'yes', object()):
            with self.assertRaises(FormatError): G.parse_graph(b'\x80\x02N.', ascii_int=wrong)
            with self.assertRaises(FormatError): G._Reader(b'\x80\x02N.', Cancellation(), ascii_int=wrong)

    def test_opaque_BINSTRING_and_UNICODE_containing_INT_bytes_do_not_dispatch(self):
        for opcode, encoded in ((b'T', b'I123\n'), (b'X', 'I123\n日本語'.encode())):
            raw = b'\x80\x02' + opcode + struct.pack('<I', len(encoded)) + encoded + b'.'
            graph = G.parse_graph(raw, ascii_int=True)
            self.assertEqual(graph.nodes[graph.root].value, encoded if opcode == b'T' else encoded.decode())

    def test_node_operation_memo_budgets_and_cancellation_remain_enforced(self):
        with patch.object(G, 'MAX_NODES', 0), self.assertRaises(FormatError): scalar(b'1')
        with patch.object(G, 'MAX_OPS', 1), self.assertRaises(FormatError): scalar(b'1')
        for raw in (b'\x80\x02I1\nq\x00q\x00.', b'\x80\x02h\x00.'):
            with self.assertRaises(FormatError): G.parse_graph(raw, ascii_int=True)
        class Stop:
            def check(self): raise InterruptedError('Owned cancellation')
        with self.assertRaises(InterruptedError): G.parse_graph(b'\x80\x02I1\n.', Stop(), ascii_int=True)

    def test_unknown_opcode_after_valid_INT_still_refuses(self):
        with self.assertRaises(FormatError) as caught: G.parse_graph(b'\x80\x02I1\n\xff.', ascii_int=True)
        self.assertEqual(caught.exception.diagnostic.code, 'pickle_opcode')

    def test_native_literal_edit_preserves_ASCII_instruction_inactive_trailer_otherkeys(self):
        codec, raw = C.CompiledRpycLiterals(), owned_frame()
        document = codec.parse(raw, CONFIG)
        self.assertEqual(codec.render(document, {}, CONFIG), raw)
        self.assertEqual(codec.render(document, {u.key: u.source for u in document.units}, CONFIG), raw)
        for target in ('Owned longer Ś日本語', '', '   '):
            changed = codec.render(document, {document.units[0].key: target}, CONFIG)
            before, after = C._frame(raw, C.ASCII_INT_VARIANT), C._frame(changed, C.ASCII_INT_VARIANT)
            self.assertIn(b'I1611876338180604\n', after.payload)
            expected = before.payload.replace(F.text('Owned editable'), F.text(target), 1)
            self.assertEqual(after.payload, expected)
            self.assertEqual((after.inactive, after.trailer), (before.inactive, before.trailer))
            fresh = codec.parse(changed, CONFIG)
            self.assertEqual(next(u for u in fresh.units if u.key == document.units[1].key), document.units[1])

    def test_complete_pair_changed_validation_accepts_only_proven_literals_with_INT(self):
        source = b'# Owned dependency; never execute.\r\n'
        raw = owned_frame(); raw = raw[:-16] + P.normalized_source_md5(source)
        names = ('game/owned.rpyc', 'game/owned.rpy')
        values = {names[0]: raw, names[1]: source}
        inputs = {name: BytesIO(value) for name, value in values.items()}
        config = {'variant': P.VARIANT, 'compiled_file': names[0], 'source_file': names[1]}
        context = NativePackageContext('en', 'en'); pair = P.PairedRpycSourceCodec()
        index = pair.inspect(inputs, config, context=context)
        document = C.CompiledRpycLiterals().parse(raw, CONFIG)
        changed = C.CompiledRpycLiterals().render(document, {document.units[0].key: 'Owned pair edit'}, CONFIG)
        outputs = {name: BytesIO() for name in names}
        pair.rebuild(inputs, index, {'compiled': BytesIO(changed)}, outputs, config, context=context)
        self.assertEqual(outputs[names[0]].getvalue(), changed)
        self.assertEqual(outputs[names[1]].getvalue(), source)
        altered = C._frame(changed, C.ASCII_INT_VARIANT).payload.replace(b'I1611876338180604\n', b'I1611876338180605\n', 1)
        framed = F.fixture([], variant=C.ASCII_INT_VARIANT, inner=altered)
        framed = framed[:-16] + P.normalized_source_md5(source)
        outputs = {name: BytesIO() for name in names}
        with self.assertRaises(GameAssetError) as caught: pair.rebuild(inputs, index, {'compiled': BytesIO(framed)}, outputs, config, context=context)
        self.assertEqual(caught.exception.code, 'opaque_change')
        self.assertTrue(all(not output.getvalue() for output in outputs.values()))


if __name__ == '__main__': unittest.main()
