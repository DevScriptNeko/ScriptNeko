# SPDX-License-Identifier: GPL-3.0-only
"""Encode the exact Seven Days append-only data XP3 as stock copy plus XOR."""

from struct import unpack

from .delta_shifted_xor import encode, exact
from .errors import PatchError


PROFILE = ('profile_seven_days_en:local-exact-english-with-seven-editable-jpeg-slots','1.8.0')
DATA = 'data.xp3'
MAGIC = b'XP3\r\n \n\x1a\x8bg\x01'
DATA_SIZE = 1_256_727_277
DATA_SHA = '743027e7084e2ad402a03f9b5bdbb35377a6a36af0c443191b73f28f137a4f75'


def applies(profile, name, path):
    return (profile.get('profile_id'),profile.get('version')) in (PROFILE, ('profile_seven_days_en:local-exact-japanese-paired-display-and-stills', '1.9.0'), ('profile_seven_days_en:local-exact-japanese-ruby-context-and-stills', '1.9.1'), ('profile_seven_days_en:local-exact-japanese-empty-ruby-context-and-stills', '1.9.2'), ('profile_seven_days_en:local-exact-japanese-ruby-choice-context-and-stills', '1.9.3'), ('profile_seven_days_en:local-exact-japanese-matched-controls-and-stills', '1.9.4'), ('profile_seven_days_en:local-exact-japanese-choice-captions-and-stills', '1.9.5'), ('profile_seven_days_en:local-exact-japanese-linked-literals-and-stills', '1.9.8'), ('profile_seven_days_en:local-exact-japanese-annotated-glyphs-and-stills', '1.9.9')) and name==path==DATA


def write(original, target, destination, *, source, output, checkpoint):
    source_size,output_size = source['size'],output['size']
    if (source_size,source['sha256'])!=(DATA_SIZE,DATA_SHA) or output_size<=source_size:
        raise PatchError('invalid_outputs')
    before,after = exact(original,0,19),exact(target,0,19)
    old_index, = unpack('<Q',before[11:])
    new_index, = unpack('<Q',after[11:])
    if before[:11]!=MAGIC or after[:11]!=MAGIC or not 19<=old_index<source_size or not source_size<=new_index<output_size:
        raise PatchError('invalid_outputs')
    # The XP3 rewriter appends new members and an index to all original bytes,
    # changing only the 8-byte original index pointer. The shifted encoder
    # verifies each original payload byte rather than trusting those offsets.
    copies = ((0,0,11),(19,19,source_size-19))
    result = encode(original,target,destination,source_size,output_size,copies,checkpoint or (lambda: None))
    if (result['original_sha256'],result['output_sha256'],result['literal_bytes'])!=(DATA_SHA,output['sha256'],0):
        raise PatchError('output_changed')
    return result
