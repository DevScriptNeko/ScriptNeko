# SPDX-License-Identifier: GPL-3.0-only
"""Compose the reviewed Edo English STORY and eight GAME stock writers."""

from . import edo_full_story_stock as story
from . import edo_game01_grouped_stock as game01
from . import edo_game45_grouped_stock as game45
from . import edo_game6_full_stock as game6
from . import edo_game6_story_stock as selected_story
from . import edo_game_final_stock as final_game


IDENTITY = ('profile_hakuoki_edo_blossoms:windows-733340-en-complete-stcm-story-and-game-galleries', '2.20.0')
GAMES = tuple(f'data/GAME{part:05d}.pac' for part in range(8))
GROUPS = (
    (GAMES[:2], game01, game01.IDENTITY),
    (GAMES[2:4], final_game, next(key for key, names in final_game.IDENTITIES.items() if names == GAMES[2:4])),
    (GAMES[4:6], game45, game45.IDENTITY),
    (GAMES[6:7], game6, game6.IDENTITY),
    (GAMES[7:], final_game, next(key for key, names in final_game.IDENTITIES.items() if names == GAMES[7:])),
)


def by_name(rows, expected):
    indexed = {row['name']: row for row in rows}
    story.require(len(rows) == len(indexed) and indexed.keys() == expected)
    return indexed


def selected(profile, plan, outputs, extras):
    if (profile.get('profile_id'), profile.get('version')) != IDENTITY:
        return None
    story.require(not extras)
    story_name = story.STORY
    names = {story_name, *GAMES}
    sources = by_name(profile['sources'], names)
    uploads = by_name(plan['files'], names)
    targets = by_name(outputs, names)
    story_profile = dict(profile_id=story.IDENTITY[0], version=story.IDENTITY[1], sources=[sources[story_name]])
    story.require(story.selected(story_profile, {'files': [uploads[story_name]]}, [targets[story_name]], ()))

    # Each older gallery selection also validates a one-script STORY contract.
    # Validate that legacy projection solely for admission of its GAME sources.
    narrow_story = sources[story_name] | {'rules': [
        sources[story_name]['rules'][0] | {'pattern': selected_story.STORY_LEAF},
    ]}
    allowed = {story_name: (story.package_write, ())}
    for parts, writer, identity in GROUPS:
        view = dict(profile_id=identity[0], version=identity[1],
                    sources=[narrow_story, *(sources[path] for path in parts)])
        group_plan = {'files': [uploads[path] for path in (story_name, *parts)]}
        group_outputs = [targets[path] for path in (story_name, *parts)]
        catalogue = writer.selected(view, group_plan, group_outputs, ())
        story.require(bool(catalogue))
        allowed.update({path: (writer.write, (catalogue,)) for path in parts})
    return allowed


def write(item, original, target, destination, allowed, checkpoint):
    path = item['name']
    story.require(path == item['path'] and path in allowed)
    writer, arguments = allowed[path]
    return writer(item, original, target, destination, *arguments, checkpoint)
