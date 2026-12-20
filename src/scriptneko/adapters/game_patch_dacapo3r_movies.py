# SPDX-License-Identifier: GPL-3.0-only
"""Validate prepared edits to qualified native Da Capo III R movie slots."""

from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from scriptneko.adapters.game_patch_tokyo_babel_mpeg import checked_copy, trace, trusted_tools
from scriptneko.game_library.paths import open_readonly
from scriptneko.game_patches.reader import hash_stream
from scriptneko.sdk import GameAssetError

from . import dacapo3r_variable_mp4


PROFILE = ('profile_da_capo_3_r:windows-steam-en-circus-and-prepared-avc', '1.4.0')
EIGHT_FILMS = ('profile_da_capo_3_r:windows-steam-en-circus-and-eight-prepared-avc', '1.5.0')
ELEVEN_FILMS = ('profile_da_capo_3_r:windows-steam-en-circus-and-eleven-prepared-avc', '1.6.0')
SHOT008 = ('profile_da_capo_3_r:windows-steam-en-circus-and-shot008-prepared-avc', '1.7.0')
ALPHABET_GROUPS = ('profile_da_capo_3_r:windows-steam-en-circus-and-alphabet-graphics', '1.8.0')
PREPARED_PROFILES = (PROFILE, EIGHT_FILMS, ELEVEN_FILMS, SHOT008, ALPHABET_GROUPS)
PREFIX = 'scriptneko-da-capo-iii-r'
PATH = 'DC3_Data/StreamingAssets/movies'
CATALOG = Path(__file__).with_name('dacapo3r_movie_contract.json')
BUFFER = 1024**2


def require(valid, message, code='invalid'):
    if not valid:
        raise GameAssetError(code, message)


def catalogue(profile=PROFILE):
    path = CATALOG.with_name('dacapo3r_eight_movie_contract.json') if profile == EIGHT_FILMS else CATALOG
    if profile in (ELEVEN_FILMS, SHOT008, ALPHABET_GROUPS):
        path = CATALOG.with_name('dacapo3r_eleven_movie_contract.json')
    entries = json.loads(path.read_bytes())
    if profile in (SHOT008, ALPHABET_GROUPS):
        entries.update(json.loads(CATALOG.with_name('dacapo3r_shot008_movie_contract.json').read_bytes()))
    if profile == ALPHABET_GROUPS:
        entries.update(json.loads(CATALOG.with_name('dacapo3r_alphabet_movie_contract.json').read_bytes()))
    return entries


def selections(plan, files, identity):
    uploads = [row for row in files if row['path'].split('/',1)[0].casefold() == PREFIX]
    if not uploads:
        return {}
    selected_profile = tuple(identity())
    require(selected_profile in PREPARED_PROFILES, 'Select the Da Capo III R recipe with prepared films', 'lineage')
    by_name = {row['name']:row for row in plan['files'] if row['name'] == row['path']}
    qualified = {f'{PREFIX}/{name}': (f'{PATH}/{name}', rule) for name, rule in catalogue(selected_profile).items()}
    selected = {}
    for row in uploads:
        require(row['path'] in qualified, 'Unknown Da Capo III R prepared film path')
        name, contract = qualified[row['path']]
        source = by_name.get(name,{})
        require(name not in selected, 'Prepared Da Capo III R film paths must be unique', 'conflict')
        require((source.get('sha256'), source.get('size')) == (contract['source_sha256'], contract['size']),
                'The exact Da Capo III R source film is required', 'lineage')
        require(type(row['size']) is int and contract['size'] <= row['size'] <= contract.get('max_size', contract['size']),
                'Prepared Da Capo III R film must preserve its native size', 'limit')
        selected[name] = row, contract
    return selected


def validate_bytes(stock, candidate, rule, checkpoint):
    size = rule['size']
    require(candidate.stat().st_size == size, 'Prepared Da Capo III R movie size changed', 'limit')
    with (open_readonly(stock.parent,stock.name,prevent_changes=True,writable_parents=True) as source,
          candidate.open('rb') as target):
        require(hash_stream(source,size,checkpoint) == {'size':size,'sha256':rule['source_sha256']},
                'The Da Capo III R film source changed after capture', 'source_changed')
        offset = 0
        source.seek(offset)
        for start, length in (*rule['ranges'], (size,0)):
            require(offset <= start <= start+length <= size, 'Invalid qualified Da Capo III R movie extent')
            while offset < start:
                checkpoint()
                count = min(start-offset,BUFFER)
                first, second = source.read(count), target.read(count)
                require(len(first) == count and first == second,
                        'Da Capo III R movie changed outside its approved byte ranges')
                offset += count
            offset = start+length
            source.seek(offset)
            target.seek(offset)
        require(not source.read(1) and not target.read(1), 'Unexpected bytes after the Da Capo III R movie')


