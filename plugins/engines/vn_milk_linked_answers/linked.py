# SPDX-License-Identifier: GPL-3.0-only
"""Pinned inert projection of Milk Inside's two linked response tables."""

import ast
from dataclasses import dataclass, replace
from hashlib import sha256
import json
import re
import struct
import zlib

from plugins.vn_renpy_container.compiled import _frame
from plugins.vn_renpy_container.compiled_graph import parse_graph
from plugins.vn_renpy_container.compiled_ui import attrs, scalar, structural_owner, symbol
from plugins.vn_renpy_container.milk_body import (DIALECT, MilkBodyAnswers, VARIANT as BODY_VARIANT,
                                                  normalized, unicode_instruction)
from plugins.vn_renpy_container.poemwords import freeze
from scriptneko.sdk import Cancellation, Document, FormatError, Unit

VARIANT = 'steam-1392820-active-linked-input-v1'
CONFIG = {'variant': VARIANT}
BODY_CONFIG = {'variant': BODY_VARIANT}
FIRST = (
    (17228, '8a2882f3a2a487d53b12a041eb33c25eee67199bbe3377198443cc9227ae5f31'),
    (17280, '2b71827f65dd8ca5c0ccebcd9e38eba9d1b08d6aead64124838c73c5e0e8a6ce'),
    (17344, 'e9051a69fc2b62193d8f1a75b849f3e0b526ed76f67a5d8a4a4fdfecee64c3fa'),
    (17408, 'd824a584a4a943af7c40b7c2385d1db2f618895d8c723cd2e01ecf3ab721217b'),
    (17460, 'e024def0ed68ef59512b3be20ca3711971a65e3380d1c54c56a03408184675bb'),
    (17524, 'b69012e6666ab51cfceca7db49caecb1528428175ea82e48a9707bc2ef2bee71'),
)
SECOND = (
    (18765, '5964b39b0174029d0c98b937a9b91fc76dea4f0e17fce4a57b6d9944b6409ce7'),
    (18817, '0046aa7a06da05b9aa1ff07600d73fccf7f0b7bca720d7410930050d22a4540c'),
    (18869, '3cf1a94eaef49f2660e32a51cd1e20ee55efb094fa9607c7b50b6733e630f0e0'),
    (18921, 'ef0e31edd5332255d3302ae570363888e51bc6d28198fe53202dd2de13b9f614'),
    (18973, '66f2d69091b36776db8c2b97a7fd3518a3c7538ff6be92e4c04c6c5c34e017c9'),
    (18995, '5c19b6af781f49f40940e199ac6dcb419b671cf4f4e7e79a3e70a08e3392bc2f'),
    (19017, '249a4e2d095263b89b52485aa96089439ea13c538b0d35a34ae50688c5a0100d'),
    (19039, 'd17a0dd4825509a11c8cfd3c6d4a0cfbfc26e9d0d12e4f17f60fef86c4717d7f'),
)
ALIAS = re.compile(r' or (\()?(yesno|what) == u"([^"\\]+)"(?(1)\))')
LIMIT = {'yesno': 10, 'what': 25}


def digest(value):
    return sha256(value).hexdigest()


def check_word(word, variable):
    if type(word) is not str or not 1 <= len(word) <= LIMIT[variable] or not word.isalpha():
        raise FormatError('control', f'An input alias must have one to {LIMIT[variable]} letters')


def clauses(text):
    parsed = ast.parse(text, mode='eval').body
    terms = parsed.values if isinstance(parsed, ast.BoolOp) and isinstance(parsed.op, ast.Or) else (parsed,)
    for term in terms:
        if (not isinstance(term, ast.Compare) or not isinstance(term.left, ast.Name) or term.left.id not in LIMIT
                or len(term.ops) != 1 or not isinstance(term.ops[0], ast.Eq) or len(term.comparators) != 1
                or not isinstance(term.comparators[0], ast.Constant) or type(term.comparators[0].value) is not str):
            raise FormatError('native_structure', 'Unexpected terms in a linked input predicate')
        yield term.left.id, term.comparators[0].value


def add(original, terms):
    if not terms:
        return original
    clauses = []
    for key, word, linked in terms:
        equal = f'{key} == u' + json.dumps(word, ensure_ascii=False)
        clauses.append(f'({equal})' if linked else equal)
    return '(' + original + ') or ' + ' or '.join(clauses)


