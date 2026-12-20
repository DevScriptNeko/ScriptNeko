# SPDX-License-Identifier: GPL-3.0-only
"""Exact original CC and Geddit thread text, with each native author label."""
from collections.abc import Mapping

from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans
from .plugin import UntilThenSocial, join_key, object_rows


CONFIGS={'cc':{'variant':'until-then-pck-cc-threads-v1'},'geddit':{'variant':'until-then-pck-geddit-threads-v1'}}
TYPES={row['variant']:kind for kind,row in CONFIGS.items()}


class UntilThenThreads(UntilThenSocial):
    format_id='vn_until_then_social:short-threads'

    @staticmethod
    def validate_config(config):
        if not isinstance(config,Mapping) or set(config)!={'variant'} or type(config['variant']) is not str or config['variant'] not in TYPES:
            raise FormatError('config','Select an exact localized CC or Geddit thread database')

    def parse(self,raw,config):
        self.validate_config(config)
        if type(raw) is not bytes or not 0<len(raw)<=128*1024:
            raise FormatError('limit','Expected one native bounded thread database')
        dialect=TYPES[config['variant']]
        author_key,body_key=('name','text') if dialect=='cc' else ('username','message')
        try:
            root=parse_json_spans(raw.decode('utf-8-sig','strict'))
        except UnicodeError as error:
            raise FormatError('encoding','Expected valid UTF-8 native threads') from error
        if root.kind!='object' or set(root.value)!={'posts'}:
            raise FormatError('layout','Unexpected thread tables')
        units,spans=[],[]

        def walk(database, path, depth):
            if depth>8:
                raise FormatError('limit','Nested replies exceed the thread limit')
            for identity,row in object_rows(database):
                address=(*path,identity)
                author=json_literal(json_field(row,author_key))
                if author is None:
                    raise FormatError('layout','Unknown source author field')
                fields=(body_key,'title') if dialect=='geddit' and not depth else (body_key,'choice_preview')
                for field in fields:
                    node=json_field(row,field)
                    if node is None:
                        continue
                    text=json_literal(node)
                    if text is None or len(text.encode('utf-8'))>16384 or '\0' in text:
                        raise FormatError('layout','Unexpected thread display text')
                    if text.strip():
                        units.append(Unit(join_key((*address,field)),text,speaker=author or None,order=len(units)))
                        spans.append((node.start,node.end))
                for child in (('comments','replies') if dialect=='cc' else ('replies',)):
                    branch=json_field(row,child)
                    if branch is not None:
                        walk(branch,(*address,child),depth+1)

        walk(json_field(root,'posts'),('posts',),0)
        return Document(self.format_id,raw,tuple(units),tuple(spans))
