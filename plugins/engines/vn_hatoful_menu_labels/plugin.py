# SPDX-License-Identifier: GPL-3.0-only
from .hatoful_menu_labels import HatofulMenuLabel


def setup(context):
    context.register_format(HatofulMenuLabel())
