# SPDX-License-Identifier: GPL-3.0-only
"""Notebook labels remain a separate opt-in data helper."""
from hashlib import sha256

import pytest

from scriptneko.sdk import FormatError
from tools import chrono_notebook_titles as titles


def _bytes(text):
    return b'\xff\xfe' + text.encode('utf-16-le')


@pytest.fixture
def book(monkeypatch):
    labels = ('Apple', 'Pear', 'Berry')
    text = '[\r\n' + ''.join('%%[ title : "%s", intro : "Keep"],\r\n' % s for s in labels) + ']\r\n'
    mask = text
    for s in labels:
        mask = mask.replace(s, '\0')
    monkeypatch.setattr(titles, '_MASK', sha256(mask.encode()).hexdigest())
    monkeypatch.setattr(titles, '_ORIGINAL', sha256(_bytes(text)).hexdigest())
    return _bytes(text)


def test_notebook_only_titles(book):
    before = titles.read_titles(book, original=True)
    assert titles.render_titles(book, {}) == titles.render_titles(book, dict(enumerate(before))) == book
    edited = titles.render_titles(book, {0: 'Łódź', 2: 'Łódź'})
    assert titles.read_titles(edited) == ('Łódź', 'Pear', 'Łódź')
    assert titles.render_titles(edited, dict(enumerate(before))) == book
    for corrupt in (edited, book[2:], book + b'!', book.replace(_bytes('Keep')[2:], _bytes('Other')[2:])):
        with pytest.raises(FormatError):
            titles.read_titles(corrupt, original=True)
    with pytest.raises(FormatError):
        titles.read_titles(book.replace(_bytes('Keep')[2:], _bytes('Other')[2:]))


@pytest.mark.parametrize('bad', [
    {3: 'Other'}, {-1: 'Other'}, {False: 'Other'}, {0: 'a"b'}, {2: 'a\\b'}, {0: '&a'}, {1: '%entry'},
    {0: 'x\nz'}, {1: 'x\u202e'}, {0: 'a' * 81}, {0: ''}, {0: ' x'}, {0: '[x]'}, {0: 'a$' + '{expr}'}, {1: '@name'},
])
def test_notebook_no_code_or_controls(book, bad):
    with pytest.raises(FormatError):
        titles.render_titles(book, bad)
