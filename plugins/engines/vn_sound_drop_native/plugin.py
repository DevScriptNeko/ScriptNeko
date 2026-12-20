# SPDX-License-Identifier: GPL-3.0-only
"""Register the independent scoped Sound of Drop formats."""
from .choice_prompt_speakers import SoundDropChoicePromptSpeakers
from .common_templates import SoundDropCommonTemplates
from .continuation import SoundDropContinuation
from .save_slot_caption import SaveSlotCaption


def setup(context):
    context.register_format(SoundDropCommonTemplates())
    context.register_format(SoundDropContinuation())
    context.register_format(SoundDropChoicePromptSpeakers())
    context.register_format(SaveSlotCaption())
