# SPDX-License-Identifier: GPL-3.0-only
"""Durable patch releases from authorized, frozen native exports.

This adapter never selects, opens or writes an installed game directory. The
host builder receives only immutable import originals and verified deliveries.
"""
from hashlib import sha256
from contextlib import contextmanager, nullcontext
from functools import partial
import json
import os
import re
from threading import Condition, RLock
from time import monotonic, time

from scriptneko.game_assets.contracts import GameAssetError, member_name
from scriptneko.paths import within
from scriptneko.services.projects import ProjectError
from .game_asset_projects import _atomic
from .game_asset_exports import _digest, _json, _snapshot_choice
from . import dal_segno_title_windows
from . import dal_segno_prepared
from scriptneko.game_patches import caffeine_camera_rpa_stock
from . import fureraba_prepared_credit
from .edo_logo_release import after as prepare_edo_logo_after
from .amnesia_prepared_release import after as prepare_amnesia_after
from .clockwork_logo_release import after as prepare_clockwork_logo_after
from .game_patch_native_files import admit_prepared_movies
from .will_caption_media import after as prepare_will_caption
from .prepared_kb2j import after as prepare_kb2j_after
from .steins_original_prepared_credits import after as prepare_steins_ar_after
from .steins_original_op2_credits import after as prepare_steins_op2_after
from .narcissu_prepared_mpeg import after as prepare_narcissu_final_i_after
from .rose2_prepared_openings import after as prepare_rose2_openings
from .musicus_ending_media import after as prepare_musicus_after
from .hou_plus_opening_media import after as prepare_hou_plus_opening_after
from .hou_plus_multi_opening_media import after as prepare_hou_plus_multi_opening_after
from .game_patch_cinderella_compact import prepare_cinderella_release
from .game_patch_flowers_opening import prepare_flowers_release
from .game_patch_if_found_hdr import prepare_if_found_hdr
from .game_patch_kindred_media import prepare_kindred_after_sona
from .game_patch_sekimeiya_media import prepare_sekimeiya_after
from .game_patch_ward_media import prepare as prepare_ward_movie_release
from .game_patch_seven_days_movie import prepare_seven_days_release
from .chrono_prepared_release import prepare_after as prepare_chrono_after
from .game_patch_dr2_movie import prepare_after as prepare_dr2_after
from .game_patch_starnova_media import prepare_starnova_release
from .game_patch_sound_drop_media import prepare_sound_drop_release
from .game_patch_milk_outside import prepare as prepare_milk_outside_release
from .game_patch_distant_english import prepare_before as prepare_distant_before
from .clockwork_wmv3_issuer import prepare_before as prepare_clockwork_wmv
from .game_patch_everlasting_opening import prepare as prepare_everlasting_opening
from .game_patch_spirit_hunter_ng_credit_slots import after_everlasting as prepare_spirit_hunter_ng_after
from .prepared_cube_release import after_everlasting as prepare_oxenfree_cubes_after
from .prepare_movies_release import after_everlasting as prepare_silver_movies_after
from .amrilato_webm_release import after_everlasting as prepare_amrilato_after
from .game_patch_iwaihime_asf import prepare as prepare_iwaihime_movies
from .game_patch_kunado_wmv import prepare_after as prepare_kunado_after
from . import kunado_ofl_release
from .game_patch_fault_two_media import prepare_fault_two_after
from .game_patch_fatal_en_opening import prepare_after as prepare_fatal_en_after
from .game_patch_fatal_base_movies import prepare_after as prepare_fatal_base_after
from .game_patch_tokyo_babel_mpeg import prepare as prepare_tokyo_movie_release
from .raging_loop_prepared_release import after as prepare_raging_loop_movie_after
from .tokyo_dark_old_webm import after as prepare_tokyo_dark_after
from .summer_rb_cinema import after as prepare_summer_rb_credits_after
from .trails_polish_font_release import after as prepare_trails_polish_font_after
from .game_patch_ciconia_media import prepare_after as prepare_ciconia_after
from .game_patch_ciconia_mpeg_batch import prepare_after as prepare_ciconia_v14_after
from .game_patch_tokyo_pe import prepare_after as prepare_tokyo_pe_release
from .game_patch_wee3_original_mpeg import prepare_after as prepare_wee3_original_after
from .game_patch_kanon_openings import prepare_kanon_opening_release
from .game_patch_if_found_cubes import prepare_all_cubes
from .game_patch_if_found_font import prepare_after as prepare_if_found_font
from .game_patch_flowers_summer import prepare_summer_release
from .game_patch_nosleep_hdr import prepare_nosleep_hdr
from .game_patch_nirvana_hdr import after as prepare_nirvana_hdr_after
from .game_patch_nirvana_lighting import after as prepare_nirvana_lighting
from .game_patch_nirvana_lighting_cohort import after as prepare_lighting_cohort
from .game_patch_nosleep_avc import prepare_nosleep_avc_release
from .trails_vp9_media import after as prepare_trails_vp9_after
from .loopers_opening_vp9 import prepare as prepare_loopers_openings
from .slay_cabin_final_picture import prepare as prepare_slay_cabin
from .game_patch_gahkthun_media import prepare as prepare_gahkthun_media
from .game_patch_future_radio_opening import prepare as prepare_future_radio_openings
from .psychedelica_ending_media import prepare as prepare_psychedelica_ending
from .game_patch_dacapo3r_movies import after as prepare_dacapo_after
from .game_patch_caffeine_media import after_nosleep as prepare_caffeine_after_nosleep
from .game_patch_root_letter_wmv import prepare_root_letter_release
from .game_patch_until_then_media import prepare_until_then_release
from .wee1_prepared_movies import after_until as prepare_wee1_after_until
from .wee2_prepared_movies import after_wee1 as prepare_wee2_after_wee1
from .seabed_ending_prepared import after as prepare_seabed_ending_after
from .ztd_opening_prepared import after as prepare_ztd_opening_after

