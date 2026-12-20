# SPDX-License-Identifier: GPL-3.0-only
"""Until Then feed captions and conversations, joined to native authors."""
from collections.abc import Mapping
from codecs import BOM_UTF8
import json
import re

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans


FORMAT='vn_until_then_social:feed'
CONFIG={'variant':'until-then-pck-fb-messages-v1'}
MAX_BYTES=2*1024**2
MAX_LITERAL=64*1024
AUTHOR=re.compile(r'fb://(profiles|pages|groups)/([^/]{1,128})\Z')
CONTROL=re.compile(r'\[[^\[\]\n]{1,384}\]|<[^<>\n]{1,192}>|\{[^{}\n]{1,192}\}')


def object_rows(node):
    if node is None or node.kind!='object':
        raise FormatError('layout','Expected the original feed table object')
    return node.value.items()


def name_for(root,record):
    reference=json_literal(json_field(record,'author_ref'))
    match=AUTHOR.fullmatch(reference or '')
    if match is None:
        raise FormatError('layout','Unknown native feed author reference')
    table,identity=match.groups()
    author=json_field(json_field(root,table),identity)
    if author is None:
        return None
    if table=='profiles':
        first=json_literal(json_field(author,'first_name'))
        later=json_literal(json_field(author,'last_name')) or ''
        return f'{first} {later}'.strip() if first is not None else None
    return json_literal(json_field(author,'name'))


def join_key(path):
    return '/'.join(part.replace('~','~0').replace('/','~1') for part in path)


class UntilThenSocial:
    api_version=1
    format_id=FORMAT
    version='1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or dict(config)!=CONFIG:
            raise FormatError('config','Select native Until Then feed captions and messages')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 1<=len(raw)<=MAX_BYTES:
            raise FormatError('limit','Expected a bounded native Until Then feed database')
        try:
            text=raw.decode('utf-8-sig','strict')
        except UnicodeError as error:
            raise FormatError('encoding','Native Until Then feed requires strict UTF-8') from error
        root=parse_json_spans(text)
        units,spans=[],[]
        if root.kind!='object' or set(root.value)!={'groups','pages','posts','profiles'}:
            raise FormatError('layout','Unexpected feed database tables')

        def admit(path,record,field):
            node=json_field(record,field)
            if node is None:
                return
            value=json_literal(node)
            if value is None or len(value.encode('utf8'))>MAX_LITERAL or '\0' in value:
                raise FormatError('layout','Unexpected native feed literal')
            if value.strip():
                units.append(Unit(join_key((*path,field)),value,speaker=name_for(root,record),order=len(units)))
                spans.append((node.start,node.end))

        for post_id,post in object_rows(json_field(root,'posts')):
            route=('posts',post_id)
            admit(route,post,'caption')
            for comment_id,comment in object_rows(json_field(post,'comments')):
                thread=(*route,'comments',comment_id)
                admit(thread,comment,'content')
                replies=json_field(comment,'replies')
                if replies is not None:
                    for reply_id,reply in object_rows(replies):
                        admit((*thread,'replies',reply_id),reply,'content')
        return Document(FORMAT,raw,tuple(units),tuple(spans))

    def render(self,doc,replacements,config):
        if type(doc) is not Document or not isinstance(replacements,Mapping):
            raise FormatError('contract','Feed edit requires an original document and field replacements')
        before=self.parse(doc.raw,config)
        if before!=doc or before.state!=doc.state:
            raise FormatError('snapshot','Native feed document differs from its original')
        changes=dict(replacements)
        if changes.keys()-{unit.key for unit in before.units}:
            raise FormatError('key','Unknown feed field')
        source=doc.raw.decode('utf-8-sig')
        chunks=[]
        previous=0
        for (start,end),unit in sorted(zip(before.state,before.units,strict=True),key=lambda item:item[0]):
            target=changes.get(unit.key,unit.source)
            if target==unit.source:
                continue
            if type(target) is not str or not target.strip() or '\0' in target or CONTROL.findall(target)!=CONTROL.findall(unit.source):
                raise FormatError('text','Preserve the native feed markup')
            try:
                encoded=target.encode('utf8','strict')
            except UnicodeError as error:
                raise FormatError('encoding','Feed translation requires valid Unicode') from error
            if len(encoded)>MAX_LITERAL:
                raise FormatError('limit','Feed literal exceeds its native limit')
            chunks.extend((source[previous:start],json.dumps(target,ensure_ascii=False)))
            previous=end
        if not chunks:
            return doc.raw
        prefix=BOM_UTF8 if doc.raw.startswith(BOM_UTF8) else b''
        result=prefix+(''.join(chunks)+source[previous:]).encode('utf8')
        fresh=self.parse(result,config)
        if [(u.key,u.source,u.speaker) for u in fresh.units]!=[(u.key,changes.get(u.key,u.source),u.speaker) for u in before.units]:
            raise FormatError('verify','Feed translation changed identity, author or readback text')
        return result


def setup(context):
    context.register_format(UntilThenSocial())
    from .feed_choices import UntilThenFeedChoices
    from .threads import UntilThenThreads
    context.register_format(UntilThenFeedChoices())
    context.register_format(UntilThenThreads())
    from . import plugin as feed, feed_choices
    from .stable_labels_source import StableFeedLabels
    context.register_format(StableFeedLabels(feed, feed_choices))
