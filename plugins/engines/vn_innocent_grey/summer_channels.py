# SPDX-License-Identifier: GPL-3.0-only
"""A voice-channel number is audio provenance only, never an inferred name."""

from dataclasses import replace
from hashlib import sha256
from . import scenes
from .summer_channels_map import CUES


class SummerVoiceChannels(scenes.FlowersScript):
    format_id = "vn_innocent_grey:summer-voice-channels"

    def parse(self, raw, value):
        base = super().parse(raw, value)
        commands = base.state[0]
        targets = {dest for command in commands for _, dest in command.jumps}
        masked = False
        direct_unknown = set()
        for i, cmd in enumerate(commands):
            if cmd.opcode == scenes.DIALOGUE:
                text = scenes.visible(raw, cmd)[0]
                if text.startswith(scenes.DISPLAY_NAME):
                    masked = not any(c.isalnum() for c in text[1:])
                if masked:
                    direct_unknown.add(i)
        output = []
        for u in base.units:
            i = int(u.key.removeprefix("cmd-"))
            if i >= 3 and not u.speaker and i not in direct_unknown:
                before, marker, clip, msg = commands[i - 3 : i + 1]
                if (marker.opcode, clip.opcode, msg.opcode) == (12, 39, 0) and not {
                    marker.start,
                    clip.start,
                    msg.start,
                } & targets:
                    voice = raw[clip.literal : clip.end].partition(b"\0")[0]
                    slot = CUES.get((i, sha256(voice).hexdigest()))
                    if slot:
                        if before.opcode == 0 and scenes.visible(raw, before)[
                            0
                        ].startswith(scenes.DISPLAY_NAME):
                            scenes.fail(
                                "projection",
                                "Unexpected explicit label in place of an unlabelled voice event",
                            )
                        u = replace(u, speaker=f"Voice channel {slot:02d}")
            output.append(u)
        return replace(base, format_id=self.format_id, units=tuple(output))
