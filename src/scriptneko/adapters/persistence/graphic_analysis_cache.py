"""Project-scoped immutable image analyses, using the caller's transaction.

The host creates/migrates tables and owns authorization. This repository never
opens a database, commits, or performs inference. Links use frozen source/revision
evidence so a response cannot accidentally label a newer original.
"""
from copy import deepcopy
import json
import math
import re

from scriptneko.domain.ai_team_protocol import _bounded_nesting, _unique_object
from scriptneko.domain.graphic_text_analysis import (
    MAX_RESPONSE_BYTES, validate_analysis_evidence, validate_normalized_analysis,
)
from scriptneko.sdk import PluginError
from scriptneko.services.edits import EditError

MAX_PROJECT_ROWS = 2000
MAX_TOTAL_ROWS = 20000


def _identity(value, size=32):
    if type(value) is not str or re.fullmatch('[a-f0-9]{'+str(size)+'}', value) is None:
        raise ValueError('Invalid analysis cache identity')


def _time(value):
    if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
        raise ValueError('Invalid analysis cache timestamp')


def _encode(value, maximum):
    raw = json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))
    if len(raw.encode('utf-8')) > maximum:
        raise ValueError('Analysis cache exceeds its content boundary')
    return raw


def _decode(raw, maximum):
    if type(raw) is not str or len(raw.encode('utf-8')) > maximum:
        raise ValueError('Invalid cached analysis content')
    _bounded_nesting(raw)
    return json.loads(raw, object_pairs_hook=_unique_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))


def _pair(result, evidence):
    normalized = validate_normalized_analysis(result)
    prepared = validate_analysis_evidence(evidence)
    if (normalized['width'] != prepared['width'] or normalized['height'] != prepared['height']
            or normalized['truncated'] != prepared['truncated']
            or abs(normalized['scope_coverage'] - prepared['scope_coverage']) > 1e-9):
        raise ValueError('Analysis cache result does not match its image evidence')
    for fragment in normalized['fragments']:
        x, y, width, height = fragment['box']
        if not any(tile['x'] <= x and tile['y'] <= y
                   and x+width <= tile['x']+tile['width'] and y+height <= tile['y']+tile['height']
                   for tile in prepared['tiles']):
            raise ValueError('Analysis cache fragment is outside supplied image tiles')
    return normalized, prepared


class GraphicAnalysisCacheRepository:
    def __init__(self, conn):
        self.conn = conn

    def get(self, pid, key, *, source_sha256=None):
        _identity(pid); _identity(key, 64)
        if source_sha256 is not None:
            _identity(source_sha256, 64)
        row = self.conn.execute('''SELECT cache_key,source_sha256,result,evidence,created_at
            FROM graphic_analysis_cache WHERE project_id=? AND cache_key=?''', (pid, key)).fetchone()
        if row is None or source_sha256 is not None and row['source_sha256'] != source_sha256:
            return None
        try:
            _identity(row['source_sha256'], 64); _time(row['created_at'])
            result, evidence = _pair(_decode(row['result'], MAX_RESPONSE_BYTES),
                                     _decode(row['evidence'], 16*1024))
            if evidence['original_sha256'] != row['source_sha256']:
                raise ValueError('Invalid source binding')
        except (ValueError, TypeError, UnicodeError, RecursionError, PluginError):
            raise EditError('invalid', 'Stored graphic analysis evidence is invalid') from None
        return dict(cache_key=key, source_sha256=row['source_sha256'], result=result,
                    evidence=evidence, created_at=row['created_at'])

    def put(self, pid, key, source_sha256, result, evidence, created_at):
        _identity(pid); _identity(key, 64); _identity(source_sha256, 64); _time(created_at)
        result, evidence = _pair(result, evidence)
        if evidence['original_sha256'] != source_sha256:
            raise ValueError('Analysis cache source does not match its image evidence')
        existing = self.get(pid, key)
        if existing is not None:
            if existing['source_sha256'] != source_sha256 or existing['evidence'] != evidence:
                raise EditError('conflict', 'Analysis cache identity has different image evidence')
            return existing  # The first completed valid analysis wins immutably.
        if (self.conn.execute('SELECT count(*) FROM graphic_analysis_cache WHERE project_id=?', (pid,)).fetchone()[0] >= MAX_PROJECT_ROWS
                or self.conn.execute('SELECT count(*) FROM graphic_analysis_cache').fetchone()[0] >= MAX_TOTAL_ROWS):
            raise EditError('capacity', 'Graphic analysis cache capacity reached')
        self.conn.execute('''INSERT INTO graphic_analysis_cache
            (project_id,cache_key,source_sha256,result,evidence,created_at) VALUES (?,?,?,?,?,?)''',
            (pid, key, source_sha256, _encode(result, MAX_RESPONSE_BYTES), _encode(evidence, 16*1024), created_at))
        return dict(cache_key=key, source_sha256=source_sha256, result=deepcopy(result),
                    evidence=deepcopy(evidence), created_at=created_at)

    def link_current(self, pid, gid, source_version_id, graphic_revision, key, created_at):
        """CAS-link a completed analysis to the still-current unpurged original."""
        for value in (pid, gid, source_version_id):
            _identity(value)
        _identity(key, 64); _time(created_at)
        if type(graphic_revision) is not int or graphic_revision < 0:
            raise ValueError('Invalid frozen graphic revision')
        row = self.get(pid, key)
        if row is None:
            raise EditError('not_found', 'Completed graphic analysis was not found')
        current = self.conn.execute('''SELECT v.sha256 FROM project_graphics g
            JOIN project_graphic_versions v ON v.project_id=g.project_id AND v.graphic_id=g.id AND v.id=g.current_source_version_id
            WHERE g.project_id=? AND g.id=? AND g.current_source_version_id=? AND g.revision=?
                AND g.purged=0 AND g.archived=0 AND v.kind='source' AND v.blob_id IS NOT NULL''',
            (pid, gid, source_version_id, graphic_revision)).fetchone()
        if current is None or current['sha256'] != row['source_sha256']:
            return False
        self.conn.execute('''INSERT INTO graphic_analysis_links
            (project_id,graphic_id,source_version_id,graphic_revision,cache_key,created_at) VALUES (?,?,?,?,?,?)
            ON CONFLICT(project_id,graphic_id) DO UPDATE SET source_version_id=excluded.source_version_id,
            graphic_revision=excluded.graphic_revision,cache_key=excluded.cache_key,created_at=excluded.created_at''',
            (pid, gid, source_version_id, graphic_revision, key, created_at))
        return True

    def current(self, pid, gid):
        _identity(pid); _identity(gid)
        row = self.conn.execute('''SELECT l.cache_key,v.sha256 FROM graphic_analysis_links l
            JOIN project_graphics g ON g.project_id=l.project_id AND g.id=l.graphic_id
            JOIN project_graphic_versions v ON v.project_id=g.project_id AND v.graphic_id=g.id AND v.id=g.current_source_version_id
            WHERE l.project_id=? AND l.graphic_id=? AND g.current_source_version_id=l.source_version_id
                AND g.purged=0 AND g.archived=0 AND v.blob_id IS NOT NULL''', (pid, gid)).fetchone()
        return self.get(pid, row['cache_key'], source_sha256=row['sha256']) if row else None
