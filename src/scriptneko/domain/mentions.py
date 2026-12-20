"""Plain-text account mentions, independent of storage or project authority.

Bare Unicode word names use @name; other names use a JSON string after @.
Only bare @all broadcasts. The caller supplies currently authorized accounts.
"""

import json
import re


_TOKEN = re.compile(
    r'(?<![\w@\\])@(?:"(?P<quoted>(?:[^"\\\r\n]|\\.)*)"|'
    r'(?P<bare>\w+)(?![\w-]|\.\w))'
)


def mention_names(text):
    """Return broadcast intent and unique case-folded names from validated text."""
    everyone, names = False, set()
    for match in _TOKEN.finditer(text):
        bare = match.group('bare')
        if bare is not None:
            if bare.casefold() == 'all':
                everyone = True
            else:
                names.add(bare.casefold())
            continue
        try:
            name = json.loads('"' + match.group('quoted') + '"')
            name.encode('utf-8')
        except (ValueError, UnicodeError):
            continue
        if 3 <= len(name) <= 100:
            names.add(name.casefold())
    return everyone, frozenset(names)


def mentioned_account_ids(text, accounts):
    """Resolve only names present in the caller's current authorized projection."""
    everyone, names = mention_names(text)
    return {account['id'] for account in accounts
            if everyone or account['username'].casefold() in names}
