"""Pure project context, provider request construction and line-response validation."""

import re
import unicodedata
from scriptneko.languages import (LanguagePair, DEFAULT_PROJECT_PROMPT,
                                 DEFAULT_TECHNICAL_PROMPT, render_prompt_languages,
                                 translation_contract)
from scriptneko.sdk import PluginError, TranslationRequest


def project_prompt(value, default_prompt):
    """Resolve only game/style instructions. The transport contract is separate."""
    mode = value["prompt_mode"]
    if mode == "custom":
        if not value["prompt"].strip():
            raise ValueError("Custom project instructions require a nonempty prompt")
        return value["prompt"]
    if mode != "default":
        raise ValueError("Unknown project prompt mode")
    return default_prompt or DEFAULT_PROJECT_PROMPT


def gender_map(value):
    candidates = {}
    for row in value["characters"]:
        for speaker in row["speakers"]:
            key = unicodedata.normalize("NFKC", speaker).strip().casefold()
            candidates.setdefault(key, []).append(row)
    # An ambiguous source label cannot silently choose somebody else's grammar.
    return {key: rows[0]["gender"] for key, rows in candidates.items()
            if len(rows) == 1 and rows[0]["gender"] in ("M", "F")}


def request_sources(user):
    """Bind the literal sent source segments by unit ID, never response order."""
    sources = {}
    for line in user.split('\n'):
        fields = line.split('::', 2)
        if len(fields) != 3 or fields[0] in sources:
            raise ValueError('Translation request contains invalid or duplicate row identities')
        sources[fields[0]] = fields[2]
    return sources


def freeze_dialogue_rows(batch, request, context):
    sources = request_sources(request.user)
    bindings = {}
    for character in context['characters']:
        for speaker in character['speakers']:
            key = unicodedata.normalize('NFKC', speaker).strip().casefold()
            bindings.setdefault(key, []).append(character)
    rows = []
    for uid, _gender, _text, speaker in batch:
        key = unicodedata.normalize('NFKC', speaker).strip().casefold() if speaker is not None else None
        matches = bindings.get(key, [])
        rows.append(dict(unit_id=str(uid), speaker=speaker,
                         character_name=(matches[0]['name'] or None) if len(matches) == 1 else None,
                         source=sources[str(uid)]))
    return rows


def context_references(value, source_text, speakers=()):
    """Canonical matching of terminology and unambiguous character references."""
    source_text = unicodedata.normalize("NFKC", source_text)
    def matches(text):
        text = unicodedata.normalize("NFKC", text).strip()
        if not text:
            return False
        # CJK names have no spaces/Latin word boundaries in normal dialogue.
        cjk = any("CJK" in unicodedata.name(char, "") or "HIRAGANA" in unicodedata.name(char, "")
                  or "KATAKANA" in unicodedata.name(char, "") for char in text)
        pattern = re.escape(text) if cjk else r"(?<!\w)" + re.escape(text) + r"(?!\w)"
        return bool(re.search(pattern, source_text, re.IGNORECASE))

    terms = [
        dict(term=row['term'],trans=row['trans'])
        for row in value["glossary"]
        if matches(row["term"])
    ]
    mentions = {}
    for row in value["characters"]:
        for name in [row["name"], *row["aliases"]]:
            key = unicodedata.normalize("NFKC", name).strip().casefold()
            if key:
                mentions.setdefault(key, set()).add(row["id"])
    selected_speakers = {unicodedata.normalize("NFKC", name or "").strip().casefold()
                         for name in speakers}
    bound = {}
    for row in value["characters"]:
        for name in row["speakers"]:
            key = unicodedata.normalize("NFKC", name).strip().casefold()
            bound.setdefault(key, set()).add(row["id"])
    speaking_ids = {next(iter(ids)) for key, ids in bound.items()
                    if key in selected_speakers and len(ids) == 1}
    chars = []
    for row in value["characters"]:
        speaker_match = row["id"] in speaking_ids
        mention_match = any(len(name.strip()) > 1 and matches(name)
                            and mentions.get(unicodedata.normalize("NFKC", name).strip().casefold()) == {row["id"]}
                            for name in [row["name"], *row["aliases"]])
        if speaker_match or mention_match:
            chars.append(dict(name=row['name'] or 'Narrator',gender=row['gender'],description=row['desc'][:2000]))
    return dict(glossary=terms,characters=chars,story_context=value['story_context'].strip())


