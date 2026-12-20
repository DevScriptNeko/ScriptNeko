"""Conservative character matching, independent of storage, sessions and runtime.

Indexes are built once and never updated in place. Every result is a copy.
Similarity measures source characters; it is not semantic confidence.
"""
from collections import Counter
from difflib import SequenceMatcher
import re
import unicodedata

_TM_MIN_SIMILARITY = 0.80  # conservative character similarity, NOT semantic confidence
_TM_FUZZY_CANDIDATES = 320       # expensive SequenceMatcher runs at most this many times
_TM_QUERY_GRAMS = 12             # use the rarest query trigrams first
_TM_GRAM_MAX = 48                # cap index keys per sentence to keep RAM bounded


def _tm_norm(s: str) -> str:
    # Preserve punctuation, tags and numbers: they can change dialogue meaning.
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFC', s).casefold()).strip()


def _tm_grams(s: str):
    """Deterministic, bounded set of character trigrams for cheap preselection."""
    if not s:
        return ()
    if len(s) < 3:
        return (s,)
    grams = list(dict.fromkeys(s[i:i + 3] for i in range(len(s) - 2)))
    if len(grams) <= _TM_GRAM_MAX:
        return tuple(grams)
    # Evenly sample long sentences instead of indexing hundreds of trigrams.
    step = (len(grams) - 1) / (_TM_GRAM_MAX - 1)
    return tuple(grams[round(i * step)] for i in range(_TM_GRAM_MAX))


def _tm_cache_add(cache, source_text: str, target_text: str, usage_count: int):
    norm = _tm_norm(source_text)
    idx = len(cache['entries'])
    item = {
        'source_text': source_text,
        'target_text': target_text,
        'usage_count': int(usage_count or 0),
        '_norm': norm,
    }
    cache['entries'].append(item)
    if norm:
        cache['exact'].setdefault(norm, []).append(idx)
        cache['lengths'].setdefault(len(norm), []).append(idx)
        for gram in _tm_grams(norm):
            cache['grams'].setdefault(gram, []).append(idx)
    return idx


def _tm_length_fallback(cache, qlen: int, selected: set, limit: int):
    """Fill candidates from nearest sentence lengths without scanning all rows."""
    if not cache['entries'] or len(selected) >= limit:
        return
    max_delta = max(10, int(qlen * 0.67) + 4)
    for delta in range(max_delta + 1):
        lengths = (qlen,) if delta == 0 else (qlen - delta, qlen + delta)
        for ln in lengths:
            if ln <= 0:
                continue
            for idx in cache['lengths'].get(ln, ()):
                selected.add(idx)
                if len(selected) >= limit:
                    return


class MemoryIndex:
    def __init__(self, rows):
        self._cache = dict(entries=[], exact={}, grams={}, lengths={})
        for row in rows:
            _tm_cache_add(self._cache, row['source_text'], row['target_text'], row['usage_count'])

    def suggest(self, source, limit=5):
        q = _tm_norm(source)
        if not q or limit <= 0:
            return []
        cache, qlen = self._cache, len(q)
        selected = set(cache['exact'].get(q, ()))
        normalized = [dict(cache['entries'][i]) for i in selected
                      if cache['entries'][i]['target_text'].strip()]
        if normalized:
            normalized.sort(key=lambda r: (-r['usage_count'], r['source_text']))
            return [{k: v for k, v in dict(r, similarity=1.0, match_type='normalized').items()
                     if not k.startswith('_')} for r in normalized[:limit]]
        # Short utterances are too ambiguous for character-based fuzzy matching.
        if len(q) < 5:
            return []
        counts = Counter()

        # Rarest trigrams are the most selective.  Ignore extremely common
        # trigrams when we already have enough better keys.
        postings = []
        for gram in _tm_grams(q):
            ids = cache['grams'].get(gram)
            if ids:
                postings.append((len(ids), ids))
        postings.sort(key=lambda x: x[0])

        for _size, ids in postings[:_TM_QUERY_GRAMS]:
            counts.update(ids)

        # More shared trigrams first; SequenceMatcher below remains the final judge.
        for idx, _hits in counts.most_common(_TM_FUZZY_CANDIDATES * 2):
            cand = cache['entries'][idx]['_norm']
            if not cand:
                continue
            if min(len(cand), qlen) / max(len(cand), qlen) < _TM_MIN_SIMILARITY:
                continue
            selected.add(idx)
            if len(selected) >= _TM_FUZZY_CANDIDATES:
                break

        # Short strings / unusual punctuation can have few useful trigrams.
        if len(selected) < min(80, _TM_FUZZY_CANDIDATES):
            _tm_length_fallback(cache, qlen, selected, _TM_FUZZY_CANDIDATES)

        candidates = [dict(cache['entries'][i]) for i in selected]

        # autojunk discards ordinary letters in long dialogue (>200 characters).
        sm = SequenceMatcher(autojunk=False)
        sm.set_seq2(q)
        scored = []
        for r in candidates:
            cand = r.pop('_norm', '')
            if not cand or not r['target_text'].strip():
                continue
            if min(len(cand), qlen) / max(len(cand), qlen) < _TM_MIN_SIMILARITY:
                continue
            sm.set_seq1(cand)
            if sm.real_quick_ratio() < _TM_MIN_SIMILARITY or sm.quick_ratio() < _TM_MIN_SIMILARITY:
                continue
            score = sm.ratio()
            if score >= _TM_MIN_SIMILARITY:
                r['similarity'] = round(score, 4)
                r['match_type'] = 'fuzzy'
                scored.append(r)

        scored.sort(key=lambda r: (-r['similarity'], -r['usage_count'], r['source_text']))
        return scored[:limit]