def separate(text, pin):
    if digest(text.encode('utf8')) == pin:
        return text, ()
    if text.startswith('('):
        for match in ALIAS.finditer(text):
            split = match.start()
            if text[split - 1] != ')' or digest(text[1:split - 1].encode('utf8')) != pin:
                continue
            original = text[1:split - 1]
            matches = tuple((key, word, bool(linked)) for linked, key, word in ALIAS.findall(text[split:]))
            if 1 <= len(matches) <= 2 and add(original, matches) == text:
                for key, term, _ in matches:
                    check_word(term, key)
                return original, matches
    raise FormatError('native_structure', 'Changed or noncanonical linked input predicate')


@dataclass(frozen=True)
class Leaf:
    start: int
    stop: int
    original: str
    terms: tuple
    additions: tuple


@dataclass(frozen=True)
class Answer:
    key: str
    variable: str
    representative: str
    leaves: tuple


def read_leaves(frame, graph, owner, pinned):
    if symbol(graph, owner) != ('renpy.ast', 'If') or not structural_owner(graph, owner):
        raise FormatError('native_structure', 'Linked input branch group is missing')
    entries = graph.nodes[attrs(graph, owner)['entries'][0]]
    if entries.kind != 'list' or len(entries.children) != len(pinned) + 1:
        raise FormatError('native_structure', 'Linked input branch count changed')
    found = []
    for row_id, (leaf_id, pin) in zip(entries.children, pinned):
        row = graph.nodes[row_id]
        leaf = graph.nodes[leaf_id]
        if (row.kind != 'tuple' or len(row.children) != 2 or leaf.kind != 'unicode'
                or scalar(graph, row.children[0]) != leaf_id
                or frame.payload[leaf.start:leaf.stop] != unicode_instruction(leaf.value)):
            raise FormatError('native_structure', 'Linked input predicate has no exclusive native literal')
        original, added = separate(leaf.value, pin)
        found.append(Leaf(leaf.start, leaf.stop, original, tuple(clauses(original)), added))
    return tuple(found)


def representative(words, variable):
    choices = [word for word in words if 1 <= len(word) <= LIMIT[variable] and word.strip() == word]
    if not choices:
        raise FormatError('native_structure', 'No confirmed source representative is enterable')
    return next((word for word in choices if word.isascii() and word.isalpha()),
                next((word for word in choices if word.isascii()), choices[0]))


def answers_for(first, second):
    answers = []
    crosses = {word: index for index, leaf in enumerate(second) for var, word in leaf.terms if var == 'yesno'}
    if len(crosses) != 4 or any(var != 'yesno' for leaf in first for var, _ in leaf.terms):
        raise FormatError('native_structure', 'The four proven links between questions changed')
    covered = set()
    for index, leaf in enumerate(first):
        normal = [word for _, word in leaf.terms if word not in crosses]
        answers.append(Answer(f'first-{index + 1}-base', 'yesno', representative(normal, 'yesno'), (index,)))
        for word in dict.fromkeys(word for _, word in leaf.terms if word in crosses):
            covered.add(word)
            target = crosses[word]
            answers.append(Answer(f'first-{index + 1}-link-{target + 1}', 'yesno', representative([word], 'yesno'),
                                  (index, len(first) + target)))
    if covered != crosses.keys() or len(answers) != 10:
        raise FormatError('native_structure', 'First-question answers no longer cover the linked groups')
    prior = set()
    for index, leaf in enumerate(second):
        terms = [word for var, word in leaf.terms if var == 'what']
        words = [word for word in terms if word not in prior]
        prior.update(terms)
        if words:
            answers.append(Answer(f'second-{index + 1}', 'what', representative(words, 'what'), (len(first) + index,)))
    if tuple(answer.key for answer in answers[10:]) != tuple(f'second-{i + 1}' for i in range(8)):
        raise FormatError('native_structure', 'Second-question branch reachability changed')
    return tuple(answers)


