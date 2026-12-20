# SPDX-License-Identifier: GPL-3.0-only
"""Exact native options and flowchart captions for Birth ME Code."""

from .birth_navigation_prompts import BirthNavigationPrompts


class BirthChoiceCaptions(BirthNavigationPrompts):
    codec_id = 'vn_gamemaker_txtr:form-birth-vngen-choice-captions'
    native_variant = 'form-gamemaker17-birth-vngen-choice-captions-fixed-v1'
    _caption_ids = (
        1091, 1093, 1094, 1095, 1096, 1097, 1098, 1099, 1100, 1101,
        1102, 1103, 1104, 1105, 1106, 1107, 1108, 1109, 1110, 1111,
        1112, 1113, 1114, 1115, 1116, 1117, 1118, 1119, 1120, 1121,
        1122, 1123, 1124, 1125, 1126, 1127, 1128, 1129, 1130, 1131,
        1132, 1133, 1134, 1135, 1136, 1137, 1138, 1139, 1140, 1141,
        1142, 1143, 1144, 2992, 2994, 3176, 3178, 3282, 3284, 3286,
        3748, 3750, 3752, 4780, 4782, 4848, 4850, 4874, 4876, 4992,
        5381, 5383, 5385, 5434, 5436, 6054, 6106, 6108, 6110, 6159,
        6161, 6163, 6755, 6756, 6864, 6914, 6916, 6918, 6920, 6922,
        6924, 7462, 7877, 7879, 7881, 7918, 7920, 7922, 7924, 7961,
        7963, 7965, 7982, 7984, 7998, 8000, 8002, 8046, 8048, 8050,
        8068, 8070, 8072, 8085, 8087, 8089, 8091, 8526, 9115, 9117,
        9119, 9179, 9181, 9226, 9228, 9230, 9272, 9274, 9447, 9449,
        9451, 9499, 9501, 9575, 9868, 9870, 9872, 9874, 9876, 9878,
    )
    _draw_strings = tuple(sorted((*BirthNavigationPrompts._draw_strings, *_caption_ids)))
