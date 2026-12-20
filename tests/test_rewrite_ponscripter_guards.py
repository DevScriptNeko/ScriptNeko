# SPDX-License-Identifier: GPL-3.0-only
"""Owned guard regressions only; no native game source access."""
from collections.abc import Mapping
from dataclasses import replace
import unittest
from unittest.mock import patch

import plugins.vn_ponscripter.scenario as module
from scriptneko.sdk import FormatError

PREFIX=b'*define\ntextgosub *owned_handler\n'
RAW=PREFIX+b'langen^Owned first^@^Owned second^\\\n'


class OnceMap(Mapping):
    def __init__(self,values,callback=lambda:None):
        self.values=dict(values)
        self.callback=callback
        self.iterations=0
        self.reads={}
    def __iter__(self):
        self.iterations+=1
        if self.iterations>1:
            raise AssertionError('Mapping iterated twice')
        self.callback()
        return iter(self.values)
    def __len__(self):
        raise AssertionError('Caller length must not drive materialization')
    def __getitem__(self,key):
        self.reads[key]=self.reads.get(key,0)+1
        if self.reads[key]>1:
            raise AssertionError('Mapping value read twice')
        return self.values[key]
    def get(self,*args):
        raise AssertionError('Caller get must not be revisited')


class WHGuardTests(unittest.TestCase):
    def setUp(self):
        self.codec=module.UminekoWHScenario()

    def failure(self,code,action):
        with self.assertRaises(FormatError)as caught:
            action()
        self.assertEqual(caught.exception.diagnostic.code,code)

    def test_config_and_targets_materialize_once_and_never_revisit_callbacks(self):
        config=OnceMap(module.LITERAL_HASH_CONFIG)
        document=self.codec.parse(RAW,config)
        self.assertEqual((config.iterations,set(config.reads.values())),(1,{1}))
        config=OnceMap(module.LITERAL_HASH_CONFIG)
        targets=OnceMap({document.units[0].key:'Owned #9 changed'})
        output=self.codec.render(document,targets,config)
        self.assertEqual((config.iterations,set(config.reads.values())),(1,{1}))
        self.assertEqual((targets.iterations,set(targets.reads.values())),(1,{1}))
        self.assertEqual(output,RAW.replace(b'Owned first',b'Owned #9 changed'))

    def test_document_captured_before_config_iteration_or_value_callbacks(self):
        for location in ('iteration','value'):
            document=self.codec.parse(RAW,module.CONFIG)
            def mutate():
                object.__setattr__(document,'raw',b'Owned unvalidated foreign bytes')
            class MutatingConfig(OnceMap):
                def __getitem__(self,key):
                    if location=='value':
                        mutate()
                    return super().__getitem__(key)
            config=MutatingConfig(module.CONFIG,mutate if location=='iteration'else lambda:None)
            self.failure('snapshot',lambda:self.codec.render(document,{},config))

    def test_noop_equal_and_changed_target_callbacks_cannot_change_document(self):
        for field in ('raw','units','state'):
            for changed in (False,True):
                document=self.codec.parse(RAW,module.CONFIG)
                def mutate():
                    if field=='raw':
                        object.__setattr__(document,'raw',b'Owned arbitrary returned bytes')
                    elif field=='units':
                        object.__setattr__(document,'units',())
                    else:
                        object.__setattr__(document.state,'variant',module.LITERAL_HASH_VARIANT)
                values={document.units[0].key:'Changed'if changed else document.units[0].source}
                targets=OnceMap(values,mutate)
                self.failure('snapshot',lambda:self.codec.render(document,targets,module.CONFIG))

    def test_materialized_config_cannot_switch_variant_during_target_callbacks(self):
        config=dict(module.CONFIG)
        document=self.codec.parse(RAW,config)
        targets=OnceMap({document.units[0].key:'Owned #9 text'},lambda:config.update(module.LITERAL_HASH_CONFIG))
        self.failure('text',lambda:self.codec.render(document,targets,config))
        config=dict(module.CONFIG)
        document=self.codec.parse(RAW,config)
        targets=OnceMap({document.units[0].key:'Owned changed'},lambda:config.update(module.LITERAL_HASH_CONFIG))
        self.assertEqual(self.codec.render(document,targets,config),RAW.replace(b'Owned first',b'Owned changed'))

    def test_target_value_callback_cannot_mutate_a_shared_unit(self):
        document=self.codec.parse(RAW,module.CONFIG)
        key=document.units[0].key
        class MutatingValue(OnceMap):
            def __getitem__(self,name):
                object.__setattr__(document.units[0],'source','Owned forged unit')
                return super().__getitem__(name)
        self.failure('snapshot',lambda:self.codec.render(document,MutatingValue({key:'Changed'}),module.CONFIG))

    def test_aggregate_target_budget_is_enforced_before_any_content_scan(self):
        raw=PREFIX+b'langen^'+b'X^'*64+b'\n'
        document=self.codec.parse(raw,module.LITERAL_HASH_CONFIG)
        class NoScan:
            def search(self,value):
                raise AssertionError('Over-budget targets were scanned')
        with patch.object(module,'MAX_BYTES',4096),patch.object(module,'_SPEED',NoScan()):
            self.failure('limit',lambda:self.codec.render(document,
                dict.fromkeys((u.key for u in document.units),'A'*1000),module.LITERAL_HASH_CONFIG))

    def test_projected_and_encoded_utf8_budgets_are_still_enforced(self):
        raw=PREFIX+b';'+b'c'*1500+b'\nlangen^A^@^B^\\\n'
        document=self.codec.parse(raw,module.CONFIG)
        class NoScan:
            def search(self,value):
                raise AssertionError('Projected over-budget targets were scanned')
        with patch.object(module,'MAX_BYTES',2048),patch.object(module,'_SPEED',NoScan()):
            self.failure('limit',lambda:self.codec.render(document,
                {u.key:'A'*1000 for u in document.units},module.CONFIG))
        document=self.codec.parse(RAW,module.CONFIG)
        with patch.object(module,'MAX_BYTES',256):
            self.failure('limit',lambda:self.codec.render(document,
                {document.units[0].key:'😀'*64},module.CONFIG))

    def test_exact_config_and_bounded_known_target_types(self):
        class Text(str):
            pass
        document=self.codec.parse(RAW,module.CONFIG)
        key=document.units[0].key
        for config in (dict(module.CONFIG,encoding=Text('utf-8')),dict(module.CONFIG,variant=Text(module.VARIANT)),
                       dict(module.CONFIG,extra='value')):
            self.failure('config',lambda:self.codec.parse(RAW,config))
        for targets,code in (({key:Text('Text')},'text'),({key:True},'text'),({key:'A'*1000001},'text'),
                             ({True:'Text'},'unknown_key'),({'foreign':'Text'},'unknown_key')):
            self.failure(code,lambda:self.codec.render(document,targets,module.CONFIG))
        class Repeated(OnceMap):
            def __iter__(self):
                return iter((key,key))
        self.failure('unknown_key',lambda:self.codec.render(document,Repeated({key:'Owned'}),module.CONFIG))
        with patch.object(module,'MAX_UNITS',2):
            self.failure('limit',lambda:self.codec.render(document,
                OnceMap({document.units[0].key:'Owned',document.units[1].key:'Owned','foreign':'Text'}),module.CONFIG))

    def test_extra_casefold_dynamic_comment_colon_and_conditional_bindings_refuse(self):
        for extra in ('TEXTGOSUB *other','TextGoSub *other','textgosub *other ; comment',
                      'textgosub $dynamic','mov %0,0:textgosub *other','if %0=0 textgosub *other',
                      'mov $0,^not a command^:TEXTGOSUB *other','lsp 0,"owned\\":TEXTGOSUB *other',
                      'mov $0,^~unclosed^:textgosub *other'):
            for config in (module.CONFIG,module.LITERAL_HASH_CONFIG):
                sample=PREFIX+extra.encode()+b'\r\nlangen^Owned text^\\\r\n'
                self.failure('variant',lambda:self.codec.parse(sample,config))

    def test_keywords_in_quotes_comments_marked_text_and_formatting_are_not_commands(self):
        opaque=(b'lsp 1,"TEXTGOSUB *fake : defsub langen ; ^text^",0,0\r\n'
                b'nop ; textgosub *fake\r\n;TEXTGOSUB *fake\r\n'
                b'^textgosub *fake: more^still text^\r\n'
                b'langjp^TEXTGOSUB *fake: ~textgosub~^\\\r\n'
                b'mov $0,^~tag^textgosub~marked^:lsp 0,"textgosub",0,0\r\n'
                b'gosub *textgosub\r\n*textgosub\r\nmov %textgosub,0\r\n')
        raw=PREFIX+opaque+b'langen^Owned text~textgosub~Again^\\\r\n'
        document=self.codec.parse(raw,module.CONFIG)
        self.assertEqual([u.source for u in document.units],['Owned text','Again'])
        self.assertEqual(self.codec.render(document,{},module.CONFIG),raw)
        output=self.codec.render(document,{document.units[0].key:'Changed'},module.CONFIG)
        self.assertEqual(output,raw.replace(b'Owned text',b'Changed'))

    def test_single_noncanonical_binding_never_becomes_a_fallback(self):
        for binding in (b'TEXTGOSUB *owned_handler\n',b'textgosub *owned_handler ;comment\n',
                        b'textgosub $dynamic\n',b'mov %0,0:textgosub *owned_handler\n'):
            self.failure('variant',lambda:self.codec.parse(binding+b'langen^Text^\n',module.CONFIG))

    def test_click_control_prefixes_cannot_hide_extra_bindings(self):
        for extra in ('@:TeXtGoSuB *other','\\:textgosub *other','!w1:textgosub *other',
                      'langen^Owned@:TeXtGoSuB *other','^Owned\\:textgosub *other',
                      '"Owned@:textgosub *other"','!w1_@;literal@:textgosub *other',
                      '!w1_ \t日本語@;literal@:textgosub *other',
                      '!w1_%owned_var@;literal@:textgosub *other',
                      'if %0=0 ^Owned@:textgosub *other',
                      'if $0=^Owned^ textgosub *other'):
            for ending in ('\n','\r\n','\r',''):
                for config in (module.CONFIG,module.LITERAL_HASH_CONFIG):
                    sample=PREFIX+extra.encode()+ending.encode()
                    self.failure('variant',lambda:self.codec.parse(sample,config))

    def test_click_continuations_preserve_actual_quoted_and_marked_literals(self):
        opaque=(b'lsp 1,"Owned @:TeXtGoSuB *literal ; \\ literal",0,0\r\n'
                b'@^textgosub *literal^\r\n'
                b'\\^TeXtGoSuB *literal^\r\n'
                b'!w1^TEXTGOSUB *literal^\r\n'
                b'!w1_@^TEXTGOSUB *literal^\r\n'
                b'if %0=0 langen^TEXTGOSUB *literal^\r\n'
                b'^~textgosub~literal@^textgosub *still_literal^\r\n')
        raw=PREFIX+opaque+b'langen^Owned@^textgosub prose^\\\r\n'
        document=self.codec.parse(raw,module.CONFIG)
        self.assertEqual([u.source for u in document.units],['Owned','textgosub prose'])
        self.assertEqual(self.codec.render(document,{},module.CONFIG),raw)
        self.assertEqual(self.codec.render(document,{document.units[0].key:'Changed'},module.CONFIG),
                         raw.replace(b'langen^Owned',b'langen^Changed'))

    def test_config_snapshot_and_line_control_keys_stay_exact(self):
        raw=b'\xef\xbb\xbf*define\r\ntextgosub *owned_handler\r\nlangen^One#9 room#ff00aaTwo^@^Three^\\\r\n'
        document=self.codec.parse(raw,module.LITERAL_HASH_CONFIG)
        self.assertEqual([u.source for u in document.units],['One#9 room','Two','Three'])
        for replacement in ('Longer Unicode Żółć 日本語','X',''):
            output=self.codec.render(document,{document.units[0].key:replacement},module.LITERAL_HASH_CONFIG)
            self.assertEqual(output,raw.replace(b'One#9 room',replacement.encode()))
            again=self.codec.parse(output,module.LITERAL_HASH_CONFIG)
            self.assertEqual([u.key for u in again.units][-2:],[u.key for u in document.units][-2:])
        self.failure('snapshot',lambda:self.codec.render(document,{},module.CONFIG))
        self.failure('snapshot',lambda:self.codec.render(replace(document,api_version=True),{},module.LITERAL_HASH_CONFIG))


if __name__=='__main__':
    unittest.main()