from .game_patch_nightshade_author import prepare_after as prepare_nightshade_after

@contextmanager
def compose_gahkthun_context(existing, prepare, *args):
    _, profile, plan, _, originals, _, scratch, checkpoint = args[-8:]
    with existing(*args) as (outputs, extras):
        with prepare(profile, plan, outputs, originals, extras, scratch, checkpoint) as ready:
            yield ready


@contextmanager
def prepare_loopers_after_future(profile, plan, outputs, originals, extras, scratch, checkpoint):
    with prepare_future_radio_openings(profile, plan, outputs, originals, extras, scratch, checkpoint) as (older, remaining):
        with prepare_psychedelica_ending(profile, plan, older, originals, remaining, scratch, checkpoint) as (prepared, pending):
            with prepare_loopers_openings(profile, plan, prepared, originals, pending, scratch, checkpoint) as verified:
                yield verified


@contextmanager
def after_slay_cabin(runtime, previous, profile, plan, originals, scratch, checkpoint):
    with previous as (outputs, extras):
        with prepare_slay_cabin(runtime, profile, plan, outputs, originals, extras, scratch, checkpoint) as ready:
            yield ready


_ID = re.compile(r'[a-f0-9]{32}\Z')
_TERMINAL = frozenset(('ready', 'failed', 'cancelled'))
_METADATA_LIMIT = 4 * 1024**2
_CHUNK = 1024 * 1024


def _identity(value):
    if type(value) is not str or not _ID.fullmatch(value):
        raise GameAssetError('invalid', 'Canonical patch operation ID required')
    return value


def _file_hash(path, checkpoint=lambda: None):
    digest = sha256()
    with path.open('rb') as stream:
        while chunk := stream.read(_CHUNK):
            checkpoint()
            digest.update(chunk)
    return digest.hexdigest()


