# SPDX-License-Identifier: GPL-3.0-only
"""Stock-relative ranges for the separately qualified Hou+ multi-GOP option."""
from dataclasses import dataclass

from . import nosleep_finale_avc_delta
from .errors import PatchError


FAMILY = 'profile_higurashi_hou_plus_compiled'
VERSION = '1.4.0'
EXTENDED_IDENTITIES = {'en': ('profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-en-menu-chapters-and-openings', '1.5.0'), 'ja': ('profile_higurashi_hou_plus_extended_menu:windows-steam-2491040-ja-menu-chapters-and-openings', '1.5.0')}
FOLDER = 'scriptneko-hou-plus-multi-opening'
MOVIE_DIR = 'HigurashiEp10_Data/StreamingAssets/Video/'


@dataclass(frozen=True,slots=True)
class Movie:
    locale: str
    size: int
    sha256: str
    groups: tuple[tuple[int,int],...]
    dimensions: tuple[int,int]
    video_samples: int
    ranges: tuple[tuple[int,int],...]


MOVIES = {
    'higurashi_hou.mp4': Movie('ja',17857735,
        '38eb04ab474812945c8eef2c2d601e0c1d2056c677258fdac3da05b3a534b17b',
        ((300,401),(495,536)),(640,360),2838,((1798340,353447),(2582350,399455),(17756276,101459))),
    'higurashi_hou_sub.mp4': Movie('en',16260974,
        '85ed0b78325611f7d7b5f6383fbd73f99bbfdde0ed6751accfd6a443cae631c8',
        ((401,495),(495,570),(1296,1389)),(640,480),2826,
        ((2072405,402761),(2476100,516720),(7041368,612533),(16136197,124777))),
}


def identity(locale):
    return f'{FAMILY}:{locale}-native-unity-menu-and-openings-v5',VERSION


def eligible(locale):
    return identity(locale), EXTENDED_IDENTITIES[locale]


def matches(profile,name,path):
    clip = name.removeprefix(MOVIE_DIR)
    return (name==path==MOVIE_DIR+clip and clip in MOVIES
            and (profile['profile_id'],profile['version']) in eligible(MOVIES[clip].locale))


def encode(original,target,output,before,after,checkpoint,progress,*,name):
    clip = name.removeprefix(MOVIE_DIR)
    movie = MOVIES.get(clip)
    if (movie is None or name!=MOVIE_DIR+clip or before!={'size':movie.size,'sha256':movie.sha256}
            or after['size']!=movie.size):
        raise PatchError('invalid_outputs')
    return nosleep_finale_avc_delta.encode(original,target,output,movie.size,movie.ranges,checkpoint,progress)
