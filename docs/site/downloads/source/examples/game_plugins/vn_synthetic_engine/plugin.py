"""Public SDK starter on an invented format, unrelated to any game engine."""
from collections.abc import Mapping
from hashlib import sha256

from scriptneko.sdk import Document, FormatError, RasterImageCodec, SingleFileArchiveCodec, Unit

PREFIX = b'SNDEMO1\n'
MAX_BYTES = 16 * 1024**2


class DemoText:
    api_version = 1
    format_id = 'vn_synthetic_engine:text'
    version = '1.0.0'

    @staticmethod
    def validate_config(config):
        if not isinstance(config, Mapping) or dict(config) != {'variant': 'owned-envelope-v1'}:
            raise FormatError('config', 'Choose the explicit owned-envelope-v1 demo variant')

    def parse(self, raw, config):
        self.validate_config(config)
        if type(raw) is not bytes or len(raw) > MAX_BYTES or not raw.startswith(PREFIX):
            raise FormatError('variant', 'Expected the bounded synthetic SNDEMO1 envelope')
        try:
            text = raw[len(PREFIX):].decode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('encoding', 'Demo text requires strict UTF-8') from error
        return Document(self.format_id, raw, (Unit('message', text, order=0),), sha256(raw).digest())

    def render(self, document, translations, config):
        baseline = self.parse(document.raw, config)
        if (document.format_id != self.format_id or document.state != baseline.state
                or document.units != baseline.units or not isinstance(translations, Mapping)):
            raise FormatError('snapshot', 'Demo document no longer matches its parsed source')
        if set(translations) - {'message'}:
            raise FormatError('unknown_key', 'The demo envelope has only one stable message ID')
        value = translations.get('message', baseline.units[0].source)
        if type(value) is not str:
            raise FormatError('text', 'Demo translation must be Unicode text')
        try:
            raw = PREFIX + value.encode('utf-8', 'strict')
        except UnicodeError as error:
            raise FormatError('text', 'Demo translation contains invalid Unicode') from error
        self.parse(raw, config)
        return raw


def setup(context):
    context.register_format(DemoText())
    context.register_archive_codec(SingleFileArchiveCodec('vn_synthetic_engine:loose', version='1.0.0'))
    context.register_image_codec(RasterImageCodec('vn_synthetic_engine:raster', version='1.0.0'))
