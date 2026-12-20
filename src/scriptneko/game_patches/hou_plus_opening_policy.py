# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative policy for two exact Higurashi Hou+ opening MP4s."""

from . import nosleep_finale_avc_delta
from .errors import PatchError


FAMILY = 'profile_higurashi_hou_plus_compiled'
VERSION = '1.3.0'
FOLDER = 'scriptneko-hou-plus-opening'
MOVIE_DIR = 'HigurashiEp10_Data/StreamingAssets/Video/'
MOVIES = {
    'higurashi_hou.mp4': ('ja', 17857735,
        '38eb04ab474812945c8eef2c2d601e0c1d2056c677258fdac3da05b3a534b17b',
        (300, 401), (640, 360), 2838, ((1798340, 353447), (17756276, 101459))),
    'higurashi_hou_sub.mp4': ('en', 16260974,
        '85ed0b78325611f7d7b5f6383fbd73f99bbfdde0ed6751accfd6a443cae631c8',
        (401, 495), (640, 480), 2826, ((2072405, 402761), (16136197, 124777))),
}


def identity(locale):
    return f'{FAMILY}:{locale}-native-prepared-opening-v4', VERSION


def matches(profile, name, path):
    parts = name.removeprefix(MOVIE_DIR)
    return name == path == MOVIE_DIR + parts and parts in MOVIES and (
        profile['profile_id'], profile['version']) == identity(MOVIES[parts][0])


def encode(original, target, output, before, after, checkpoint, progress, *, name):
    _, size, original_sha, _, _, _, ranges = MOVIES[name.removeprefix(MOVIE_DIR)]
    if before != {'size': size, 'sha256': original_sha} or after['size'] != size:
        raise PatchError('invalid_outputs')
    return nosleep_finale_avc_delta.encode(original, target, output, size, ranges, checkpoint, progress)
