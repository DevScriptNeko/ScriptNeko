# SPDX-License-Identifier: GPL-3.0-only
"""Explicit display-label editing for multilingual, resource-free Nora scenes.

The identity of a speaker is never editable. Each displayed alias is a separate
decision for its exact scene, line and locale. A primary Japanese alias also
has a second, matching field. Missing or ambiguous names remain read-only.
"""
import unicodedata
from dataclasses import dataclass
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, Unit

from . import nora, psb_plain


@dataclass(frozen=True)
class _State:
    digest: str
    locale: str
    # (display path, Japanese mirror path or None, original actor ID)
    labels: tuple


def _check(ok):
    if not ok:
        raise FormatError('structure', 'Expected a confirmed Nora display name and its original actor')


def _valid(text):
    return (type(text) is str and 0 < len(text) <= 160 and text == text.strip()
            and text.strip(' \u3000-?？') and nora._safe(text)
            and not any(unicodedata.category(c) in ('Cf', 'Cs') for c in text))


def _labels(root):
    # _cells validates every row, language, voice and text shape. Only inspect
    # the explicit name field. Implicit JA names may be internal identifiers.
    for index, path, _, speaker, _aux in nora._cells(root):
        if path[2] != 'texts' or not speaker:
            continue
        row = root['scenes'][path[1]]['texts'][path[3]]
        cell = row[2][index]
        if cell[0] is None or speaker != cell[0] or not _valid(speaker):
            continue
        mirror = None
        if not index:
            if row[1] is None or row[1].index != cell[0].index or row[0] == cell[0]:
                continue
            mirror = (*path[:4], 1)
        yield index, (*path[:-1], 0), mirror, str(row[0]), speaker


def _project(raw, root, locale):
    lang = nora._LOCALES.index(locale)
    units, labels = [], []
    for index, path, mirror, actor, text in _labels(root):
        if index != lang:
            continue
        _check(len(units) < 32768)
        key = f'{locale}-speaker-s{path[1]}-r{path[3]}'
        units.append(Unit(key=key, source=text, order=len(units)))
        labels.append((path, mirror, actor))
    if not units:
        raise FormatError('empty', 'No explicit display names for this language')
    return Document('vn_kirikiri:nora-speaker-review', raw, tuple(units),
                    _State(sha256(raw).hexdigest(), locale, tuple(labels)))


def review(raw, locale):
    """Build an isolated review, outside ordinary text/project imports."""
    nora.config(locale)
    return _project(raw, psb_plain.parse(raw).root, locale)


def rewrite(doc, approvals):
    """Replace only explicitly chosen display names from one locale."""
    _check(type(doc) is Document and type(doc.state) is _State and type(approvals) is dict)
    checked = review(doc.raw, doc.state.locale)
    _check(doc.format_id == checked.format_id and doc.units == checked.units and doc.state == checked.state
           and type(doc.api_version) is int and doc.api_version == 1 and not doc.diagnostics)
    keys = {u.key: u for u in checked.units}
    _check(len(approvals) <= len(keys))
    updates, total = {}, 0
    for key, value in approvals.items():
        if type(key) is not str or len(key) > 96 or key not in keys or not _valid(value):
            raise FormatError('text', 'Expected an explicit name for a known display field')
        unit = keys[key]
        if unit.source == value:
            continue
        path, mirror, actor = checked.state.labels[unit.order]
        # Never turn an explicit alias into a JA internal identifier.
        if mirror:
            _check(actor != value)
            updates[mirror] = value
        updates[path] = value
        total += len(value)
        _check(total <= 2 * 1024**2)
    if not updates:
        return checked.raw
    result = psb_plain.rewrite_paths(checked.raw, updates)
    fresh = review(result, checked.state.locale)
    _check(fresh.state.labels == checked.state.labels and len(fresh.units) == len(checked.units))
    for before, after in zip(checked.units, fresh.units, strict=True):
        _check(before.key == after.key and after.source == approvals.get(before.key, before.source))
    return result


def verify_edit(old, raw):
    """Verify a pinned archive edit by deterministic replay from the original."""
    original, candidate = psb_plain.parse(old), psb_plain.parse(raw)
    author = None
    changed = {}
    for lang, path, mirror, actor, text in _labels(original.root):
        try:
            row = candidate.root['scenes'][path[1]]['texts'][path[3]]
            value = row[2][lang][0]
        except (IndexError, KeyError, TypeError):
            raise FormatError('structure', 'Missing target display field') from None
        _check(type(value) is psb_plain.String)
        if value == text:
            continue
        _check(author in (None, lang) and row[0] == actor)
        author = lang
        locale = nora._LOCALES[lang]
        if mirror:
            _check(type(row[1]) is psb_plain.String and row[1].index == value.index)
        changed[f'{locale}-speaker-s{path[1]}-r{path[3]}'] = str(value)
    _check(author is not None)
    doc = _project(old, original.root, nora._LOCALES[author])
    _check(rewrite(doc, changed) == raw)
