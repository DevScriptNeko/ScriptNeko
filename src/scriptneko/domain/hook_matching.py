"""Pure Luna matching: normalized source/target, bounded fuzzy shortlist and lookback.

The caller owns and serializes history; this module has no I/O or global cache.
"""
from collections import Counter
import re
import unicodedata

FUZZY_THRESHOLD = 0.82
LOOKBACK = 6
FUZZY_CANDIDATES = 240
QUERY_GRAMS = 10
GRAM_MAX = 32


def _ngrams(s: str):
    if not s:
        return ()
    if len(s) < 3:
        return (s,)
    grams = list(dict.fromkeys(s[i:i + 3] for i in range(len(s) - 2)))
    if len(grams) <= GRAM_MAX:
        return tuple(grams)
    step = (len(grams) - 1) / (GRAM_MAX - 1)
    return tuple(grams[round(i * step)] for i in range(GRAM_MAX))


def _index_keys(fs):
    norms = {n for n, _a in fs if n}
    asciis = {a for _n, a in fs if a}
    grams = set()
    lengths = set()
    for n in norms:
        grams.update(_ngrams(n))
        lengths.add(len(n))
    for a in asciis:
        grams.update(_ngrams(a))
        lengths.add(len(a))
    return norms, asciis, grams, lengths


def _map_add(mapping, key, idx):
    mapping.setdefault(key, set()).add(idx)


def _index_add(cache, idx, fs):
    norms, asciis, grams, lengths = _index_keys(fs)
    for n in norms:
        _map_add(cache['exact'], n, idx)
    for a in asciis:
        _map_add(cache['ascii'], a, idx)
    for g in grams:
        _map_add(cache['grams'], g, idx)
    for ln in lengths:
        _map_add(cache['lengths'], ln, idx)


def _normalize(s: str) -> str:
    if not s:
        return ''

    s = unicodedata.normalize('NFKC', s)

    # LunaTranslator potrafi wstawiać \x01 w miejsce znaków,
    # których hook/encoding nie potrafił przekazać.
    s = re.sub(r'[\x00-\x1f\x7f]', '', s)
    s = re.sub(r'\s+', '', s)
    return s.strip()


def _ascii(norm: str) -> str:
    if not norm:
        return ''
    s = norm.encode('ascii', 'ignore').decode('ascii')
    return re.sub(r'[\x00-\x1f\x7f]', '', s)


def _forms(pair):
    # Match BOTH source and target; Luna may see either language in a patched build.
    forms = []
    for t in (pair.get('source_text'), pair.get('target_text')):
        n = _normalize(t)
        if not n or any(n == f[0] for f in forms):
            continue
        forms.append((n, _ascii(n)))
    return forms


def _forms_match_hist(forms, h_norm, h_ascii):
    if h_ascii and any(a for _, a in forms):
        return any(a and a == h_ascii for _, a in forms)
    return any(n == h_norm for n, _ in forms)


def _similarity(a: str, b: str) -> float:
    """Original edit-distance score, now used only on a small shortlist."""
    if a == b:
        return 1.0
    la, lb = len(a), len(b)
    if not la or not lb:
        return 0.0
    if abs(la - lb) / max(la, lb) > 0.4:
        return 0.0
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        cur = [i] + [0] * lb
        ai = a[i - 1]
        for j in range(1, lb + 1):
            cost = 0 if ai == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
        prev = cur
    return 1 - prev[lb] / max(la, lb)


def _length_candidates(cache, qlens, selected, limit):
    # Nearest lengths first.  This is a bounded fallback for short/noisy strings.
    if len(selected) >= limit:
        return
    for qlen in qlens:
        max_delta = max(8, int(qlen * 0.67) + 3)
        for delta in range(max_delta + 1):
            lens = (qlen,) if delta == 0 else (qlen - delta, qlen + delta)
            for ln in lens:
                if ln <= 0:
                    continue
                for idx in cache['lengths'].get(ln, ()):
                    selected.add(idx)
                    if len(selected) >= limit:
                        return