def membership(leaves, answers, aliases):
    allocated = {variable: {normalized(word) for leaf in leaves for name, word in leaf.terms if name == variable}
                 for variable in LIMIT}
    result = [[] for _ in leaves]
    for answer, alias in zip(answers, aliases, strict=True):
        if alias is None:
            continue
        check_word(alias, answer.variable)
        identifier = normalized(alias)
        if identifier in allocated[answer.variable]:
            raise FormatError('control', 'A proposed input alias collides with an existing answer')
        allocated[answer.variable].add(identifier)
        for leaf in answer.leaves:
            result[leaf].append((answer.variable, alias, len(answer.leaves) > 1))
    return tuple(map(tuple, result))


def replace_payload(frame, leaves, memberships):
    payload = frame.payload
    for leaf, terms in reversed(tuple(zip(leaves, memberships, strict=True))):
        if terms != leaf.additions:
            encoded = unicode_instruction(add(leaf.original, terms))
            payload = payload[:leaf.start] + encoded + payload[leaf.stop:]
    return payload


def pack_frame(frame, payload):
    active = zlib.compress(payload, 9)
    header = (b'RENPY RPC2' + struct.pack('<III', 1, 46, len(frame.inactive))
              + struct.pack('<III', 2, 46 + len(frame.inactive), len(active)) + bytes(12))
    return header + frame.inactive + active + frame.trailer


class MilkLinkedAnswers:
    api_version = 1
    format_id = 'vn_renpy_container:milk-inside-linked-answers'
    version = '1.0.0'
    can_write = True

    @staticmethod
    def validate_config(config):
        if freeze(config, limit=1) != CONFIG:
            raise FormatError('config', 'Select the exact Milk Inside linked-input recipe')

    def _scan(self, raw, config):
        self.validate_config(config)
        frame = _frame(raw, DIALECT)
        graph = parse_graph(frame.payload, Cancellation(), symbolic_items=True)
        if len(graph.nodes) <= SECOND[-1][0]:
            raise FormatError('native_structure', 'Linked input predicates are missing')
        first, second = read_leaves(frame, graph, 17219, FIRST), read_leaves(frame, graph, 18756, SECOND)
        leaves = first + second
        answers = answers_for(first, second)
        aliases = []
        for answer in answers:
            owner = answer.leaves[0]
            terms = [word for variable, word, linked in leaves[owner].additions
                     if variable == answer.variable and linked == (len(answer.leaves) > 1)]
            aliases.append(terms[0] if terms else None)
        observed = tuple(leaf.additions for leaf in leaves)
        if observed != membership(leaves, answers, aliases):
            raise FormatError('native_structure', 'An alias is missing its exact linked partner')
        stripped = replace_payload(frame, leaves, ((),) * len(leaves))
        native = pack_frame(frame, stripped) if stripped != frame.payload else raw
        body = MilkBodyAnswers().parse(native, BODY_CONFIG)
        return frame, leaves, answers, tuple(aliases), body

    def parse(self, raw, config):
        _, _, answers, aliases, body = self._scan(raw, config)
        rows = [Unit(answer.key, alias or answer.representative, order=i)
                for i, (answer, alias) in enumerate(zip(answers, aliases, strict=True))]
        rows.extend(replace(unit, order=len(answers) + i) for i, unit in enumerate(body.units))
        return Document(self.format_id, raw, tuple(rows), digest(raw))

    def render(self, document, translations, config):
        if type(document) is not Document or self.parse(document.raw, config) != document or document.state != digest(document.raw):
            raise FormatError('snapshot', 'Expected the original linked-input document')
        edits = freeze(translations, limit=len(document.units))
        if edits.keys() - {unit.key for unit in document.units}:
            raise FormatError('unknown_key', 'Unknown linked-input branch')
        _, leaves, answers, aliases, body = self._scan(document.raw, config)
        wanted = tuple((None if edits[ans.key] == ans.representative else edits[ans.key]) if ans.key in edits else alias
                       for ans, alias in zip(answers, aliases, strict=True))
        additions = membership(leaves, answers, wanted)
        body_edits = {unit.key: edits[unit.key] for unit in body.units if unit.key in edits}
        edited_body = MilkBodyAnswers().render(body, body_edits, BODY_CONFIG)
        if edited_body == body.raw and wanted == aliases:
            return document.raw
        frame, exact_leaves, _, _, _ = self._scan(edited_body, config)
        output = pack_frame(frame, replace_payload(frame, exact_leaves, additions))
        fresh = self.parse(output, config)
        if fresh.units != tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in document.units):
            raise FormatError('verification', 'Fresh native linked-input projection differs from requested edits')
        return output
