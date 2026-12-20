# SPDX-License-Identifier: GPL-3.0-only
"""Retain native voice-channel references in log entries, without inferring names."""

from dataclasses import replace
from hashlib import sha256
from . import scenes
from .summer_channels import SummerVoiceChannels
from .events_map import EVENTS


class SummerHistory(SummerVoiceChannels):
    format_id = "vn_innocent_grey:summer-history-voice-channels"

    def parse(self, raw, value):
        d = super().parse(raw, value)
        cs = d.state[0]
        targets = {dest for c in cs for _, dest in c.jumps}
        masked = False
        candidate = None
        links = {}
        for n, c in enumerate(cs):
            if c.start in targets:
                candidate = None
            if c.opcode == scenes.DIALOGUE:
                label = scenes.visible(raw, c)[0]
                if label.startswith(scenes.DISPLAY_NAME):
                    masked = not any(ch.isalnum() for ch in label[1:])
            if c.opcode == 39 and not masked:
                candidate = n
            elif candidate is not None and c.opcode == scenes.BACKLOG:
                signature = sha256(raw[cs[candidate].start : c.start]).hexdigest()
                slot = EVENTS.get((candidate, n, signature))
                if slot in range(1, 9):
                    links[f"cmd-{n:06d}"] = slot
                candidate = None
            elif c.opcode not in (14, 18, 19, 20, 84, 117):
                candidate = None
        return replace(
            d,
            format_id=self.format_id,
            units=tuple(
                replace(u, speaker=f"Voice channel {links[u.key]:02d}")
                if u.key in links and not u.speaker
                else u
                for u in d.units
            ),
        )
