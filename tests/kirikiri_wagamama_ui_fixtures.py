"""Original generated UI text; no game scripts, binaries or asset samples."""
import struct


def fefe1(text):
    data = text.encode('utf-16le')
    result = bytearray(b'\xfe\xfe\x01\xff\xfe')
    for offset in range(0, len(data), 2):
        value, = struct.unpack_from('<H', data, offset)
        # Independent bit-position formulation of the documented involution.
        swapped = sum(((value >> bit) & 1) << (bit ^ 1) for bit in range(16))
        result.extend(struct.pack('<H', swapped))
    return bytes(result)


COMMON = dict(variant='wagamama-demo-steam', variant_version='1.0.0', encoding='utf-16le-fefe1')


def config(schema):
    return {**COMMON, 'schema': schema}


SYSLANG = ('# Original generated UI table\r\n!section system\r\n'
           'TitleCaption\t\tGenerated &Game ${name} %02d\r\n'
           'ConfigPreviewText\tFirst sample,Second sample,Third sample\r\n'
           ':fsres=nearest\t&Nearest size\r\n'
           'FontFace_Native\tVisible face alias\r\n')

HELP = ('# original comment\r\nreset\treset_button\r\n'
        '\tReset ${choice({nested:"value"})} at %02d\r\n\r\n'
        'audio\r\n\tVolume ${enabled?"on":"off"}\tCtrl+M\r\n')

SCRIPT = ('// native technical fields\r\n'
          'var config=%[name:"native.id",caption:"Visible &View",exp:"execute(native.id)"];\r\n'
          'System.inform("Failed " + dynamicValue + loadResource("native.path"));\r\n'
          'GetSystemLangMessage("native.lookup.id", "Fallback");\r\n'
          'System.inform(@"Value ${count}");\r\n')

KAG = ('*start|opaque page identity\r\n'
       '@iscript\r\nvar code="never exposed";\r\n@endscript\r\n'
       '[button text="Visible button" target=*opaque storage=native.ks]\r\n'
       'Generated prose[l][r]\r\n')
