"""Private, resumable extra patch files; browser paths never become host paths.

Only numbered files are written inside generated upload directories. A sealed
receipt binds portable destination names to exact bytes before release intake.
"""
from hashlib import sha256
import json
import os
import re
import shutil
from time import time

from scriptneko.game_application.native import GameApplicationError, MAX_FILES as MAX_TOTAL_FILES, _parts, _tree
from scriptneko.game_assets.contracts import GameAssetError
from scriptneko.game_library.paths import open_readonly
from scriptneko.paths import within
from .game_asset_exports import _digest
from .game_asset_projects import _atomic
from .game_patch_native_files import MAX_MOVIE_BYTES, captured_luca_movie
from .game_patch_wee3_media import wee3_movie_uploads
from . import dal_segno_title_windows
from . import dal_segno_prepared
from . import fureraba_prepared_credit
from .edo_logo_release import select_upload as edo_logo_upload
from .amnesia_prepared_mpeg import selections as amnesia_prepared_uploads
from .clockwork_logo_prepared import selects as clockwork_logo_upload
from .wee1_prepared_movies import selections as wee1_movie_uploads
from .wee2_prepared_movies import selections as wee2_movie_uploads
from .seabed_ending_prepared import selection as seabed_ending_upload
from .ztd_opening_prepared import selections as ztd_opening_uploads
from .game_patch_baldr_media import selections as baldr_movie_uploads
from .game_patch_bustafellows_media import match_bustafellows_movies
from .will_caption_media import selections as will_caption_uploads
from .musicus_ending_media import selections as musicus_ending_uploads
from .hou_plus_opening_media import selections as hou_plus_opening_uploads
from .hou_plus_multi_opening_media import selections as hou_plus_multi_opening_uploads
from .game_patch_cinderella_media import cinderella_movie_upload
from .game_patch_flowers_opening import match_flowers_movie
from .game_patch_flowers_summer import match_summer_movie
from .game_patch_until_then_media import selections as until_then_movie_uploads
from .game_patch_root_letter_wmv import root_letter_movie_uploads
from .game_patch_kanon_openings import kanon_movie_uploads
from .game_patch_nosleep_avc import nosleep_avc_uploads
from .game_patch_caffeine_media import chosen_files as caffeine_movie_uploads
from .game_patch_sona_media import selections as sona_movie_uploads
from .game_patch_sekimeiya_media import selections as sekimeiya_movie_uploads
from .game_patch_sekimeiya_devbook import select as sekimeiya_devbook_upload
from .game_patch_kindred_media import selections as kindred_movie_uploads
from .game_patch_ward_media import selections as ward_movie_uploads
from .game_patch_seven_days_movie import seven_days_movie_uploads
from .chrono_media_contract import selections as chrono_uploads
from .game_patch_dr2_movie import selections as dr2_movie_upload
from .game_patch_starnova_media import selections as starnova_movie_uploads
from .game_patch_fault_one_media import selections as fault_one_movie_uploads
from .game_patch_fault_two_media import selections as fault_two_movie_uploads
from .game_patch_sound_drop_media import selections as sound_drop_movie_uploads
from .game_patch_milk_outside import selections as milk_outside_movie_uploads
from .game_patch_distant_english import select as distant_movie_uploads
from .game_patch_everlasting_opening import selections as everlasting_opening_upload
from .game_patch_spirit_hunter_ng_credit_slots import selections as spirit_hunter_ng_uploads
from .prepared_cube_release import selections as oxenfree_cube_uploads
from .prepared_oxenfree_splash_release import declaration as oxenfree_splash_upload
from .validate_prepared_movies import selection as silver_uploads
from .amrilato_webm_guard import selections as amrilato_opening_uploads
from .game_patch_iwaihime_asf import selections as iwaihime_movie_uploads
from .game_patch_kunado_wmv import selections as kunado_movie_uploads
from . import kunado_ofl_release
from .game_patch_fatal_en_opening import select_upload as fatal_en_opening_upload
from .game_patch_fatal_base_movies import select_uploads as fatal_base_movie_uploads
from .game_patch_tokyo_babel_mpeg import selections as tokyo_movie_uploads
from .game_patch_tokyo_pe import declarations as tokyo_pe_uploads
from .tokyo_dark_old_webm import select as tokyo_dark_vp8_uploads
from .prepared_kb2j import select as prepared_kb2j_upload
from .steins_original_prepared_credits import select as steins_credit_upload
from .steins_original_op2_credits import select as steins_op2_upload
from .narcissu_prepared_mpeg import select as narcissu_final_i_upload
from .rose2_prepared_openings import selection as rose2_opening_selection
from .summer_rb_cinema import select as summer_rb_credit_uploads
from .trails_polish_font_release import select as trails_polish_font_upload
from .game_patch_wee3_original_mpeg import uploads as wee3_original_uploads
from .game_patch_clockwork_mpeg2 import select_upload as clockwork_movie_upload
from .clockwork_wmv3_issuer import UPLOAD as CLOCKWORK_WMV, select as clockwork_wmv_upload
from .game_patch_umineko_answers_mpeg import selections as umineko_movie_uploads
from .game_patch_ciconia_media import select_upload as ciconia_movie_upload
from .highway_boot_issuer import selections as highway_boot_uploads
from .highway_boot_guard import PREFIX as HIGHWAY_BOOT_PREFIX, MEDIA_PREFIX as HIGHWAY_ORIGINAL_PREFIX
from .game_patch_ciconia_mpeg_batch import (select_uploads as ciconia_movies,
                                       nested_movie_path as ciconia_nested_path)

