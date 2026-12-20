# SPDX-License-Identifier: GPL-3.0-only
"""Editable native feed text and display labels with stable author references."""

from collections.abc import Mapping
from dataclasses import replace
import json

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans


CONFIG = {'variant': 'until-then-stable-author-refs-and-fb-labels-v1'}
LABEL_FIELDS = {'profiles': ('first_name', 'last_name'), 'pages': ('name',), 'groups': ('name',)}
MAX_LABEL_BYTES = 256


class StableFeedLabels:
    api_version = 1
    version = '1.0.0'
    format_id = 'vn_until_then_social:stable-feed-authors-and-names'

    def __init__(self, feed, choices):
        self.feed = feed
        self.choices = choices

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or config != CONFIG:
            raise FormatError('config', 'Select the native feed author and display-name format.')

    def _layout(self, raw):
        text = raw.decode('utf-8-sig', 'strict')
        root = parse_json_spans(text)
        labels, authors = {}, {}
        for table, fields in LABEL_FIELDS.items():
            for identity, entry in self.feed.object_rows(json_field(root, table)):
                ref = f'fb://{table}/{identity}'
                if not self.feed.AUTHOR.fullmatch(ref):
                    raise FormatError('identity', 'Unknown native member identifier.')
                for field in fields:
                    node = json_field(entry, field)
                    if node is None:
                        continue
                    value = json_literal(node)
                    if not isinstance(value, str) or len(value.encode('utf-8')) > MAX_LABEL_BYTES:
                        raise FormatError('text', 'Invalid native member label.')
                    if value.strip():
                        labels[self.feed.join_key((table, identity, field))] = (value, node.start, node.end)

        def bind(route, row):
            ref = json_literal(json_field(row, 'author_ref'))
            match = self.feed.AUTHOR.fullmatch(ref) if isinstance(ref, str) else None
            if not match or json_field(json_field(root, match[1]), match[2]) is None:
                raise FormatError('identity', 'Native feed author reference is unresolved.')
            authors[self.feed.join_key(route)] = ref

        for post_id, post in self.feed.object_rows(json_field(root, 'posts')):
            path = ('posts', post_id)
            bind(path, post)
            for comment_id, comment in self.feed.object_rows(json_field(post, 'comments')):
                route = (*path, 'comments', comment_id)
                bind(route, comment)
                replies = json_field(comment, 'replies')
                if replies is not None:
                    for reply_id, reply in self.feed.object_rows(replies):
                        bind((*route, 'replies', reply_id), reply)
        return text, labels, authors

    def parse(self, raw, config):
        self.validate_config(config)
        captions = self.choices.UntilThenFeedChoices().parse(raw, self.choices.CHOICE_CONFIG)
        _, labels, authors = self._layout(raw)
        units = [replace(unit, speaker=authors[unit.key.rsplit('/', 1)[0]]) for unit in captions.units]
        for key, (source, _, _) in labels.items():
            units.append(Unit(key, source, order=len(units)))
        return Document(self.format_id, raw, tuple(units), tuple(authors.items()))

    def render(self, document, edits, config):
        if type(document) is not Document or not isinstance(edits, Mapping):
            raise FormatError('snapshot', 'An original feed snapshot and explicit edits are required.')
        original = self.parse(document.raw, config)
        if original != document or original.state != document.state:
            raise FormatError('snapshot', 'The source feed snapshot changed.')
        if edits.keys() - {unit.key for unit in original.units}:
            raise FormatError('key', 'Unknown feed or member label key.')
        caption_edits = {key: value for key, value in edits.items() if key.startswith('posts/')}
        adapter = self.choices.UntilThenFeedChoices()
        captions = adapter.parse(original.raw, self.choices.CHOICE_CONFIG)
        interim = adapter.render(captions, caption_edits, self.choices.CHOICE_CONFIG)
        text, labels, _ = self._layout(interim)
        pieces, offset = [], 0
        for key, (old, start, end) in sorted(labels.items(), key=lambda row: row[1][1]):
            value = edits.get(key, old)
            if value == old:
                continue
            if (not isinstance(value, str) or not value.strip() or not value.isprintable()
                    or len(value.encode('utf-8')) > MAX_LABEL_BYTES
                    or self.feed.CONTROL.findall(value) != self.feed.CONTROL.findall(old)):
                raise FormatError('text', 'Preserve the native member label controls.')
            pieces.extend((text[offset:start], json.dumps(value, ensure_ascii=False)))
            offset = end
        if pieces:
            bom = self.feed.BOM_UTF8 if interim.startswith(self.feed.BOM_UTF8) else b''
            interim = bom + (''.join(pieces) + text[offset:]).encode('utf-8')
        fresh = self.parse(interim, config)
        expected = tuple(replace(unit, source=edits.get(unit.key, unit.source)) for unit in original.units)
        if fresh.state != original.state or fresh.units != expected:
            raise FormatError('verify', 'The rebuilt feed changed an author reference or a text field.')
        return interim

    def verify_replacement(self, source, replacement):
        before, after = (self.parse(raw, CONFIG) for raw in (source, replacement))
        if before.state != after.state or len(before.units) != len(after.units):
            raise FormatError('identity', 'The replacement changed a native feed author or text unit.')
        pairs = tuple(zip(before.units, after.units, strict=True))
        if any(replace(old, source=new.source) != new for old, new in pairs):
            raise FormatError('identity', 'The replacement changed the native feed unit identities.')
        edits = {old.key: new.source for old, new in pairs if old.source != new.source}
        if self.render(before, edits, CONFIG) != replacement:
            raise FormatError('integrity', 'The replacement changed bytes outside the selected feed fields.')