def decoded(decoder, movie, log, checkpoint, rule):
    args = ('-v','error','-nostdin','-err_detect','explode','-xerror','-protocol_whitelist','file','-f','mov',
            '-threads','2','-copyts','-i',movie,'-map','0:v:0','-an','-fps_mode','passthrough','-enc_time_base:v','demux',
            '-threads:v','1','-pix_fmt','yuv420p','-c:v','rawvideo','-f','framehash','-hash','sha256','-')
    data = trace(decoder,args,log,checkpoint,maximum=2*BUFFER)
    width,height = rule['dimensions']
    require(f'#dimensions 0: {width}x{height}'.encode() in data and f'#tb 0: {rule["clock"]}'.encode() in data,
            'The Da Capo III R movie changed its native picture dimensions or timescale')
    rows = [tuple(cell.strip() for cell in line.split(b',')) for line in data.splitlines() if not line.startswith(b'#')]
    frame_size = str(width*height*3//2).encode()
    require(len(rows) == rule['pictures'] and all(len(row) == 6 and row[0] == b'0' and row[4] == frame_size
            and len(row[5]) == 64 for row in rows), 'The Da Capo III R movie changed the decoded frame count')
    return rows


def validate(stock, candidate, rule, decoder, room, checkpoint):
    validate_bytes(stock,candidate,rule,checkpoint)
    before = decoded(decoder,stock,room/'original.frames',checkpoint,rule)
    after = decoded(decoder,candidate,room/'prepared.frames',checkpoint,rule)
    first, stop = rule['window']
    def timing(frame):
        # FFmpeg can associate a different packet duration with a displayed
        # frame after legal reordering. Its PTS and the original stts are exact.
        return frame[:3]+frame[4:5] if rule['variable_sample_durations'] else frame[:-1]

    require(before[:first] == after[:first] and before[stop:] == after[stop:]
            and [timing(frame) for frame in before] == [timing(frame) for frame in after],
            'The Da Capo III R movie changed its presentation clocks or an unapproved frame')
    require(before[first:stop] != after[first:stop], 'The prepared Da Capo III R movie has no visible edit')


@contextmanager
def prepare(profile, plan, outputs, originals, extras, scratch, checkpoint):
    approved = selections(plan,extras,lambda:(profile['profile_id'],profile['version']))
    if not approved:
        yield outputs, extras
        return
    baseline = {row['name']:row for row in outputs}
    updated = {}
    with TemporaryDirectory(dir=scratch,prefix='sn-da-capo-movies-') as directory, trusted_tools(checkpoint) as (decoder,_):
        for number, (name, (upload, rule)) in enumerate(approved.items()):
            row = baseline.get(name,{})
            require((row.get('sha256'),row.get('size')) == (rule['source_sha256'],rule['size']),
                    'An existing Da Capo III R export conflicts with the prepared movie', 'conflict')
            local = Path(directory)/str(number)
            local.mkdir()
            media = local/'verified.mp4'
            evidence = {key: upload[key] for key in ('size','sha256')}
            maximum = rule.get('max_size', rule['size'])
            checked_copy(upload['source'], media, evidence, maximum, checkpoint, code='upload_changed')
            original = Path(originals[name])
            result = {**row, **evidence, 'path': media}
            if rule.get('shifted_copy'):
                proof = dacapo3r_variable_mp4.validate(Path(name).name, original, media, local, checkpoint)
                require((proof.output_size, proof.output_sha256) == (evidence['size'], evidence['sha256']),
                        'Prepared Da Capo III R movie changed after capture', 'upload_changed')
                result['dacapo_shifted_stock_extents'] = proof.stock_ranges
            else:
                with open_readonly(original.parent, original.name, prevent_changes=True, writable_parents=True):
                    validate(original, media, rule, decoder, local, checkpoint)
            updated[name] = result
        used = {upload['path'] for upload,_ in approved.values()}
        yield [updated.get(row['name'],row) for row in outputs], [row for row in extras if row['path'] not in used]


@contextmanager
def after(previous, profile, plan, outputs, originals, extras, scratch, checkpoint):
    with previous(profile, plan, outputs, originals, extras, scratch, checkpoint) as (prior, remaining):
        with prepare(profile, plan, prior, originals, remaining, scratch, checkpoint) as amended:
            yield amended
