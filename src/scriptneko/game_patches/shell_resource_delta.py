# SPDX-License-Identifier: GPL-3.0-only
"""Emit short stock-only deltas for the exact Sound of Drop shell profile."""

from hashlib import sha256
from struct import iter_unpack, unpack_from

from scriptneko.game_assets.profile_ids import canonical_profile_id
from . import short_stock_delta
from .errors import PatchError


PROFILE = ('profile_sound_drop_native_templates:steam-windows-en-native-shell-icons', '1.8.0')
CARRIERS = {
    'shizuku.exe': (
        21504,
        '2afd3151be2fc114c4e94b85a803d71dcab0b151832cbc0e64560e1ff4a6163e',
        'c551d2578a9f122cb8b67005c5ff8a64499e4c322190d48d876116d649a3b3e5',
        ((13560, 17656), (17824, 18848)),
    ),
    'lib/windows-i686/shizuku.exe': (
        23040,
        '5592e2909805ce7b08404eda80f5a1d55bc27ff152622bfd90baa6e6d5fb7ef1',
        '38dbb77707d65b19752b27cc2f07a60ebc610ff1fdb523dafcd9706548a02f5e',
        ((15168, 19264), (19432, 20456)),
    ),
}


OUR_LIFE = ('profile_our_life_graphics:steam-exact-platform-launcher-icons', '1.6.0')
OUR_LIFE_LINKS = ('profile_our_life_graphics:steam-exact-authored-character-links-v7', '1.7.0')
OUR_LIFE_SCREENS = ('profile_our_life_graphics:steam-en-authored-characters-and-static-screen-text-v8', '1.8.0')
OUR_LIFE_CARRIERS = {'OurLife.exe': (23552, '2443c8c9d1904c051be742c7bd67b16206fbe622cbd6aa684a3efea9e5be10e5', 'abaefb19777e5216e04924e3760dc8caf1cfaeb1d0f77434e35f8d9be97533b9', ((19144, 23240),)), 'OurLife-32.exe': (20480, '64a819e31c90f0c7a308384aa670cb984f0196ec53f675ccacd8cc7ac605c65b', '764717c70cb923c056e873c853086f592b2489f7eaf0eba470d454a414001235', ((16072, 20168),))}
OUR_LIFE_CHECKSUM = 216


def our_life_checksum(raw):
    field = OUR_LIFE_CHECKSUM
    total = sum(word for word, in iter_unpack('<H', raw[:field] + raw[field+4:]))
    while total >> 16:
        total = (total & 0xffff) + (total >> 16)
    return total + len(raw)


def requires_short_delta(profile, name, path):
    identity = canonical_profile_id(profile.get('profile_id')), profile.get('version')
    if identity not in (PROFILE, OUR_LIFE, OUR_LIFE_LINKS, OUR_LIFE_SCREENS, ('profile_sound_drop_native_templates:steam-windows-en-native-choice-prompt-speakers', '1.9.0')):
        return False
    carriers = OUR_LIFE_CARRIERS if identity in (OUR_LIFE, OUR_LIFE_LINKS, OUR_LIFE_SCREENS) else CARRIERS
    if name not in carriers and path not in carriers:
        return False
    if name != path:
        raise PatchError('invalid_outputs')
    return True


def encode(original, target, output, *, name, original_size, output_size, checkpoint=None, progress=None):
    ours = name in OUR_LIFE_CARRIERS
    size, stock_pin, masked_pin, slots = (OUR_LIFE_CARRIERS if ours else CARRIERS)[name]
    if (original_size, output_size) != (size, size):
        raise PatchError('invalid_outputs')
    if checkpoint:
        checkpoint()
    stock = original.read(size + 1)
    if len(stock) != size or sha256(stock).hexdigest() != stock_pin:
        raise PatchError('source_changed')
    if checkpoint:
        checkpoint()
    edited = target.read(size + 1)
    if len(edited) != size:
        raise PatchError('output_changed')
    masked = bytearray(edited)
    if ours:
        field = OUR_LIFE_CHECKSUM
        if unpack_from('<I', edited, field)[0] != our_life_checksum(edited):
            raise PatchError('output_changed')
        masked[field:field+4] = bytes(4)
    for start,end in slots:
        for channel in range(3):
            masked[start+channel:end:4] = bytes((end-start)//4)
    if sha256(masked).hexdigest() != masked_pin:
        raise PatchError('output_changed')
    output.write(short_stock_delta.encode(stock, edited))
    if progress:
        progress(size)
    return {'original_sha256':stock_pin, 'output_sha256':sha256(edited).hexdigest()}
