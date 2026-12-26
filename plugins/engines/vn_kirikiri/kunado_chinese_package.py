# SPDX-License-Identifier: GPL-3.0-only
"""Use stock Chinese name tables for local Kunado speaker projections."""

from contextlib import contextmanager
from dataclasses import replace
from io import BytesIO

from scriptneko.sdk import ArchiveIndex, FormatError, GameAssetError
from .kunado_dictionary import MAX_BYTES
from .kunado_display_markers import native_display_assignments
from .kunado_linked_dictionary import META_MAX, envelope, identities
from .kunado_linked_package import MAX_LINKS, MAX_SCENARIOS, LinkedKunadoPackage, Snapshot
from .kunado_named_display import canonical

from .kunado_chinese_text import LOCALES, SimplifiedChineseNativePackage, TraditionalChineseNativePackage, chinese_names


class LinkedStockChinesePackage(LinkedKunadoPackage):
    @classmethod
    def validate_config(cls, config):
        cls.native_class.validate_config(config)

    def validate_context(self,config,*,context):
        self.base.validate_context(config,context=context)

    def inspect(self,sources,config,*,context):
        original = self.base.inspect(sources,config,context=context)
        prefix = f'lang/lang_{LOCALES[self.base.language]}/'
        stories = tuple(member.key for member in original.members if member.name.startswith(prefix)
                        and member.name.endswith('_lang.tjs'))
        scenarios = tuple(member.key for member in original.members if member.name.startswith('scenario/main/')
                          and member.name.endswith('.ks'))
        names = tuple(member.key for member in original.members if member.name==prefix+'_nameLang.ks')
        selected = (*names,*scenarios,*stories)
        if not (len(names)==1 and len(stories)==38 and 0<len(scenarios)<=MAX_SCENARIOS):
            raise GameAssetError('variant','Expected one Chinese cast table and its stock scenario dictionaries')
        if any(original.member(key).size>MAX_BYTES for key in selected):
            raise GameAssetError('limit','A Kunado scenario or dictionary exceeds the safe read bound')
        labels,links,metadata = {},{},{}
        conflicts = set()

        @contextmanager
        def capture(key):
            target = BytesIO()
            yield target
            data = target.getvalue()
            try:
                if key in names:
                    labels.update(chinese_names(data))
                elif key in stories:
                    scenario,identifiers = identities(data)
                    mapping = {value:links[scenario,value] for value in identifiers if (scenario,value) in links}
                    labels_used = set(mapping.values())
                    if not labels_used<=labels.keys():
                        raise GameAssetError('names','A native speaker alias is missing in this locale')
                    block = canonical([mapping,{alias:labels[alias] for alias in sorted(labels_used)}])
                    if len(block)>META_MAX:
                        raise GameAssetError('limit','Chinese speaker metadata exceeds its safe size')
                    metadata[key] = block
                else:
                    for scenario,number,speaker in native_display_assignments(data):
                        identifier = scenario,number
                        if len(links)+len(conflicts)>=MAX_LINKS:
                            raise GameAssetError('limit','Kunado speaker links exceed the safe count')
                        if identifier in conflicts:
                            continue
                        if identifier in links and links[identifier]!=speaker:
                            conflicts.add(identifier)
                            del links[identifier]
                        else:
                            links[identifier] = speaker
            except (FormatError,UnicodeError) as error:
                raise GameAssetError('variant','The Chinese source speaker projection could not be verified') from error

        self.base.read_members(sources,original,selected,capture,config,context=context)
        if not (len(metadata)==38 and len(labels)==35 and len(links)>30000 and not conflicts):
            raise GameAssetError('variant','Chinese speaker coverage differs from the selected edition')
        members = tuple(replace(member,size=member.size+len(envelope(b'',metadata[member.key])))
                        if member.key in metadata else member for member in original.members)
        return ArchiveIndex(self.codec_id,members,Snapshot(original,tuple(metadata.items())))


class LinkedStockSimplifiedChinesePackage(LinkedStockChinesePackage):
    codec_id = 'vn_kirikiri:kunado-zh-cn-stock-package'
    native_class = SimplifiedChineseNativePackage


class LinkedStockTraditionalChinesePackage(LinkedStockChinesePackage):
    codec_id = 'vn_kirikiri:kunado-zh-tw-stock-package'
    native_class = TraditionalChineseNativePackage
