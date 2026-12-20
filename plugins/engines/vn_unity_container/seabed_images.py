"""Public exact-edition SeaBed image facades; native storage requires loader closure.

SPDX-License-Identifier: GPL-3.0-only
"""
from .seabed_2019_texture import SeaBed2019RgbaImage, SeaBed2019PatchImage
from .seabed_recent_texture import SeaBed2021Image, SeaBed2022Image


class SeaBed2019PublicImage(SeaBed2019RgbaImage):
    codec_id = 'vn_unity_container:seabed-2019-2-12-lossless-rgba'
    variant = 'seabed-2019-2-12-lossless-rgba-v1'


class SeaBed2019PatchPublicImage(SeaBed2019PatchImage):
    codec_id = 'vn_unity_container:seabed-2019-2-14-lossless-rgba'
    variant = 'seabed-2019-2-14-lossless-rgba-v1'


class SeaBed2021PublicImage(SeaBed2021Image):
    codec_id = 'vn_unity_container:seabed-2021-1-7-lossless-rgba'
    variant = 'seabed-2021-1-7-lossless-rgba-v1'


class SeaBed2022PublicImage(SeaBed2022Image):
    codec_id = 'vn_unity_container:seabed-2022-1-20-lossless-rgba'
    variant = 'seabed-2022-1-20-lossless-rgba-v1'
