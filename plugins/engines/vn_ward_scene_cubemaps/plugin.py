# SPDX-License-Identifier: GPL-3.0-only

from .cubemaps import WardCubemapImage, WardSceneWithCubemap


def setup(context):
    context.register_image_codec(WardCubemapImage())
    context.register_package_codec(WardSceneWithCubemap())
