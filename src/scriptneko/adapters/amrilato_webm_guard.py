# SPDX-License-Identifier: GPL-3.0-only
"""Validate prepared Amrilato openings against exact native VP9/Opus streams."""

from scriptneko.game_assets.profile_ids import canonical_profile_id
from scriptneko.adapters import game_patch_starnova_guard as webm
from scriptneko.adapters.game_patch_sound_drop_core import require


FAMILY = 'profile_expression_amrilato_combined'
PROFILES = frozenset((f'{FAMILY}:windows-{locale}-localized-and-webp-v2', '1.4.0')
                     for locale in ('en', 'ja', 'zh-hans', 'zh-hant'))
PROFILES |= frozenset((f'{FAMILY}:windows-{locale}-localized-and-webp-narration-v3', '1.5.0')
                      for locale in ('en', 'ja', 'zh-hans', 'zh-hant'))
PROFILES |= frozenset((('profile_expression_amrilato_combined:windows-en-dictionary-dialogue-webp-v4', '1.6.0'),))
PREFIX = 'scriptneko-amrilato'
CARRIER = 'game/archive.rpa'
ARCHIVE_PIN = (648189308, 'c8a8a4d8c89ac50448ff9354908299edc007b5e8357f9e0c74c1c6faa3985746')
CLIP_LIMIT = 128 * 1024**2
CLIPS = {
    'op.webm': (22786161, '6297a3ef33263299b969697b8fdfb504df31b9b11dd249fff64e1a050549e2fd',
                4349, '86.967000'),
    'tl/jp/op.webm': (25385943, '11ae873441407b3d2dae2a47775fb9a6f6bc2f57a38cdbdc6adb184b32ddfa33',
                     4350, '87.000000'),
}
UPLOADS = {PREFIX + '/' + name: name for name in CLIPS}
FRAMES = 2609
PIXELS = (1280, 720)
FRAME_BYTES = PIXELS[0] * PIXELS[1] * 3 // 2


def selections(original, items):
    chosen = [row for row in items if row['path'].split('/', 1)[0].casefold() == PREFIX]
    if not chosen:
        return {}
    paths = {row['path'] for row in chosen}
    require(len(paths) == len(chosen) and paths <= UPLOADS.keys(),
            'Use only the original and Japanese Amrilato opening paths', 'conflict')
    matches = [(row['size'], row['sha256']) for row in original['files'] if row['name'] == row['path'] == CARRIER]
    require(matches == [ARCHIVE_PIN], 'Amrilato openings require the exact Steam archive', 'lineage')
    require(all(0 < row['size'] <= CLIP_LIMIT for row in chosen),
            'An Amrilato opening exceeds its native size limit', 'limit')
    return {UPLOADS[row['path']]: row for row in chosen}


def select(profile, original, items):
    chosen = selections(original, items)
    if chosen:
        require((canonical_profile_id(profile['profile_id']), profile['version']) in PROFILES,
                'Choose a verified Amrilato language recipe', 'lineage')
    return chosen


def verify_movie(stock, candidate, name, room, check, decoders):
    require(name in CLIPS, 'Unknown Amrilato opening', 'conflict')
    _, _, sound_count, duration = CLIPS[name]
    for path in (stock, candidate):
        webm.matroska(path)
    before, after = [webm.probe(path, room, decoders, check, ['-show_streams', '-show_format', '-show_chapters'],
                              maximum=128 * 1024) for path in (stock, candidate)]
    header = ('format_name', 'start_time', 'duration', 'nb_streams', 'nb_programs')
    require(before['chapters'] == after['chapters'] == []
            and before['format']['duration'] == duration
            and webm.identity(before['format'], header) == webm.identity(after['format'], header)
            and webm.tags(before['format']) == webm.tags(after['format']), 'Amrilato movie metadata changed')
    require([row['codec_name'] for row in before['streams']] ==
            [row['codec_name'] for row in after['streams']] == ['vp9', 'opus']
            and (before['streams'][0]['width'], before['streams'][0]['height']) == PIXELS,
            'Amrilato opening requires native VP9, Opus and 1280 × 720')
    streams = zip(before['streams'], after['streams'], strict=True)
    for index, (original, replacement) in enumerate(streams):
        common = ('index', 'codec_type', 'codec_name', 'time_base', 'start_pts', 'disposition')
        own = (('channels', 'sample_rate', 'channel_layout', 'extradata_size', 'extradata_hash') if index else
               ('width', 'height', 'pix_fmt', 'sample_aspect_ratio', 'color_range', 'color_space',
                'color_transfer', 'color_primaries'))
        require(webm.identity(original, common + own) == webm.identity(replacement, common + own)
                and webm.tags(original) == webm.tags(replacement), 'Amrilato stream metadata changed')
        keys = 'packet=pts,dts,duration' + (',flags,data_hash,size' if index else '')
        keys += ':packet_side_data=side_data_type,skip_samples,discard_padding,skip_reason,discard_reason'
        packets = [webm.probe(path, room, decoders, check,
                              ['-select_streams', str(index), '-show_entries', keys])['packets']
                   for path in (stock, candidate)]
        require(packets[0] == packets[1] and len(packets[0]) == (sound_count if index else FRAMES),
                'Amrilato native packet timing or sound changed')
    original_frames, new_frames = [webm.decoded(path, room, decoders, check, FRAME_BYTES)
                                   for path in (stock, candidate)]
    require(len(original_frames) == len(new_frames) == FRAMES
            and [clock for clock, _ in original_frames] == [clock for clock, _ in new_frames],
            'Amrilato decoded frame timing changed')
    require(any(old != new for (_, old), (_, new) in zip(original_frames, new_frames, strict=True)),
            'Prepared Amrilato opening contains no picture edit')
