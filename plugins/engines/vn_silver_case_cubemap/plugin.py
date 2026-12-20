# SPDX-License-Identifier: GPL-3.0-only

from .cubemap_images import SilverCubemapImage
from .cubemap_package import SilverMaterialScenePackage
from .joint_static_scene import SilverJointScenePackage
from .expanded_static_scene import SilverExpandedStaticScenePackage
from .all_scene_static import SilverAllStaticScenePackage


class SilverCubemapEditor:
    codec_id = SilverCubemapImage.codec_id
    api_version = SilverCubemapImage.api_version
    version = SilverCubemapImage.version
    can_write = True

    def __init__(self):
        self.image = SilverCubemapImage()

    def validate_config(self, config):
        self.image.validate_config(config)

    def decode(self, raw, config):
        return self.image.decode(raw, config)

    def encode(self, document, replacements, config):
        return self.image.encode(document, replacements, config)


def setup(context):
    context.register_image_codec(SilverCubemapEditor())
    context.register_package_codec(SilverMaterialScenePackage())
    context.register_package_codec(SilverJointScenePackage())
    context.register_package_codec(SilverExpandedStaticScenePackage())
    context.register_package_codec(SilverAllStaticScenePackage())
