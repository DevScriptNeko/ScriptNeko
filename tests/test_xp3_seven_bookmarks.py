# SPDX-License-Identifier: GPL-3.0-only
from hashlib import sha256
import pytest
from tools import xp3_seven_bookmarks as book
from scriptneko.sdk import FormatError


@pytest.fixture
def template(monkeypatch):
    lines = ['; spacer\r\n'] * 409
    for row in range(257, 384, 2):
        origin = book.REPEATS.get(row, row)
        lines[row - 2] = f'  case "Key {origin}":\r\n'
        lines[row - 1] = '    return "\0";\r\n'
    prefix = b'\xff\xfe'
    monkeypatch.setattr(book, 'SHAPE', sha256(prefix + ''.join(lines).encode('utf-16-le')).hexdigest())
    for row in range(257, 384, 2):
        lines[row - 1] = lines[row - 1].replace('\0', f'Caption {book.REPEATS.get(row, row)}')
    return prefix + ''.join(lines).encode('utf-16-le')


def test_shared_title(template):
    assert len(book.parse(template)) == 61
    assert book.render(template, book.parse(template)) == template
    changes = {f'caption-{k}': f'Wybór {k}' for k in book.REPEATS.values()}
    changed = book.render(template, changes)
    assert book.render(changed, book.parse(template)) == template
    for text in changes.values():
        assert changed.decode('utf-16').count(text) == 2


def test_reject_split_duplicates(template):
    wrong = template.replace('Caption 301'.encode('utf-16-le'), 'Other'.encode('utf-16-le'), 1)
    with pytest.raises(FormatError):
        book.parse(wrong)
    with pytest.raises(FormatError):
        book.render(template, {'caption-369': 'Other'})
    with pytest.raises(FormatError):
        book.parse(template.replace('Key 301'.encode('utf-16-le'), 'Other'.encode('utf-16-le')))
    with pytest.raises(FormatError):
        book.unique([('a', 'test'), ('a', 'test')])


@pytest.mark.parametrize('bad', ('', '%s', 'X\\', 'x"', '&a', '[r]', 'x@', '$a', '{x}', 'a;\n'))
def test_reject_other_fields(template, bad):
    with pytest.raises(FormatError):
        book.render(template, {'caption-305': bad})
