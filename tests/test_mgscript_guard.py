import unittest
from dataclasses import replace
from scriptneko.sdk import FormatError
from plugins.vn_mgscript_guard.guard import GuardedMGScript, VARIANT

EN={'variant':VARIANT,'language':'en'}
JA={'variant':VARIANT,'language':'ja'}


class GuardTests(unittest.TestCase):
    def setUp(self): self.codec=GuardedMGScript()

    def test_projection_noop_edit_and_other_language_exact(self):
        raw=(b'// kept\r\nOutputLine(NULL, "jp one", NULL, "plain one", Line_Normal);\r\n'
             b'OutputLine(NULL, "jp two", NULL, "bad [control]", Line_Normal);\r\n'
             b'OutputLine(NULL, "jp three", NULL, "plain two", Line_Normal);\r\n')
        d=self.codec.parse(raw,EN)
        self.assertEqual([u.source for u in d.units],['plain one','plain two'])
        self.assertEqual(self.codec.render(d,{},EN),raw)
        self.assertEqual(self.codec.render(d,{d.units[0].key:'plain one'},EN),raw)
        edited=self.codec.render(d,{d.units[0].key:'Owned replacement'},EN)
        self.assertEqual(edited,raw.replace(b'"plain one"',b'"Owned replacement"'))
        self.assertEqual([u.source for u in self.codec.parse(edited,JA).units],['jp one','jp two','jp three'])

    def test_controls_and_injection_denied(self):
        raw=b'OutputLine(NULL, "ja", NULL, "safe", Line_Normal);\n'
        d=self.codec.parse(raw,EN);key=d.units[0].key
        for v in ('', '[x]', '<x>', '{x}', '%s', 'a\\n', '$x', '@x', '#x', 'a|b', '^x', '~', 'x\u200dy', 'x\u2028y', 'a\nb', 'https://example.org', '\ud800'):
            with self.assertRaises(FormatError):self.codec.render(d,{key:v},EN)
        with self.assertRaises(FormatError):self.codec.render(d,{'unknown':'text'},EN)
        with self.assertRaises(FormatError):self.codec.render(replace(d,units=()),{},EN)
        with self.assertRaises(FormatError):self.codec.render(d,{},JA)

    def test_method_or_definition_does_not_masquerade_as_standalone_call(self):
        for raw in (b'other.OutputLine(NULL, "ja", NULL, "safe", Line_Normal);',
                    b'void OutputLine(NULL, "ja", NULL, "safe", Line_Normal);'):
            with self.assertRaises(FormatError):self.codec.parse(raw,EN)
        with self.assertRaises(FormatError):self.codec.parse(b' '* (512*1024+1),EN)

    def test_cancellation_after_bounded_lex_on_largest_permitted_input(self):
        class Stopped(Exception):pass
        class StopAtSecondCheck:
            calls=0
            def check(self):
                self.calls+=1
                if self.calls==2:raise Stopped()
        start=b'OutputLine(NULL, "ja", NULL, "';end=b'", Line_Normal);'
        raw=start+b'a'*(512*1024-len(start)-len(end))+end
        stop=StopAtSecondCheck()
        with self.assertRaises(Stopped):GuardedMGScript(stop).parse(raw,EN)
        self.assertEqual(stop.calls,2)
        self.assertEqual(len(raw),512*1024)


if __name__=='__main__':unittest.main()
