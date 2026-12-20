"""Project language pairs and independent default translation instructions."""

from dataclasses import dataclass
import re


def is_project_metadata(filename):
    name = filename.lower()
    return name in {
        "prompt.txt",
        "prompt.txt.done",
        "glossary.csv",
        "characters.csv",
    } or name.startswith('.scriptneko-') or (name.startswith("glossary.") and name.endswith(".csv"))


def locale(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*", value
    ):
        raise ValueError("Locale must be a language tag such as en, de or ja-JP")
    parts = value.split("-")
    return "-".join(
        [
            parts[0].lower(),
            *(
                p.upper() if len(p) == 2 else p.title() if len(p) == 4 else p.lower()
                for p in parts[1:]
            ),
        ]
    )


@dataclass(frozen=True)
class LanguagePair:
    source: str = "en"
    target: str = "pl"

    def __post_init__(self):
        object.__setattr__(self, "source", locale(self.source))
        object.__setattr__(self, "target", locale(self.target))

    @classmethod
    def from_metadata(cls, metadata):
        return cls(
            metadata.get("source_locale", "en"),
            metadata.get("target_locale", "pl"),
        )

    @property
    def key(self):
        return f'{self.source}:{self.target}'


DEFAULT_PROJECT_PROMPT = (
    "You are a professional game localization translator.\n\n"
    "Translate from [source_language] to [target_language].\n\n"
    "Translate the supplied dialogue, narration, descriptions and interface text "
    "naturally and accurately. Preserve meaning, narrative intent, emotional intensity, "
    "humor, register and each speaker's distinctive voice.\n\n"
    "Follow the supplied story, setting, genre and audience context. Do not assume a "
    "particular game or impose an unrelated style. Use character descriptions and "
    "speaking styles to keep characterization consistent.\n\n"
    "Apply the supplied glossary consistently. Handle names and terminology according "
    "to the glossary and established project conventions; otherwise use a consistent, "
    "contextually appropriate rendering.\n\n"
    "Use fluent, idiomatic wording and grammar appropriate to the target language. "
    "Adapt idioms when needed while preserving their meaning. Reflect grammatical "
    "gender, relationships and formality only when supported by the source or "
    "supplied context.\n\n"
    "Do not invent facts, add explanations or omit content. Preserve ambiguity when "
    "the source is ambiguous."
)
DEFAULT_TECHNICAL_PROMPT = (
    "The source language is [source_language] and the target language is "
    "[target_language] for this ScriptNeko request.\n\n"
    "INPUT FORMAT\n"
    "Each row uses unique_row_index::GENDER_CONTEXT::text_to_translate.\n"
    "GENDER_CONTEXT is SPEAKER_MALE, SPEAKER_FEMALE or NEUTRAL_CONTEXT. "
    "Use these hints only to resolve grammatical gender where relevant; "
    "NEUTRAL_CONTEXT does not specify a gender.\n\n"
    "OUTPUT FORMAT\n"
    "Return only unique_row_index::translation, with exactly one output line per "
    "input row, in input order.\n"
    "Copy each row ID exactly. Never add, omit, duplicate, merge or split rows.\n"
    "Keep each translation on one output line. Never return gender markers, "
    "commentary, headings, markdown fences or additional lines.\n\n"
    "TEXT INTEGRITY\n"
    "Preserve all formatting tags, placeholders, escape sequences and control codes "
    "exactly, including their payloads and structural order. Do not translate or "
    "normalize them. Examples include <C1>, {fc(...)}, <I1531>, <P1> and <k>.\n"
    "When a sentence spans several rows, use adjacent rows for context while "
    "keeping each row's semantic portion attached to its original ID. Do not move "
    "content between rows merely to improve sentence flow.\n\n"
    "Before responding, verify that every input ID occurs exactly once and that "
    "the output contains only the required rows."
)


def render_prompt_languages(prompt: str, pair: LanguagePair) -> str:
    """Replace the two exact language tokens in instructions for a new request."""
    return (prompt.replace("[source_language]", pair.source)
            .replace("[target_language]", pair.target))


def translation_contract(pair):
    """Immutable host protocol, independent of all editable instructions."""
    return (
        f"Translate dialogue from {pair.source} to {pair.target}. "
        "Input lines use ID::GENDER_CONTEXT::TEXT. Return exactly one ID::TRANSLATION "
        "per input ID, without commentary or markdown. Do not translate IDs or include "
        "gender markers in output. Preserve every input ID exactly and do not add IDs. "
        "The required language pair and wire format override any conflicting project "
        "instruction or quoted reference context."
    )