def _fuzzy_candidates(cache, norm, norm_ascii, use_ascii):
    query_grams = set(_ngrams(norm))
    qlens = [len(norm)] if norm else []
    if use_ascii and norm_ascii:
        query_grams.update(_ngrams(norm_ascii))
        if len(norm_ascii) not in qlens:
            qlens.append(len(norm_ascii))

    postings = []
    for gram in query_grams:
        ids = cache['grams'].get(gram)
        if ids:
            postings.append((len(ids), ids))
    postings.sort(key=lambda x: x[0])

    counts = Counter()
    for _size, ids in postings[:QUERY_GRAMS]:
        counts.update(ids)

    selected = set()
    for idx, _hits in counts.most_common(FUZZY_CANDIDATES):
        selected.add(idx)

    if len(selected) < min(60, FUZZY_CANDIDATES):
        _length_candidates(cache, qlens, selected, FUZZY_CANDIDATES)

    return list(selected)[:FUZZY_CANDIDATES]


class HookIndex:
    def __init__(self, pairs):
        self.pairs = tuple(dict(pair) for pair in pairs)
        forms = [_forms(pair) for pair in self.pairs]
        self.cache = dict(pairs=self.pairs, forms=forms, exact={}, ascii={}, grams={}, lengths={})
        for index, item in enumerate(forms):
            _index_add(self.cache, index, item)

    def lookup(self, raw, state):
        if not raw.strip():
            return dict(success=True, result=raw, match='none')
        cache = self.cache
        pairs = cache['pairs']
        forms = cache['forms']

        norm = _normalize(raw)
        norm_ascii = _ascii(norm)
        use_ascii = bool(norm) and len(norm_ascii) >= max(4, int(0.6 * len(norm)))

        candidates = list(cache['exact'].get(norm, ()))
        best_sim = 1.0 if candidates else None

        if not candidates and use_ascii:
            candidates = list(cache['ascii'].get(norm_ascii, ()))
            if candidates:
                best_sim = 0.99

        if not candidates:
            # IMPORTANT: fuzzy scoring is no longer O(all project entries).
            # Trigram/length preselection limits the expensive edit-distance loop.
            scored = []
            for i in _fuzzy_candidates(cache, norm, norm_ascii, use_ascii):
                fs = forms[i]
                sim = 0.0
                for n, a in fs:
                    if norm and abs(len(n) - len(norm)) / max(len(n), len(norm)) <= 0.4:
                        sim = max(sim, _similarity(norm, n))
                    if use_ascii and a and abs(len(a) - len(norm_ascii)) / max(len(a), len(norm_ascii)) <= 0.4:
                        sim = max(sim, _similarity(norm_ascii, a))
                if sim >= FUZZY_THRESHOLD:
                    scored.append((i, sim))
            if scored:
                best_sim = max(s for _, s in scored)
                candidates = [i for i, s in scored if s >= best_sim - 0.05]

        if not candidates:
            return {'success': True, 'result': raw, 'match': 'none'}

        history = state['history']

        if len(candidates) == 1:
            winner = candidates[0]
        else:
            best_score, best_candidates = -1, []
            for c in candidates:
                score = 0
                fk = pairs[c]['file_key']
                for k in range(1, min(LOOKBACK, len(history)) + 1):
                    idx2 = c - k
                    if idx2 < 0 or pairs[idx2]['file_key'] != fk:
                        break
                    h_norm, h_ascii = history[-k]
                    if _forms_match_hist(forms[idx2], h_norm, h_ascii):
                        score += 1
                    else:
                        break
                if score > best_score:
                    best_score, best_candidates = score, [c]
                elif score == best_score:
                    best_candidates.append(c)
            if len(best_candidates) == 1:
                winner = best_candidates[0]
            else:
                best_candidates.sort(key=lambda c: (abs(c - state['last_idx']), c))
                winner = best_candidates[0]

        history.append((norm, norm_ascii if use_ascii else ''))
        if len(history) > LOOKBACK:
            history.pop(0)
        state['last_idx'] = winner

        match_kind = 'exact' if best_sim >= 0.999 else 'fuzzy'
        return {'success': True, 'result': pairs[winner]['target_text'],
                'match': match_kind, 'similarity': round(best_sim, 3)}
