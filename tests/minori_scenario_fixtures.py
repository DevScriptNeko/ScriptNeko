"""Generated inert SC lines; no game dialogue, resources or bytecode."""


def message(text, *, identifier=10, voice='', speaker=''):
    """Native SC uses U+FF61 font blanks instead of lexer ASCII spaces."""
    return f'.message\t{identifier}\t{voice}\t{speaker}\t{text.replace(" ", chr(0xff61))}'


def choice_label(text):
    return ''.join(chr(ord(ch) + 0xfee0) if '!' <= ch <= '~'
                   else '\u3000' if ch == ' ' else ch for ch in text)


def build_scene():
    lines = [
        '; inert generated fixture',
        '.stage * synthetic.png 0 0',
        message('Hello world.', speaker='Aster'),
        message('Empty me.', identifier=10),
        message(r'Protected\ncontrol.', identifier=20),
        '.select\t' + choice_label('Choose left') + ':left '
        + choice_label('Choose right') + ':right',
        '.label left',
        '.chain synthetic.sc',
        '.end',
        '.label right',
        '.wait 10',
        '.end',
    ]
    return ('\r\n'.join(lines) + '\r\n').encode('cp932')
