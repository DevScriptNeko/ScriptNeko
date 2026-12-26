# SPDX-License-Identifier: GPL-3.0-only
"""Only offer a nearby OCR variant for manual review. Never edit the original."""


def similar(first, second):
    if not 8 <= len(first) == len(second) <= 512 or first == second:
        return False
    # Deliberately exclude all digits, punctuation, and added/removed words.
    # This is a prompt, never a new lookup key (even for Japanese lookalikes).
    changes = [(a, b) for a, b in zip(first, second, strict=True) if a != b]
    if len(changes) != 1:
        return False
    a, b = changes[0]
    return (a.isalpha() and b.isalpha()
            and any(a in pair and b in pair for pair in ('口ロ', '力カ', '夕タ', '二ニ', '工エ', '入人',
                                                        '土士', '未末', '日曰', '牛午', 'ソン', 'シツ', '駅択', 'Il', 'rn')))


def review_candidate(recording, index):
    if not recording or index < 0 or recording.translation(index):
        return None
    source = recording.source(index)
    if not 8 <= len(source) <= 512:
        return None
    match = None
    for other in range(max(0, len(recording)-256), len(recording)):
        if other != index and similar(source, recording.source(other)):
            if match is not None:
                return None
            match = other
    return match if match is not None and 0 < len(recording.translation(match)) <= 512 else None