from .game_patch_nightshade_author import declarations as nightshade_uploads
from .game_patch_gahkthun_media import declarations as gahkthun_uploads
from .trails_vp9_media import selections as trails_vp9_uploads
from .game_patch_raging_loop_avc import selection as raging_loop_uploads
from .raging_reflection_route import selection as raging_loop_reflection_upload
from .loopers_opening_vp9 import selections as loopers_opening_uploads
from .slay_cabin_final_picture import selections as slay_cabin_upload
from .game_patch_future_radio_opening import selections as future_radio_uploads
from .psychedelica_ending_media import select as psychedelica_ending_upload
from .game_patch_dacapo3r_movies import selections as dacapo_uploads

PART_SIZE = 4 * 1024**2
MAX_BYTES = 16 * 1024**3
MAX_STORAGE = 32 * 1024**3
MAX_FILES = 4096
MAX_METADATA = 32 * 1024**2
MAX_PARTS = 8192
RESERVE = 128 * 1024**2
_ID = re.compile(r'[a-f0-9]{32}\Z')
_HASH = re.compile(r'[a-f0-9]{64}\Z')


from .game_patch_nirvana_hdr import selections as nirvana_hdr_uploads


from .game_patch_nirvana_lighting import selection as nirvana_lighting_upload


from .game_patch_nirvana_lighting_cohort import selections as cohort_lighting_upload


