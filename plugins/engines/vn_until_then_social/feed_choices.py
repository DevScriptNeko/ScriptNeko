# SPDX-License-Identifier: GPL-3.0-only
"""Extra reply fields and short in-game threads of Until Then."""
from scriptneko.sdk import Document, FormatError, Unit, json_field, json_literal, parse_json_spans
from . import plugin as feed


CHOICE_CONFIG={'variant':'until-then-pck-fb-messages-and-choices-v2'}


class UntilThenFeedChoices(feed.UntilThenSocial):
    format_id='vn_until_then_social:feed-with-choices'

    @staticmethod
    def validate_config(config):
        if config!=CHOICE_CONFIG:
            raise FormatError('config','Select the reviewed feed reply choices')

    def parse(self,raw,config):
        self.validate_config(config)
        old=feed.UntilThenSocial().parse(raw,feed.CONFIG)
        root=parse_json_spans(raw.decode('utf-8-sig'))
        spans=list(old.state)
        units=list(old.units)

        def add(path,row):
            node=json_field(row,'choice_preview')
            if node is None:
                return
            value=json_literal(node)
            speaker=feed.name_for(root,row)
            if value is None or len(value.encode('utf8'))>feed.MAX_LITERAL or '\0' in value or not speaker:
                raise FormatError('layout','Unexpected native choice preview or author reference')
            if value.strip():
                units.append(Unit(feed.join_key((*path,'choice_preview')),value,speaker=speaker,order=len(units)))
                spans.append((node.start,node.end))

        for post,entry in feed.object_rows(json_field(root,'posts')):
            for comment,comment_row in feed.object_rows(json_field(entry,'comments')):
                path=('posts',post,'comments',comment)
                add(path,comment_row)
                replies=json_field(comment_row,'replies')
                if replies is not None:
                    for reply,row in feed.object_rows(replies):
                        add((*path,'replies',reply),row)
        return Document(self.format_id,raw,tuple(units),tuple(spans))