def context_for_text(value, source_text, speakers=()):
    """One bounded context resolver for editor and file translation snapshots."""
    references=context_references(value,source_text,speakers)
    terms=[f"- {row['term']} -> {row['trans']}" for row in references['glossary']]
    chars=[f"- {row['name']}: Gender: {row['gender']}. {row['description']}" for row in references['characters']]
    context = []
    story = references['story_context']
    if story:
        context.append("PROJECT CONTEXT (For reference):\n" + story[:8000])
    if terms:
        context.append("GLOSSARY (Use these terms):\n" + "\n".join(terms))
    if chars:
        context.append("CHARACTER CONTEXT (For reference):\n" + "\n".join(chars)[:16000])
    return "\n\n" + "\n".join(context)[:32000] if context else ""


def build_request(
    batch,
    config,
    file_key,
    batch_id,
    snapshot,
    *,
    project_id,
    attempt=0,
    surface="translator",
    prompt_override=None,
    language_pair_override=None,
    actor_id=None,
):
    genders = gender_map(snapshot)
    lines = []
    for uid, gender, text, speaker in batch:
        if gender not in ("M", "F"):
            gender = genders.get(unicodedata.normalize("NFKC", speaker).strip().casefold(), "N") if speaker is not None else "N"
        context = {"M": "SPEAKER_MALE", "F": "SPEAKER_FEMALE"}.get(
            gender, "NEUTRAL_CONTEXT"
        )
        lines.append(f"{uid}::{context}::{text.replace(chr(10), ' ').strip()}")
    pair = LanguagePair.from_metadata(snapshot) if language_pair_override is None else language_pair_override
    if not isinstance(pair, LanguagePair):
        raise TypeError("Expected a validated translation language pair")
    context = context_for_text(snapshot, " ".join(row[2] for row in batch),
                               [row[3] for row in batch if row[3] is not None])
    general = (prompt_override if prompt_override is not None
               else project_prompt(snapshot, config.get("default_project_prompt", "")))
    technical = config.get("technical_prompt", DEFAULT_TECHNICAL_PROMPT)
    general = render_prompt_languages(general, pair)
    technical = render_prompt_languages(technical, pair)
    # Editable technical guidance and game instructions are separate. The final
    # host contract is generated for the actual language pair on every surface;
    # an arbitrary project prompt cannot remove it from the provider request.
    system = ("TECHNICAL INSTRUCTIONS:\n" + technical
              + "\n\nPROJECT INSTRUCTIONS:\n" + general + context
              + "\n\nHOST TRANSLATION CONTRACT:\n" + translation_contract(pair))
    request = TranslationRequest(
        system=system,
        user="\n".join(lines),
        project_id=project_id,
        file_key=file_key,
        batch_id=batch_id,
        surface=surface,
        timeout=float(config.get("TIMEOUT_SECONDS", 120)),
        attempt=attempt,
        source_locale=pair.source,
        target_locale=pair.target,
        actor_id=actor_id,
    )
    return request


def parse_response(text, batch):
    expected = {str(row[0]): row[0] for row in batch}
    translations = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        uid, sep, translated = line.partition("::")
        if not sep or uid != uid.strip() or uid not in expected or not translated.strip():
            raise PluginError("Provider returned a line outside the required translation format.", True)
        if translated.strip().startswith(('SPEAKER_MALE::', 'SPEAKER_FEMALE::', 'NEUTRAL_CONTEXT::')):
            raise PluginError("Provider included an input gender marker in translation output.", True)
        original_id = expected[uid]
        if original_id in translations:
            raise PluginError("Provider returned duplicate translation IDs.", True)
        translations[original_id] = translated.strip()
    if len(translations) != len(expected):
        raise PluginError(
            f"Provider returned {len(translations)}/{len(expected)} translations. Reduce batch size or retry.",
            True,
        )
    return translations
