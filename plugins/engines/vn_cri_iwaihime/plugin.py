# SPDX-License-Identifier: GPL-3.0-only
"""Registration for the pinned Iwaihime file layout."""

from scriptneko.sdk import SingleFileArchiveCodec

from .cpk import IwaihimeCpk
from .dialogue import IwaihimeMessageTable
from .scenario_package import IwaihimeScenario
from .texture import IwaihimeImage
from .system_cpk import IwaihimeSystemCpk

from .system_type1 import IwaihimeExplicitSystem
from .type1 import IwaihimeTypeOne

from .extra_text import IwaihimeHistoryMessages, IwaihimeHistoryPackage

from .window_text import IwaihimeWindowMessages, IwaihimeWindowPackage


from .launcher_pe import LauncherIcon, LauncherResources, LauncherText


def setup(context):
    context.register_archive_codec(IwaihimeCpk())
    context.register_archive_codec(IwaihimeSystemCpk())
    context.register_format(IwaihimeMessageTable())
    context.register_package_codec(IwaihimeScenario())
    context.register_image_codec(IwaihimeImage())
    context.register_archive_codec(IwaihimeExplicitSystem())
    context.register_archive_codec(SingleFileArchiveCodec('vn_cri_iwaihime:single-file'))
    context.register_image_codec(IwaihimeTypeOne())
    context.register_format(IwaihimeHistoryMessages())
    context.register_package_codec(IwaihimeHistoryPackage())
    context.register_format(IwaihimeWindowMessages())
    context.register_package_codec(IwaihimeWindowPackage())
    context.register_archive_codec(LauncherResources())
    context.register_format(LauncherText())
    context.register_image_codec(LauncherIcon())
    from .indexed_roles import IndexedScenario
    context.register_package_codec(IndexedScenario())