class GamePatchReleases:
    def __init__(self, runtime):
        self.runtime = runtime
        self.imports = runtime.game_asset_projects
        self.exports = runtime.game_asset_exports
        self.root = runtime.paths.root / 'game-patches'
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = RLock()
        self.changed = Condition(self.lock)
        self.pool = runtime.executor(1)
        self.running = set()
        self.cancel_requests = set()
        self.progress_clock = {}
        from .game_patch_files import GamePatchFiles
        self.files = GamePatchFiles(self)

    def _directory(self, identity):
        return within(self.root, _identity(identity))

    def _load(self, identity):
        with self.lock:
            path = within(self._directory(identity), 'job.json')
            if not path.is_file():
                raise GameAssetError('not_found', 'Patch release not found')
            with path.open('rb') as stream:
                raw = stream.read(_METADATA_LIMIT + 1)
            if len(raw) > _METADATA_LIMIT:
                raise GameAssetError('unavailable', 'Patch release metadata exceeds limit')
            try:
                value = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeError, RecursionError):
                raise GameAssetError('unavailable', 'Patch release metadata is unreadable') from None
        if (type(value) is not dict or value.get('operation_id') != identity
                or type(value.get('actor_id')) is not int or value['actor_id'] < 1
                or type(value.get('project_id')) is not str
                or value.get('state') not in _TERMINAL | {'preparing', 'cancelling'}
                or type(value.get('revision')) is not int
                or not (type(value.get('intent_digest')) is str
                        and re.fullmatch(r'[a-f0-9]{64}', value['intent_digest'])
                        or type(value.get('intent')) is dict)):
            raise GameAssetError('unavailable', 'Patch release metadata is invalid')
        return value

    def _intent(self, job):
        """Read immutable large branding only for replay or a builder start."""
        # Old local receipts remain readable. New operations always separate
        # the immutable document, so status/checkpoints never read its banner.
        if 'intent_digest' not in job:
            intent = job['intent']
        else:
            path = within(self._directory(job['operation_id']), 'intent.json')
            with path.open('rb') as stream:
                raw = stream.read(_METADATA_LIMIT + 1)
            if len(raw) > _METADATA_LIMIT:
                raise GameAssetError('lineage', 'Patch release intent exceeds limit')
            try:
                intent = json.loads(raw.decode('utf-8'))
            except (ValueError, UnicodeError, RecursionError):
                raise GameAssetError('lineage', 'Patch release intent is unreadable') from None
            if _digest(intent) != job['intent_digest']:
                raise GameAssetError('lineage', 'Patch release intent differs from its frozen receipt')
        if (type(intent) is not dict or set(intent) not in (
                {'export_id', 'branding'}, {'export_id', 'branding', 'extra_upload_id', 'extra_receipt_digest'})
                or intent['export_id'] != job['export_id'] or type(intent['branding']) is not dict):
            raise GameAssetError('lineage', 'Patch release intent is invalid')
        if 'extra_upload_id' in intent:
            _identity(intent['extra_upload_id'])
            if (type(intent['extra_receipt_digest']) is not str
                    or re.fullmatch(r'[a-f0-9]{64}', intent['extra_receipt_digest']) is None):
                raise GameAssetError('lineage', 'Additional patch file receipt is invalid')
        return intent

    def _save(self, job):
        with self.changed:
            job['revision'] = job.get('revision', 0) + 1
            job['updated_at'] = time()
            if len(json.dumps(job, ensure_ascii=False).encode('utf-8')) > _METADATA_LIMIT:
                raise GameAssetError('limit', 'Patch release metadata exceeds limit')
            _atomic(within(self._directory(job['operation_id']), 'job.json'), job)
            self.changed.notify_all()

    @staticmethod
    def _public(job):
        return {key: job[key] for key in ('operation_id', 'project_id', 'export_id',
                'state', 'revision', 'progress', 'created_at', 'updated_at', 'error', 'package')} | {
                    'can_cancel': job['state'] == 'preparing'}

    def _owned(self, actor, project, identity):
        self.imports.authorize(actor, project)
        job = self._load(identity)
        if job['actor_id'] != actor or job['project_id'] != project:
            raise GameAssetError('not_found', 'Patch release not found')
        return job

    def _context(self, actor, project, export_id, *, expected=None, checkpoint=lambda: None,
                 state_work=None, verify_outputs=True):
        """Recheck source binding and exact editor/graphics snapshot, not a stale ZIP."""
        checkpoint()
        export = self.exports._ready_job(actor, project, export_id)
        self.imports._guard(export)()
        (public, source_id, workspace, publication), plan = self.exports._source_and_plan(actor, project)
        if export['source_import_id'] != source_id or plan['source_import_id'] != source_id:
            raise GameAssetError('source_changed', 'Native export belongs to another source revision')
        snapshot = _json(within(self.imports._directory(export_id), 'snapshot.json'))
        include_images = _snapshot_choice(snapshot, export)
        manifest_hash = _digest(workspace.manifest)
        if (manifest_hash != snapshot['manifest_hash']
                or _digest(publication) != snapshot['publication_hash']):
            raise GameAssetError('source_changed', 'Native source changed after the export')
        with nullcontext(state_work) if state_work is not None else self.runtime.project_work() as work:
            state = self.exports._state(work, actor, project, source_id, publication,
                                        context=workspace.native_context, include_images=include_images)
        if _digest(state) != snapshot['witness']:
            raise GameAssetError('snapshot_changed', 'Prepare a new export after project changes')
        evidence = {'source_import_id': source_id, 'snapshot_hash': _digest(snapshot),
                    'plan_fingerprint': plan['fingerprint'], 'manifest_hash': manifest_hash}
        # Pin the ordered native delivery across admission, build and final
        # publication. Older queued releases predate this extra witness.
        if expected is None or 'outputs_hash' in expected:
            evidence['outputs_hash'] = _digest(export['outputs'])
        if expected is not None and evidence != expected:
            raise GameAssetError('source_changed', 'Patch inputs differ from their frozen release intent')
        originals = {}
        source_by_name = {item['name']: item for item in workspace.manifest['sources']}
        for item in plan['files']:
            checkpoint()
            source = source_by_name.get(item['name'])
            if source is None or (source['size'], source['sha256']) != (item['size'], item['sha256']):
                raise GameAssetError('source_changed', 'Patch original evidence differs from the application plan')
            path = within(workspace.root, source['original_path'])
            if not path.is_file():
                raise GameAssetError('source_missing', 'An immutable patch original stored by this project is missing')
            if path.stat().st_size != source['size']:
                raise GameAssetError('source_changed', 'An immutable patch original is unavailable')
            originals[item['name']] = path
        # Use the one checked receipt in its original order, then reauthorize
        # and re-read it after streaming. The worker guard still checks for
        # revocation, shutdown and cancellation during every large file.
        if (len(source_by_name) != len(export['outputs'])
                or set(source_by_name) != {item['name'] for item in export['outputs']}):
            raise GameAssetError('lineage', 'Native export does not cover its original source set')
        outputs = []
        for output in export['outputs']:
            checkpoint()
            name = member_name(output['name'])
            path = within(self.imports.root, export_id, 'delivery', name)
            if (not path.is_file() or path.stat().st_size != output['size']
                    or verify_outputs and _file_hash(path, checkpoint) != output['sha256']):
                raise GameAssetError('output_changed', 'Native delivery differs from its export receipt')
            outputs.append(output | {'path': path})
        if self.exports._ready_job(actor, project, export_id) != export:
            raise GameAssetError('output_changed', 'Native export receipt changed')
        return evidence, plan, outputs, originals, workspace.manifest['profile'], public.get('target_locale', '')

    def prepare(self, actor, project, body):
        self.imports.authorize(actor, project)
        if type(body) is not dict or set(body) not in (
                {'operation_id', 'export_id', 'branding'},
                {'operation_id', 'export_id', 'branding', 'extra_upload_id'}):
            raise GameAssetError('invalid', 'Supply operation_id, export_id and patch branding')
        identity, export_id = _identity(body['operation_id']), _identity(body['export_id'])
        from scriptneko.game_patches.builder import normalize_branding
        branding = normalize_branding(body['branding'])
        intent = {'export_id': export_id, 'branding': branding}
        extra_id = _identity(body['extra_upload_id']) if 'extra_upload_id' in body else None
        with self.lock:
            directory = self._directory(identity)
            if directory.exists():
                job = self._owned(actor, project, identity)
                frozen = self._intent(job)
                if extra_id is not None:
                    intent.update(extra_upload_id=extra_id, extra_receipt_digest=frozen.get('extra_receipt_digest'))
                if frozen != intent:
                    raise GameAssetError('conflict', 'Operation ID already freezes another patch release')
                self._resume(job)
                return self._public(self._load(identity))
            if self.runtime.closing.is_set():
                raise GameAssetError('unavailable', 'Application is stopping')
            # A durable orphan keeps its admission slot across restart. It is
            # resumed by its owner through status, never silently superseded.
            for candidate in self.root.iterdir():
                if candidate.is_dir() and _ID.fullmatch(candidate.name):
                    if self._load(candidate.name)['state'] not in _TERMINAL:
                        raise GameAssetError('busy', 'Another patch release is being prepared')
            # Admission is bounded metadata work. Multi-gigabyte archive hashes
            # run in the one owned worker, so the create request stays quick.
            context = self._context(actor, project, export_id, verify_outputs=False)
            evidence = context[0]
            if extra_id is not None:
                receipt, extras = self.files.resolve(actor, project, extra_id)
                if sum(row['size'] for row in context[2]) + sum(row['size'] for row in extras) > 16 * 1024**3:
                    raise GameAssetError('limit', 'Native and additional patch outputs exceed 16 GiB')
                intent.update(extra_upload_id=extra_id, extra_receipt_digest=receipt)
            is_nosleep_font = (context[4].get('profile_id'), context[4].get('version')) in (('profile_nosleep_native_assets:en-native-polish-font-catalogue-v11', '1.11.0'), ('profile_nosleep_native_assets:en-native-polish-font-catalogue-v12', '1.12.0'))
            font_uploads = extras if extra_id is not None else []
            if is_nosleep_font or any(row['path'].partition('/')[0].casefold() == 'scriptneko-nosleep-fonts'
                                      for row in font_uploads):
                from scriptneko.game_patches.nosleep_font_project_release import admit
                admit(context[1], context[2], context[4], context[5], font_uploads)
            from scriptneko.game_patches.exf1_polish_release import admit as admit_polish_exf1
            admit_polish_exf1(context[1], context[2], context[4], context[5], font_uploads)
            directory.mkdir()
            _atomic(within(directory, 'intent.json'), intent)
            now = time()
            job = {'operation_id': identity, 'actor_id': actor, 'project_id': project,
                   'export_id': export_id, 'intent_digest': _digest(intent), 'source_evidence': evidence,
                   'state': 'preparing', 'revision': 0,
                   'progress': {'phase': 'prepare', 'done': 0, 'total': 1},
                   'created_at': now, 'updated_at': now, 'error': None, 'package': None}
            self._save(job)
            self._resume(job)
            return self._public(job)

    def _resume(self, job):
        identity = job['operation_id']
        if job['state'] == 'cancelling' and identity not in self.running:
            job.update(state='cancelled', error=None)
            self._save(job)
            self._clean_partial(identity)
        elif (job['state'] == 'preparing' and identity not in self.running
              and not self.running and not self.runtime.closing.is_set()):
            self.running.add(identity)
            try:
                self.pool.submit(self._run, identity)
            except BaseException:
                self.running.discard(identity)
                raise

    def _clean_partial(self, identity):
        # These fixed files belong only to this release; never traverse or
        # recursively delete a user-provided directory while recovering.
        for name in ('patch.pending.zip', 'patch.zip'):
            path = within(self._directory(identity), name)
            if path.exists():
                try:
                    path.unlink()
                except OSError:
                    self.runtime.error_logger.error('game_patch_release_cleanup_failed operation=%s', identity)

    def _checkpoint(self, job, *_args, **_kwargs):
        if self.runtime.closing.is_set():
            raise GameAssetError('shutdown', 'Patch preparation will resume after restart')
        current = self._owned(job['actor_id'], job['project_id'], job['operation_id'])
        if current['state'] in ('cancelling', 'cancelled'):
            raise GameAssetError('cancelled', 'Patch preparation was cancelled')

    def _guard(self, job):
        # The builder checks every byte chunk. Do not reread a multi-megabyte
        # banner receipt or open SQLite for every chunk of a16GiB archive.
        last = [0.0]
        def check(*_args, **_kwargs):
            if self.runtime.closing.is_set():
                raise GameAssetError('shutdown', 'Patch preparation will resume after restart')
            with self.lock:
                if job['operation_id'] in self.cancel_requests:
                    raise GameAssetError('cancelled', 'Patch preparation was cancelled')
            if monotonic() - last[0] >= .25:
                self._checkpoint(job)
                last[0] = monotonic()
        return check

    def _progress(self, job, *args, **values):
        if args and type(args[0]) is dict:
            values = args[0] | values
        elif args:
            values = {'phase': args[0]} | values
            if len(args) > 1:
                values['done'] = args[1]
            if len(args) > 2:
                values['total'] = args[2]
        phase = values.get('phase', 'prepare')
        # Builder metadata and file paths are deliberately excluded from HTTP.
        phase = phase if type(phase) is str and re.fullmatch(r'[a-z_]{1,40}', phase) else 'prepare'
        done, total = values.get('done', 0), values.get('total', 1)
        if type(done) is not int or done < 0:
            done = 0
        if type(total) is not int or total < 1:
            total = max(1, done)
        progress = {'phase': phase, 'done': min(done, total), 'total': total}
        with self.lock:
            if self.runtime.closing.is_set():
                raise GameAssetError('shutdown', 'Patch preparation will resume after restart')
            identity, now = job['operation_id'], monotonic()
            if identity in self.cancel_requests:
                raise GameAssetError('cancelled', 'Patch preparation was cancelled')
            previous = self.progress_clock.get(identity)
            if previous is not None:
                prior, stamp = previous
                if (progress == prior or phase == prior['phase']
                        and progress['done'] < total and now - stamp < .25):
                    return
            self._checkpoint(job)
            current = self._load(job['operation_id'])
            if current['state'] != 'preparing':
                raise GameAssetError('cancelled', 'Patch preparation was cancelled')
            current['progress'] = progress
            self._save(current)
            self.progress_clock[identity] = (progress, now)

    def _run(self, identity):
        from .highway_boot_issuer import prepare_before as prepare_highway_boot
        destination = within(self._directory(identity), 'patch.zip')
        staging = within(self._directory(identity), 'patch.pending.zip')
        try:
            job = self._load(identity)
            intent = self._intent(job)
            check = self._guard(job)
            _, plan, outputs, originals, profile, locale = self._context(
                job['actor_id'], job['project_id'], job['export_id'],
                expected=job['source_evidence'], checkpoint=check)
            for item in plan['files']:
                if _file_hash(originals[item['name']], check) != item['sha256']:
                    raise GameAssetError('source_changed', 'Immutable patch original checksum differs')
            from scriptneko.game_patches.builder import create_package
            extra_arguments = {}
            from scriptneko.game_patches.oxenfree_map_stock_resource import selected as selected_oxenfree_map
            if selected_oxenfree_map(profile):
                if 'extra_upload_id' in intent:
                    raise GameAssetError('invalid_outputs', 'The OXENFREE Map companion accepts authored text only.')
                extra_arguments['oxenfree_map_provider'] = self.runtime.plugins
            from scriptneko.game_patches.rei_fixed_ui_issuer import selected as selected_rei_ui
            if selected_rei_ui(profile) is not None:
                extra_arguments['rei_ui_formats'] = self.runtime.templates.registry
            from scriptneko.game_patches.fixed_gyu_patch import selected as selected_fixed_gyu
            if selected_fixed_gyu(profile) is not None:
                extra_arguments['fixed_gyu_registry'] = self.runtime.game_assets
            if (profile.get('profile_id'), profile.get('version')) == ('profile_exhibit_wh_clear:windows-steam-632710-ui-en-v1', '1.0.0'):
                extra_arguments['exhibit_ui_formats'] = self.runtime.templates.registry
            from scriptneko.game_patches.shell_clear_pf6_delta import selected as selected_shell_pf6
            if selected_shell_pf6(profile) is not None:
                if 'extra_upload_id' in intent:
                    raise GameAssetError('invalid_outputs', 'The qualified PF6 patch accepts one archive and no extras.')
                extra_arguments['shell_pf6_registry'] = self.runtime.game_assets
            from scriptneko.game_patches.lunaria_shell_delta import selected as selected_lunaria_shell
            if selected_lunaria_shell(profile):
                if 'extra_upload_id' in intent:
                    raise GameAssetError('invalid_outputs', 'The LUNARiA shell patch accepts one executable and no extras.')
                extra_arguments['lunaria_shell_registry'] = self.runtime.game_assets
            if 'extra_upload_id' in intent:
                _, extras = self.files.resolve(job['actor_id'], job['project_id'], intent['extra_upload_id'],
                                              expected=intent['extra_receipt_digest'])
                if sum(row['size'] for row in outputs) + sum(row['size'] for row in extras) > 16 * 1024**3:
                    raise GameAssetError('limit', 'Native and additional patch outputs exceed 16 GiB')
                from scriptneko.game_patches.oxenfree_reflection_resource import selected as reflection_profile
                if reflection_profile(profile):
                    extra_arguments['oxenfree_reflections'] = extras
                else:
                    extra_arguments['extras'] = admit_prepared_movies(
                        self.runtime, plan, outputs, originals, extras, check, profile=profile)
            # Interrupted output is never adopted. Only these exact job-owned
            # files are replaced, after the frozen source witnesses are checked.
            if staging.exists():
                staging.unlink()
            with (
                prepare_highway_boot(partial(prepare_wee2_after_wee1, profile,
                    partial(prepare_wee1_after_until, profile, prepare_until_then_release)),
                    self.runtime, profile, plan, outputs, originals,
                    extra_arguments.get('extras', []), staging.parent, check) as (merged, pending_extras),
                prepare_cinderella_release(self.runtime, plan, merged, originals, pending_extras,
                    staging.parent, check, profile=profile) as (compact_outputs, pending_movies),
                prepare_flowers_release(self.runtime, profile, plan, compact_outputs, originals, pending_movies,
                    staging.parent, check) as (flowers_outputs, after_flowers),
                prepare_summer_release(self.runtime, profile, plan, flowers_outputs, originals, after_flowers,
                    staging.parent, check) as (summer_outputs, after_summer),
                prepare_lighting_cohort(partial(prepare_nirvana_lighting, partial(prepare_nirvana_hdr_after, prepare_nosleep_hdr)), self.runtime, profile, plan, summer_outputs, originals, after_summer,
                    staging.parent, check) as (hdr_outputs, after_hdr),
                prepare_root_letter_release(plan, hdr_outputs, originals, after_hdr,
                    staging.parent, check) as (root_outputs, after_root),
                prepare_caffeine_after_nosleep(prepare_nosleep_avc_release, self.runtime, profile, plan,
                    root_outputs, originals, after_root,
                    staging.parent, check) as (before_iffound, before_iffound_extras),
                prepare_if_found_hdr(self.runtime, profile, plan, before_iffound, before_iffound_extras,
                    staging.parent, check) as (before_iffound_cubes, before_cubes_extras),
                prepare_if_found_font(prepare_all_cubes(self.runtime, profile, plan, before_iffound_cubes,
                    before_cubes_extras, staging.parent, check), self.runtime, profile, locale, plan,
                    originals, staging.parent, check) as (cubes_outputs, after_cubes),
                prepare_kanon_opening_release(profile, plan, cubes_outputs, originals, after_cubes,
                    staging.parent, check) as (before_sona, before_sona_extras),
                prepare_sekimeiya_after(prepare_kindred_after_sona, self.runtime, profile, plan, before_sona, originals,
                    before_sona_extras, staging.parent, check) as (before_tokyo, before_tokyo_extras),
                prepare_raging_loop_movie_after(prepare_tokyo_dark_after(prepare_tokyo_movie_release(profile, plan, before_tokyo, originals,
                    before_tokyo_extras, staging.parent, check), profile, plan, originals, staging.parent,
                    check),
                    profile, plan, originals, staging.parent, check) as (before_sound_drop, before_sound_drop_extras),
                prepare_sound_drop_release(self.runtime, profile, plan, before_sound_drop, originals,
                    before_sound_drop_extras, staging.parent, check) as (before_starnova, before_starnova_extras),
                prepare_starnova_release(self.runtime, profile, plan, before_starnova, originals,
                    before_starnova_extras, staging.parent, check) as (ward_inputs, ward_extras),
                prepare_ward_movie_release(self.runtime, profile, plan, ward_inputs, originals,
                    ward_extras, staging.parent, check) as (before_seven_days, before_seven_days_extras),
                prepare_seven_days_release(self.runtime, profile, plan, before_seven_days, originals,
                    before_seven_days_extras, staging.parent, check) as (milk_inputs, milk_extras),
                prepare_clockwork_wmv(partial(prepare_distant_before, prepare_milk_outside_release),
                    self.runtime, profile, plan, milk_inputs, originals,
                    milk_extras, staging.parent, check) as (everlasting_outputs, everlasting_extras),
                prepare_silver_movies_after(
                    partial(prepare_amrilato_after, partial(prepare_spirit_hunter_ng_after, prepare_everlasting_opening), self.runtime),
                    self.runtime, profile, plan,
                    everlasting_outputs, originals, everlasting_extras,
                    staging.parent, check) as (iwaihime_outputs, iwaihime_extras),
                fureraba_prepared_credit.after(
                prepare_trails_polish_font_after(prepare_clockwork_logo_after(prepare_amnesia_after(prepare_edo_logo_after(prepare_ztd_opening_after(prepare_seabed_ending_after(prepare_rose2_openings(prepare_narcissu_final_i_after(prepare_steins_op2_after(prepare_steins_ar_after(after_slay_cabin(self.runtime, prepare_kb2j_after(prepare_hou_plus_multi_opening_after(prepare_summer_rb_credits_after(prepare_will_caption(prepare_musicus_after(prepare_hou_plus_opening_after(prepare_chrono_after(partial(prepare_trails_vp9_after, compose_gahkthun_context,
                    partial(compose_gahkthun_context, prepare_ciconia_v14_after, prepare_gahkthun_media),
                    partial(prepare_dacapo_after, prepare_loopers_after_future),
                    partial(prepare_dr2_after,partial(prepare_ciconia_after,prepare_kunado_after)),
                    lambda runtime, *args: prepare_wee3_original_after(prepare_nightshade_after, partial(prepare_tokyo_pe_release, prepare_fatal_base_after), runtime, prepare_fatal_en_after, prepare_fault_two_after, partial(prepare_oxenfree_cubes_after, prepare_iwaihime_movies, self.runtime), *args)),
                    self.runtime, profile, plan, iwaihime_outputs, originals, iwaihime_extras, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile=profile, plan=plan, originals=originals, scratch=staging.parent, check=check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    self.runtime, profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    profile, plan, originals, staging.parent, check),
                    self.runtime, profile, plan, originals, staging.parent, check) as (final_outputs, remaining),
            ):
                dal_mpeg_handler = dal_segno_title_windows if dal_segno_title_windows.matches(profile) else dal_segno_prepared
                final_outputs, remaining = dal_mpeg_handler.admit(plan, final_outputs, originals,
                    remaining, profile, staging.parent, check)
                final_outputs, remaining, kunado_notice = kunado_ofl_release.prepare(
                    profile, locale, plan, final_outputs, originals, remaining, check)
                if kunado_notice is not None:
                    extra_arguments['kunado_ofl_notice'] = kunado_notice
                if 'extras' in extra_arguments:
                    extra_arguments['extras'] = remaining
                final_outputs = caffeine_camera_rpa_stock.prepare(self.runtime, profile, plan,
                    final_outputs, originals, check)
                result = create_package(staging, plan=plan, outputs=final_outputs, originals=originals,
                    profile=profile, locale=locale, branding=intent['branding'],
                    **extra_arguments,
                    checkpoint=check, on_progress=lambda *args, **kw: self._progress(job, *args, **kw))
            check()
            if (type(result) is not dict or not staging.is_file()
                    or type(result.get('size')) is not int or staging.stat().st_size != result['size']
                    or result['size'] < 1
                    or type(result.get('sha256')) is not str
                    or re.fullmatch(r'[a-f0-9]{64}', result['sha256']) is None
                    or type(result.get('changed_files')) is not int or result['changed_files'] < 1
                    or type(result.get('payload_size')) is not int or result['payload_size'] < 0
                    or type(result.get('runtime_version')) is not str
                    or not 1 <= len(result['runtime_version']) <= 40
                    or _file_hash(staging, check) != result.get('sha256')):
                raise GameAssetError('output_changed', 'Patch package failed final checksum verification')
            package = {key: result[key] for key in ('size', 'sha256', 'changed_files', 'payload_size', 'runtime_version')}
            slug = lambda text, fallback: re.sub(r'[^a-zA-Z0-9._-]+', '-', text).strip('.-')[:80] or fallback
            branding = intent['branding']
            package['filename'] = (slug(branding['title'], 'patch') + '_scriptneko_patch_'
                                   + slug(branding['version'], '1.0') + '.zip')
            # Freeze the final DB witness through the publication decision.
            # Large byte verification is already complete outside this writer.
            with self.runtime.project_work(write=True) as work:
                self._context(job['actor_id'], job['project_id'], job['export_id'],
                              expected=job['source_evidence'], checkpoint=check,
                              state_work=work, verify_outputs=False)
                with self.lock:
                    check()
                    current = self._load(identity)
                    if current['state'] != 'preparing':
                        raise GameAssetError('cancelled', 'Patch preparation was cancelled')
                    os.replace(staging, destination)
                    current.update(state='ready', package=package, error=None,
                                   progress={'phase': 'complete', 'done': 1, 'total': 1})
                    self._save(current)
                    work.commit()
        except Exception as error:
            with self.lock:
                current = self._load(identity)
                if current['state'] in ('cancelling', 'cancelled'):
                    current.update(state='cancelled', error=None)
                elif self.runtime.closing.is_set():
                    # Leave frozen work resumable after orderly shutdown.
                    current.update(state='preparing', error=None)
                else:
                    from .native_failure_details import capture_failure
                    details = capture_failure(self.runtime, error)
                    code = details['code']
                    current.update(state='failed', error={'code': code,
                        'message': details['message'], 'details': details})
                    self.runtime.error_logger.error('game_patch_release_failed operation=%s code=%s', identity, code)
                self._save(current)
        finally:
            # No partial ZIP is downloadable or retained after cancellation.
            if staging.exists():
                try:
                    staging.unlink()
                except OSError:
                    self.runtime.error_logger.error('game_patch_release_staging_cleanup_failed operation=%s', identity)
            with self.changed:
                current = self._load(identity)
                if current['state'] in ('failed', 'cancelled'):
                    self._clean_partial(identity)
                self.running.discard(identity)
                self.cancel_requests.discard(identity)
                self.progress_clock.pop(identity, None)
                self.changed.notify_all()

    def status(self, actor, project, identity):
        with self.lock:
            job = self._owned(actor, project, identity)
            self._resume(job)
            return self._public(self._load(identity))

    def diagnostics(self, actor, project, identity):
        """Read failure evidence without resuming interrupted preparation."""
        from .native_failure_details import project_failure
        with self.lock:
            return project_failure(self.runtime, self._owned(actor, project, identity), identity, project)

    def cancel(self, actor, project, identity):
        with self.lock:
            job = self._owned(actor, project, identity)
            if job['state'] == 'preparing':
                job.update(state='cancelling', error=None)
                self._save(job)
            if job['state'] in ('cancelling', 'cancelled'):
                self.cancel_requests.add(identity)
            self._resume(job)
            return self._public(self._load(identity))

    def download(self, actor, project, identity):
        job = self._owned(actor, project, identity)
        if job['state'] != 'ready' or type(job.get('package')) is not dict:
            raise GameAssetError('not_ready', 'Patch package is not ready')
        path = within(self._directory(identity), 'patch.zip')
        evidence = job['package']
        if (not path.is_file() or path.stat().st_size != evidence['size']
                or _file_hash(path) != evidence['sha256']):
            raise GameAssetError('output_changed', 'Patch package differs from its release receipt')
        self._owned(actor, project, identity)
        return path, dict(evidence)

    def events(self, actor, project, identity):
        revision = -1
        while not self.runtime.closing.is_set():
            try:
                value = self.status(actor, project, identity)
                if value['revision'] != revision:
                    revision = value['revision']
                    yield 'event: progress\ndata: ' + json.dumps(value, ensure_ascii=False) + '\n\n'
                if value['state'] in _TERMINAL:
                    return
                with self.changed:
                    if self._load(identity)['revision'] != revision:
                        continue
                    self.changed.wait(timeout=15)
            except (GameAssetError, ProjectError) as error:
                if error.code not in ('unauthenticated', 'forbidden', 'not_found'):
                    raise
                yield 'event: revoked\ndata: ' + json.dumps({'code': error.code}) + '\n\n'
                return
            yield ': heartbeat\n\n'