class GamePatchFiles:
    def __init__(self, owner):
        self.owner = owner
        self.root = owner.runtime.paths.root / 'game-patch-files'
        self.root.mkdir(parents=True, exist_ok=True)
        self.pool = owner.runtime.executor(1)
        self.running = set()
        self.cancelled = set()

    def _directory(self, identity):
        if type(identity) is not str or not _ID.fullmatch(identity):
            raise GameAssetError('invalid', 'Canonical patch upload ID required')
        return within(self.root, identity)

    @staticmethod
    def declarations(value):
        if type(value) is not list or not 1 <= len(value) <= MAX_FILES:
            raise GameAssetError('invalid', 'Declare one to 4096 additional patch files')
        result = []
        try:
            for row in value:
                if (type(row) is not dict or set(row) != {'path', 'size'}
                        or type(row['size']) is not int or not 0 <= row['size'] <= MAX_BYTES):
                    raise GameAssetError('invalid', 'Additional files require a relative path and byte size')
                result.append({'path': '/'.join(_parts(row['path'])), 'size': row['size']})
            _tree([row['path'] for row in result])
        except (GameApplicationError, UnicodeError):
            raise GameAssetError('invalid', 'Additional file paths must be unique portable relative paths') from None
        if sum(row['size'] for row in result) > MAX_BYTES:
            raise GameAssetError('limit', 'Additional patch files exceed 16 GiB')
        return result

    def compatible(self, actor, project, files):
        plan = self.owner.exports.application_plan(actor, project)
        if any(row['path'].startswith(dal_segno_prepared.PREFIX) for row in files):
            captured = self.owner.exports._source(actor, project)[2].manifest['profile']
            handler = dal_segno_title_windows if dal_segno_title_windows.matches(captured) else dal_segno_prepared
            handler.selected(plan, files, captured)
        nightshade_uploads(plan, files)
        gahkthun_uploads(plan, files)
        trails_vp9_uploads(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        raging_loop_uploads(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        raging_loop_reflection_upload(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        loopers_opening_uploads(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        slay_cabin_upload(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        future_radio_uploads(plan, files)
        psychedelica_ending_upload(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        def dacapo_identity():
            native = self.owner.exports._source(actor, project)[2].manifest["profile"]
            return native["profile_id"], native["version"]
        dacapo_uploads(plan, files, dacapo_identity)
        cinderella_movie_upload(plan, files)
        until_then_movie_uploads(plan, files)
        root_letter_movie_uploads(plan, files)
        kanon_movie_uploads(plan, files)
        nosleep_avc_uploads(plan, files,
            profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        caffeine_paths = {row['path'] for row in caffeine_movie_uploads(plan, files,
            profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        sona_movie_uploads(plan, files)
        def sekimeiya_profile():
            return self.owner.exports._source(actor, project)[2].manifest['profile']
        sekimeiya_movie_uploads(plan, files, profile_lookup=sekimeiya_profile)
        devbook = sekimeiya_devbook_upload(plan, files, sekimeiya_profile)
        kindred_movie_uploads(plan, files)
        ward_movie_uploads(plan, files)
        seven_days_movie_uploads(plan, files)
        def chrono_identity():
            selected = self.owner.exports._source(actor, project)[2].manifest["profile"]
            return selected["profile_id"], selected["version"]
        chrono_paths = {row["path"] for row in chrono_uploads(plan, files, chrono_identity).values()}
        dr2 = dr2_movie_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        starnova_movie_uploads(plan, files)
        fault_one_paths = {row['path'] for row in fault_one_movie_uploads(plan, files).values()}
        fault_two_paths = {row['path'] for row in fault_two_movie_uploads(plan, files).values()}
        sound_drop_movie_uploads(plan, files)
        milk_outside_movie_uploads(plan, files)
        distant_paths = {row["path"] for row in distant_movie_uploads(plan, files).values()}
        everlasting_opening_upload(plan, files)
        qualified_ng_paths = {row['path'] for row in spirit_hunter_ng_uploads(plan, files).values()}
        nirvana_hdr_paths = {item['path'] for item in nirvana_hdr_uploads(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        nirvana_lighting = nirvana_lighting_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        cohort_lighting_paths = {row['path'] for group in cohort_lighting_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values() for row in group.values()}
        oxenfree_cube_paths = {item['path'] for item in oxenfree_cube_uploads(plan, files).values()}
        oxenfree_splash = oxenfree_splash_upload(plan, files,
            profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        silver_paths = {item['path'] for item in silver_uploads(plan, files,
            profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        amrilato_paths = {row['path'] for row in amrilato_opening_uploads(plan, files).values()}
        iwaihime_movie_uploads(plan, files)
        kunado_paths = {entry['path'] for entry in kunado_movie_uploads(plan, files,
            profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        kunado_ofl_paths = kunado_ofl_release.upload_paths(self.owner.exports, actor, project, plan, files)
        fatal_en_opening_upload(plan, files)
        fatal_base_movie_uploads(plan, files)
        tokyo_movie_uploads(plan, files)
        tokyo_pe_uploads(plan, files)
        tokyo_dark_vp8_uploads(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        kb2j = prepared_kb2j_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        amnesia_paths = {row['path'] for row in amnesia_prepared_uploads(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        clockwork_logo = clockwork_logo_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        edo_logo = edo_logo_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        credits = steins_credit_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        op2 = steins_op2_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        narcissu = narcissu_final_i_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        trails_font_files = trails_polish_font_upload(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        summer_rb_credit_uploads(plan, files, lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        wee3_original_uploads(plan, files, profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        prepared_clockwork = clockwork_movie_upload(plan, files)
        prepared_clockwork_wmv = (clockwork_wmv_upload(plan, files,
            self.owner.exports._source(actor, project)[2].manifest["profile"])
            if any(row["path"].casefold() == CLOCKWORK_WMV for row in files) else None)
        prepared_umineko_paths = {row['path'] for row in umineko_movie_uploads(plan, files,
            profile_lookup=lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        ciconia_paths = ciconia_movies(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        prepared_ciconia = ciconia_movie_upload(plan,
            [row for row in files if not ciconia_nested_path(row["path"])],
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile'])
        flowers = match_flowers_movie(plan, files)
        summer = match_summer_movie(plan, files)
        movie = captured_luca_movie(plan)
        movie_upload = next((row for row in files if movie and row['path'] == movie['path']), None)
        if movie_upload is not None and not 0 < movie_upload['size'] <= MAX_MOVIE_BYTES:
            raise GameAssetError('limit', 'The prepared native movie archive exceeds its supported size')
        prepared_wee = wee3_movie_uploads(plan, files)
        def captured_profile_identity():
            selected = self.owner.exports._source(actor, project)[2].manifest['profile']
            return selected['profile_id'], selected['version']
        prepared_wee1 = {row['path'] for row in wee1_movie_uploads(plan, files, captured_profile_identity).values()}
        prepared_wee2 = {row['path'] for row in wee2_movie_uploads(plan, files, captured_profile_identity).values()}
        seabed_ending = seabed_ending_upload(plan, files, captured_profile_identity)
        ztd_openings = {row['path'] for row in ztd_opening_uploads(plan, files, captured_profile_identity).values()}
        prepared_baldr = baldr_movie_uploads(plan, files)
        busta_movie = match_bustafellows_movies(plan, files)
        will_caption_paths = {item['path'] for item, _ in will_caption_uploads(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        musicus_paths = {item['path'] for item, _ in musicus_ending_uploads(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        hou_plus_paths = {item['path'] for item in hou_plus_opening_uploads(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        hou_plus_multi_paths = {item['path'] for item in hou_plus_multi_opening_uploads(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest['profile']).values()}
        if any(row['path'].casefold().startswith((HIGHWAY_BOOT_PREFIX, HIGHWAY_ORIGINAL_PREFIX.casefold())) for row in files):
            highway_boot_uploads(plan, files, self.owner.exports._source(actor, project)[2].manifest['profile'])
        rose2_opening_selection(lambda: self.owner.exports._source(actor, project)[2].manifest['profile'], plan, files)
        prepared_fureraba = fureraba_prepared_credit.selection(plan, files,
            lambda: self.owner.exports._source(actor, project)[2].manifest["profile"])
        paths = [row['path'] for row in plan['files']]
        if devbook is not None:
            files = [row for row in files if row is not devbook]
        paths.extend(row['path'] for row in files
                     if row['path'] not in cohort_lighting_paths and row is not prepared_fureraba and row is not clockwork_logo and row is not edo_logo and row['path'] not in amnesia_paths and (kb2j is None or row is not kb2j[1]) and (credits is None or row is not credits[1]) and (op2 is None or row is not op2[1]) and row not in trails_font_files and row is not narcissu and row is not nirvana_lighting and row['path'] not in nirvana_hdr_paths and row['path'] not in qualified_ng_paths and row is not oxenfree_splash and row['path'] not in oxenfree_cube_paths and row['path'] not in silver_paths and row['path'] not in amrilato_paths and row['path'] not in prepared_wee and row['path'] not in busta_movie and row['path'] not in will_caption_paths and row['path'] not in musicus_paths and row['path'] not in hou_plus_paths and row['path'] not in hou_plus_multi_paths
                     and row['path'] not in fault_one_paths and row['path'] not in fault_two_paths
                     and row['path'] not in prepared_wee1 and row['path'] not in prepared_wee2
                     and row is not seabed_ending
                     and row['path'] not in ztd_openings
                     and row['path'] not in caffeine_paths and row['path'] not in kunado_paths and row['path'] not in prepared_umineko_paths and row['path'] not in kunado_ofl_paths
                     and not any(row is candidate for candidate in prepared_baldr)
                     and row['path'] not in dr2 and row["path"] not in distant_paths and row is not prepared_clockwork and row is not prepared_clockwork_wmv and row is not prepared_ciconia and row["path"] not in ciconia_paths and row["path"] not in chrono_paths and row is not flowers and row is not summer and (movie is None or row['path'] != movie['path']))
        try:
            if len(paths) > MAX_TOTAL_FILES:
                raise GameAssetError('limit', f'Native and additional patch files exceed {MAX_TOTAL_FILES} files')
            _tree(paths)
        except GameApplicationError:
            raise GameAssetError('conflict', 'Additional files collide with game archive destinations') from None

    def _load(self, identity):
        path = within(self._directory(identity), 'upload.json')
        if not path.is_file():
            raise GameAssetError('not_found', 'Patch file upload not found')
        with path.open('rb') as stream:
            raw = stream.read(MAX_METADATA + 1)
        try:
            if len(raw) > MAX_METADATA:
                raise ValueError()
            job = json.loads(raw.decode('utf-8'))
            if (type(job) is not dict or job.get('upload_id') != identity
                    or type(job.get('actor_id')) is not int or job['actor_id'] < 1
                    or type(job.get('project_id')) is not str or not _ID.fullmatch(job['project_id'])
                    or job.get('state') not in {'uploading', 'sealing', 'sealed', 'failed', 'cancelled'}
                    or type(job.get('files')) is not list):
                raise ValueError()
            declared = self.declarations([{key: row[key] for key in ('path', 'size')} for row in job['files']])
            part_count = 0
            for row, expected in zip(job['files'], declared):
                if (type(row.get('received')) is not int or not 0 <= row['received'] <= expected['size']
                        or set(row) not in ({'path', 'size', 'received', 'parts'}, {'path', 'size', 'received', 'parts', 'sha256'})
                        or type(row['parts']) is not list
                        or 'sha256' in row and (type(row['sha256']) is not str or not _HASH.fullmatch(row['sha256']))):
                    raise ValueError()
                position = 0
                for part in row['parts']:
                    if (type(part) is not dict or set(part) != {'offset', 'size', 'sha256'}
                            or type(part['offset']) is not int or part['offset'] != position
                            or type(part['size']) is not int or not 1 <= part['size'] <= PART_SIZE
                            or type(part['sha256']) is not str or not _HASH.fullmatch(part['sha256'])):
                        raise ValueError()
                    position += part['size']
                    part_count += 1
                if position != row['received'] or part_count > MAX_PARTS:
                    raise ValueError()
            if job['state'] == 'sealed' and (any(row['received'] != row['size'] or 'sha256' not in row
                                               for row in job['files']) or job.get('receipt_digest') != self._receipt(job)):
                raise ValueError()
        except (ValueError, KeyError, TypeError, UnicodeError, RecursionError, GameAssetError):
            raise GameAssetError('upload_changed', 'Patch upload receipt is invalid') from None
        return job

    @staticmethod
    def _receipt(job):
        return _digest({'upload_id': job['upload_id'], 'actor_id': job['actor_id'],
                        'project_id': job['project_id'], 'files': [
                            {key: row[key] for key in ('path', 'size', 'sha256')} for row in job['files']]})

    def _save(self, job):
        job['updated_at'] = time()
        if len(json.dumps(job, ensure_ascii=False).encode('utf-8')) > MAX_METADATA:
            raise GameAssetError('limit', 'Patch upload metadata exceeds limit')
        _atomic(within(self._directory(job['upload_id']), 'upload.json'), job)

    def _owned(self, actor, project, identity):
        self.owner.imports.authorize(actor, project)
        job = self._load(identity)
        if (job['actor_id'], job['project_id']) != (actor, project):
            raise GameAssetError('not_found', 'Patch file upload not found')
        return job

    @staticmethod
    def _public(job):
        return {key: job[key] for key in ('upload_id', 'state', 'error')} | {
            'files': [{key: row[key] for key in ('path', 'size', 'received', 'sha256') if key in row}
                      for row in job['files']],
            'total_size': sum(row['size'] for row in job['files']),
            'received_size': sum(row['received'] for row in job['files']),
            'part_size': PART_SIZE, 'receipt_digest': job.get('receipt_digest')}

    def _path(self, identity, index):
        return within(self._directory(identity), f'{index:04d}.bin')

    def begin(self, actor, project, identity, body):
        self.owner.imports.authorize(actor, project)
        if type(body) is not dict or set(body) != {'files'}:
            raise GameAssetError('invalid', 'Supply the additional file declarations')
        files = self.declarations(body['files'])
        directory = self._directory(identity)
        with self.owner.lock:
            if directory.exists() and within(directory, 'upload.json').exists():
                job = self._owned(actor, project, identity)
                if [{key: row[key] for key in ('path', 'size')} for row in job['files']] != files:
                    raise GameAssetError('conflict', 'Upload ID already freezes other file declarations')
                self._resume(job)
                return self._public(job)
            # A process may stop between mkdir and its first atomic receipt.
            # Such an unacknowledged admission owns no binary inputs and can
            # be replayed with the same ID. Never adopt unrelated contents.
            if directory.exists() and any(path.name != 'upload.pending' for path in directory.iterdir()):
                raise GameAssetError('conflict', 'Additional upload staging contains unrecognized files')
            self.compatible(actor, project, files)
            reserved = 0
            retained = 0
            for candidate in self.root.iterdir():
                if candidate.is_dir() and _ID.fullmatch(candidate.name):
                    if not within(candidate, 'upload.json').exists():
                        continue
                    other = self._load(candidate.name)
                    if other['state'] in {'uploading', 'sealing'}:
                        raise GameAssetError('busy', 'Finish or cancel the current additional file upload')
                    if other['state'] != 'cancelled':
                        retained += 1
                        reserved += sum(row['size'] for row in other['files'])
            if retained >= 128:
                raise GameAssetError('limit', 'Remove unused additional file uploads before creating another')
            total = sum(row['size'] for row in files)
            if reserved + total > MAX_STORAGE:
                raise GameAssetError('limit', 'Additional file staging quota exceeds 32 GiB; remove unused uploads')
            if shutil.disk_usage(self.root).free < total + RESERVE:
                raise GameAssetError('disk_space', 'Insufficient space for additional patch files')
            directory.mkdir(exist_ok=True)
            job = {'upload_id': identity, 'actor_id': actor, 'project_id': project, 'state': 'uploading',
                   'files': [row | {'received': 0, 'parts': []} for row in files], 'error': None, 'created_at': time()}
            self._save(job)
            return self._public(job)

    def status(self, actor, project, identity):
        with self.owner.lock:
            job = self._owned(actor, project, identity)
            self._resume(job)
            return self._public(job)

    def part(self, actor, project, identity, index, offset, data):
        with self.owner.lock:
            job = self._owned(actor, project, identity)
            if (type(index) is not int or not 0 <= index < len(job['files'])
                    or type(offset) is not int or offset < 0 or type(data) is not bytes
                    or not 1 <= len(data) <= PART_SIZE):
                raise GameAssetError('invalid', 'Supply one bounded binary part and canonical offset')
            if job['state'] != 'uploading':
                raise GameAssetError('conflict', 'The additional file upload is immutable')
            row = job['files'][index]
            if offset + len(data) > row['size'] or offset > row['received']:
                raise GameAssetError('conflict', 'Additional file part exceeds the declared size or committed offset')
            path = self._path(identity, index)
            if path.exists() and path.stat().st_size < row['received'] or not path.exists() and row['received']:
                raise GameAssetError('upload_changed', 'Committed additional file bytes are unavailable')
            with path.open('r+b' if path.exists() else 'x+b') as stream:
                if os.fstat(stream.fileno()).st_nlink != 1:
                    raise GameAssetError('upload_changed', 'Additional file staging contains linked bytes')
                # A process may stop after fsync but before the receipt commit.
                # Never adopt that unacknowledged tail on recovery or replay.
                stream.truncate(row['received'])
                if offset < row['received']:
                    stream.seek(offset)
                    if offset + len(data) > row['received'] or stream.read(len(data)) != data:
                        raise GameAssetError('conflict', 'Replayed additional file part differs')
                    return self._public(job)
                if shutil.disk_usage(self.root).free < len(data) + RESERVE:
                    raise GameAssetError('disk_space', 'Insufficient space for an additional file part')
                if sum(len(file['parts']) for file in job['files']) >= MAX_PARTS:
                    raise GameAssetError('limit', 'Additional upload part limit exceeded; use 4 MiB chunks')
                stream.seek(offset)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            row['received'] += len(data)
            row['parts'].append({'offset': offset, 'size': len(data), 'sha256': sha256(data).hexdigest()})
            self._save(job)
            return self._public(job)

    def seal(self, actor, project, identity):
        with self.owner.lock:
            job = self._owned(actor, project, identity)
            if job['state'] in {'uploading', 'sealing'}:
                if any(row['received'] != row['size'] for row in job['files']):
                    raise GameAssetError('not_ready', 'Upload all additional file bytes before sealing')
                self.compatible(actor, project, job['files'])
                job['state'] = 'sealing'
                self._save(job)
                self._resume(job)
            elif job['state'] != 'sealed':
                raise GameAssetError('conflict', 'The additional file upload cannot be sealed')
            return self._public(job)

    def _resume(self, job):
        identity = job['upload_id']
        if (job['state'] == 'sealing' and identity not in self.running
                and not self.owner.runtime.closing.is_set()):
            self.running.add(identity)
            try:
                self.pool.submit(self._seal, identity)
            except BaseException:
                self.running.discard(identity)
                raise

    def _seal(self, identity):
        try:
            with self.owner.lock:
                job = self._load(identity)
            result = []
            for index, row in enumerate(job['files']):
                path = self._path(identity, index)
                with self.owner.lock:
                    if identity in self.cancelled:
                        raise GameAssetError('cancelled', 'Additional file sealing was cancelled')
                    if self.owner.runtime.closing.is_set():
                        raise GameAssetError('shutdown', 'Additional file sealing will resume after restart')
                    if not path.exists() and row['size'] == 0:
                        with path.open('xb') as stream:
                            stream.flush()
                            os.fsync(stream.fileno())
                    if path.stat().st_size != row['size']:
                        raise GameAssetError('upload_changed', 'Additional file size differs from its receipt')
                digest, size = sha256(), 0
                with open_readonly(path.parent, path.name) as stream:
                    for part in row['parts']:
                        with self.owner.lock:
                            if identity in self.cancelled:
                                raise GameAssetError('cancelled', 'Additional file sealing was cancelled')
                            if self.owner.runtime.closing.is_set():
                                raise GameAssetError('shutdown', 'Additional file sealing will resume after restart')
                        chunk = stream.read(part['size'])
                        if len(chunk) != part['size'] or sha256(chunk).hexdigest() != part['sha256']:
                            raise GameAssetError('upload_changed', 'Additional file differs from its committed part')
                        size += len(chunk)
                        if size > row['size']:
                            raise GameAssetError('upload_changed', 'Additional file exceeds its receipt')
                        digest.update(chunk)
                    if stream.read(1):
                        raise GameAssetError('upload_changed', 'Additional file exceeds its receipt')
                if size != row['size']:
                    raise GameAssetError('upload_changed', 'Additional file is incomplete')
                result.append(row | {'sha256': digest.hexdigest()})
            with self.owner.lock:
                current = self._owned(job['actor_id'], job['project_id'], identity)
                if current['state'] == 'sealing':
                    current['files'] = result
                    current['receipt_digest'] = self._receipt(current)
                    current.update(state='sealed', error=None)
                    self._save(current)
        except Exception as error:
            with self.owner.lock:
                current = self._load(identity)
                if current['state'] != 'cancelled' and not self.owner.runtime.closing.is_set():
                    code = getattr(error, 'code', 'unavailable')
                    current.update(state='failed', error={'code': code if type(code) is str and re.fullmatch(r'[a-z_]{1,50}', code)
                                                          else 'unavailable'})
                    self._save(current)
        finally:
            with self.owner.lock:
                self.running.discard(identity)
                self.cancelled.discard(identity)
                if self._load(identity)['state'] == 'cancelled':
                    self._clean(self._load(identity))

    def resolve(self, actor, project, identity, *, expected=None):
        with self.owner.lock:
            job = self._owned(actor, project, identity)
            if job['state'] != 'sealed':
                raise GameAssetError('not_ready', 'Seal the additional patch files before creating the release')
            if expected is not None and job['receipt_digest'] != expected:
                raise GameAssetError('upload_changed', 'Additional patch files differ from the frozen release')
            self.compatible(actor, project, job['files'])
            files = []
            for index, row in enumerate(job['files']):
                path = self._path(identity, index)
                if not path.is_file() or path.stat().st_size != row['size']:
                    raise GameAssetError('upload_changed', 'A sealed additional file is unavailable')
                files.append({key: row[key] for key in ('path', 'size', 'sha256')} | {'source': path})
            return job['receipt_digest'], files

    def _clean(self, job):
        for index in range(len(job['files'])):
            try:
                self._path(job['upload_id'], index).unlink(missing_ok=True)
            except OSError:
                self.owner.runtime.error_logger.error('game_patch_extra_cleanup_failed upload=%s', job['upload_id'])

    def cancel(self, actor, project, identity):
        with self.owner.lock:
            job = self._owned(actor, project, identity)
            for candidate in self.owner.root.iterdir():
                if candidate.is_dir() and _ID.fullmatch(candidate.name):
                    release = self.owner._load(candidate.name)
                    if release['state'] in {'preparing', 'cancelling'} and self.owner._intent(release).get('extra_upload_id') == identity:
                        raise GameAssetError('busy', 'A patch release still uses these additional files')
            job.update(state='cancelled', error=None)
            self.cancelled.add(identity)
            job.pop('receipt_digest', None)
            self._save(job)
            self._clean(job)
            if identity not in self.running:
                self.cancelled.discard(identity)
            return self._public(job)
