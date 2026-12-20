# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic branch, entry, and continuation tests for Mermaid's Hazy route codec."""
from types import SimpleNamespace
import unittest

from plugins.vn_unity_container import mermaid_local_roles as roles
from scriptneko.sdk import GameAssetError


A = 'adv.talker(name=ActorA,txtid=actor_a)'
B = 'adv.talker(name=ActorB,txtid=actor_b)'
SAY = 'ui.openAdvText(txtid=phrase)'
MORE = 'ui.addAdvText(txtid=phrase)'


def script(*rows):
    return '\n'.join(f'{i}.{row}' for i, row in enumerate(rows))


def route(*rows):
    return roles.shared_actor_routes((script(*rows),))


class ActorRouteTests(unittest.TestCase):
    def test_both_arms_of_a_branch_must_agree(self):
        for result, other in [({'phrase': 'actor_a'}, A), ({}, B), ({}, 'adv.talker()')]:
            with self.subTest(other=other):
                self.assertEqual(route(A, 'dt.if($n==1,branch)', 'sys.jump(join)', 'lbl.branch',
                                       other, 'lbl.join', SAY), result)

    def test_local_subroutine_returns_its_last_actor(self):
        self.assertEqual(route(A, 'sys.jumpSub(label=helper)', SAY, 'sys.end()',
                               'lbl.helper', B, 'adv.return()'), {'phrase': 'actor_b'})

    def test_multiple_calls_cannot_leak_one_actor_to_all_callers(self):
        self.assertEqual(route(A, 'sys.jumpSub(label=helper)', B, 'sys.jumpSub(label=helper)',
                               'sys.end()', 'lbl.helper', SAY, 'adv.return()'), {})

    def test_callback_and_unreferenced_entry_do_not_inherit_the_last_actor(self):
        for op in ('adv.setTapWorld(label=target)', 'sys.call(label=target)', 'sys.wait()'):
            with self.subTest(op=op):
                self.assertEqual(route(A, op, 'lbl.target', SAY), {})

    def test_actor_must_agree_across_all_scenes_and_continuations(self):
        self.assertEqual(roles.shared_actor_routes((script(A, SAY), script(B, MORE))), {})
        self.assertEqual(roles.shared_actor_routes((script(A, SAY), script(A, MORE))), {'phrase': 'actor_a'})
        self.assertEqual(roles.shared_actor_routes((script(A, SAY), script(SAY))), {})

    def test_closed_menu_includes_dispatch_actor(self):
        for speaker, expected in [(A, {'phrase': 'actor_a'}), (B, {})]:
            self.assertEqual(route(A, 'adv.setSelectItem(label=target)', speaker, 'adv.startSelect()',
                                   'ui.resultLabel()', 'sys.end()', 'lbl.target', SAY), expected)

    def test_invalid_branch_structure_is_rejected(self):
        for rows in [('sys.jump(missing)',), ('lbl.a', 'lbl.a'), ('adv.setSelectItem(label=a)', 'lbl.a')]:
            with self.subTest(rows=rows), self.assertRaises(GameAssetError):
                route(*rows)

    def test_control_barriers_do_not_invent_speakers(self):
        for op in ('adv.talker()', 'adv.talker(txtid=actor_b)', 'unknown.op()', 'sys.loadScript(other)',
                   'sys.end()', 'adv.return()'):
            with self.subTest(op=op):
                self.assertEqual(route(A, op, SAY), {})

    def test_window_clear_keeps_talker_until_explicit_reset(self):
        self.assertEqual(route(A, 'adv.clearText()', SAY), {'phrase': 'actor_a'})
        self.assertEqual(route(A, 'adv.clearText()', 'adv.talker(name="",txtid=actor_a)', SAY), {})

    def test_all_locales_refuse_unknown_script_sources(self):
        scene = SimpleNamespace(state=SimpleNamespace(digest='0' * 64))
        for cls in (roles.EnglishRoutes, roles.JapaneseRoutes, roles.SimplifiedRoutes, roles.TraditionalRoutes):
            with self.subTest(cls=cls), self.assertRaises(GameAssetError):
                cls().speaker_bindings((script(A, SAY),), {'actor_a': 'Actor A'}, {'phrase'}, scene)
