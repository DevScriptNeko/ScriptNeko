from .native_gallery_profile_archive import CompositeGalleryArchive
from .gallery_tid import GalleryTid


def setup(context):
    context.register_archive_codec(CompositeGalleryArchive())
    gallery = GalleryTid()
    gallery.implementation = '1fb0e644171bf0a4b7a9ce28cb43177a38ef5f60576028f938e0c5c676794c1d'
    context.register_image_codec(gallery)
