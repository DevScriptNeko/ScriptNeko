"""Presentation packages; controllers and libraries belong to the host."""
from functools import lru_cache
import gzip
from hashlib import sha256
import json
import logging
from io import BytesIO
from pathlib import Path
import re
from threading import Lock
from flask import Blueprint, abort, jsonify, request, send_file, send_from_directory, url_for, has_request_context, session
from flask.templating import Environment
from jinja2 import BaseLoader, TemplateNotFound, TemplateError
from auth import admin_required
from werkzeug.exceptions import HTTPException
from scriptneko.services.projects import ProjectError
from scriptneko.services.accounts import AccountError
from scriptneko.adapters.http.projects import project_error
from scriptneko.resources import application_root


class AppearanceRegistry:
    def __init__(self, root=None):
        self.root = Path(root or application_root() / 'appearance').resolve()
        self.templates = {}
        self.paths = {}
        self.errors = []
        bundled = application_root() / 'appearance' / 'neko' / 'template.json'
        paths = sorted(self.root.glob('*/template.json'))
        if bundled.resolve() not in [p.resolve() for p in paths]:
            paths.insert(0, bundled)
        for path in paths:
            try:
                if path.resolve() != bundled.resolve() and not path.resolve().is_relative_to(self.root):
                    raise ValueError('Manifest outside appearance directory')
                data = json.loads(path.read_text(encoding='utf-8'))
                if not isinstance(data, dict):
                    raise ValueError('Manifest must be a JSON object')
                tid = data.get('id', '')
                if tid == 'neko' and path.resolve() != bundled.resolve():
                    raise ValueError('The bundled Neko ID is reserved')
                if not re.fullmatch(r'[a-z][a-z0-9_-]{0,63}', tid) or tid != path.parent.name:
                    raise ValueError('Invalid template ID')
                if type(data.get('api_version')) is not int or data['api_version'] != 4:
                    raise ValueError('Unsupported web theme API; migrate the package to api_version: 4 (docs/APPEARANCE.md)')
                if not isinstance(data.get('name'), str) or not data['name'].strip():
                    raise ValueError('Template name required')
                if not isinstance(data.get('description', ''), str) or not isinstance(data.get('css', []), list):
                    raise ValueError('Invalid description or CSS list')
                for name in data.get('css', []):
                    if not isinstance(name, str) or not name.endswith('.css'):
                        raise ValueError('Expected CSS file')
                    self.file(path.parent, name)
                required = {'index.html', 'translator.html', 'editor.html', 'editor_stats.html', 'editor_access.html', 'login.html', 'my_projects.html'}
                if not isinstance(data.get('templates'), list) or not required.issubset(data['templates']):
                    raise ValueError('A complete template must supply every application page')
                if not isinstance(data.get('assets'), list):
                    raise ValueError('Asset list required')
                for name in data['templates']:
                    if not isinstance(name, str) or not name.endswith('.html'):
                        raise ValueError('Expected HTML template')
                    self.file(path.parent, name)
                for name in data['assets']:
                    if not isinstance(name, str) or Path(name).suffix.lower() not in {'.css', '.png', '.jpg', '.jpeg', '.svg', '.webp', '.gif', '.ico', '.woff', '.woff2'}:
                        raise ValueError('Expected a presentation asset (CSS, image or font)')
                    self.file(path.parent, name)
                default_images = self.default_images(data)
                if 'dom_contract' in data:
                    from scriptneko.themes.dom import validate_package
                    validate_package(path.parent, data)
                self.templates[tid] = {key: data.get(key, default) for key, default in [('id', tid), ('name', tid), ('description', ''), ('css', []), ('api_version', 4), ('templates', []), ('assets', []), ('dom_contract', None)]}
                self.templates[tid]['default_images'] = default_images
                self.paths[tid] = path.parent.resolve()
            except (ValueError, TypeError, OSError, TemplateError) as exc:
                self.errors.append({'directory': path.parent.name, 'error': str(exc)})
        if 'neko' not in self.templates:
            raise RuntimeError('The bundled Neko template is missing or invalid')

    @staticmethod
    def default_images(data):
        """Package-owned decoration, declared once for both modes and slots."""
        modes, slots = ('light', 'dark'), ('sidebar', 'topbar')
        images = data.get('default_images', {mode: dict.fromkeys(slots) for mode in modes})
        if not isinstance(images, dict) or set(images) != set(modes):
            raise ValueError('Default images require light and dark modes')
        for entries in images.values():
            if not isinstance(entries, dict) or set(entries) != set(slots):
                raise ValueError('Default images require sidebar and topbar slots')
            for name in entries.values():
                if name is not None and (not isinstance(name, str) or name not in data['assets']
                                         or Path(name).suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp'}):
                    raise ValueError('Default image must be a declared raster asset or null')
        return images

    @staticmethod
    def file(root, name):
        if not isinstance(name, str) or Path(name).is_absolute():
            raise ValueError('Expected a relative file path')
        root = root.resolve()
        file = (root / name).resolve()
        if not file.is_relative_to(root) or not file.is_file():
            raise ValueError('Missing file or path outside template')
        return file

    def asset(self, tid, name):
        data = self.templates.get(tid, {})
        if name in data.get('assets', []) or name in data.get('css', []):
            return self.file(self.paths[tid], name)
        raise ValueError('Asset not declared in manifest')

    def selected(self, config):
        return self.templates.get(config.get('UI_TEMPLATE', 'neko'), self.templates['neko'])


class PackageLoader(BaseLoader):
    def __init__(self, registry):
        self.registry = registry

    def get_source(self, environment, template):
        registry = self.registry
        tid, separator, name = template.partition('/')
        if tid == '@host' and separator:
            try:
                path = registry.file(application_root() / 'templates', name)
                if path.suffix != '.html':
                    raise ValueError('Expected host template')
                mtime = path.stat().st_mtime_ns
                return path.read_text(encoding='utf-8'), str(path), lambda: path.is_file() and path.stat().st_mtime_ns == mtime
            except (ValueError, OSError):
                raise TemplateNotFound(template) from None
        if not separator or tid not in registry.templates or name not in registry.templates[tid]['templates']:
            raise TemplateNotFound(template)
        try:
            path = registry.file(registry.paths[tid], name)
            mtime = path.stat().st_mtime_ns
            return path.read_text(encoding='utf-8'), str(path), lambda: path.is_file() and path.stat().st_mtime_ns == mtime
        except (ValueError, OSError):
            raise TemplateNotFound(template) from None


class PackageEnvironment(Environment):
    def __init__(self, app, **options):
        self.appearance = app.extensions['scriptneko.appearance']
        super().__init__(app, **options)

    def get_template(self, name, parent=None, globals=None):
        if isinstance(name, str) and name.partition('/')[0] not in self.appearance.registry.templates and not name.startswith('@host/'):
            # Package ID is part of the cache key; switching cannot reuse Neko HTML.
            tid = parent.partition('/')[0] if parent and not parent.startswith('@host/') else self.appearance.current_template()['id']
            name = tid + '/' + name
        return super().get_template(name, parent, globals)


_SAKURA = frozenset({"neko-sidebar-sakura.png", "neko-topbar-sakura.png"})
_ENCODE_LOCKS = {name: Lock() for name in (*_SAKURA, "theme.css")}


@lru_cache(maxsize=3)
def _bundled_variant(path, mtime_ns, size):
    """Cache the three lossless variants by file identity and modification time."""
    data = path.read_bytes()
    if path.suffix == ".css":
        encoded = gzip.compress(data, compresslevel=5, mtime=0)
    else:
        from PIL import Image, features
        if not features.check("webp"):
            return None
        with Image.open(BytesIO(data), formats=["PNG"]) as image, BytesIO() as output:
            if image.width * image.height > 4_000_000 or image.is_animated:
                return None
            # With lossless encoding, quality controls CPU effort. Keep
            # the original alpha, RGB under transparent pixels and profile.
            image.save(output, "WEBP", lossless=True, exact=True, method=1, quality=5,
                       icc_profile=image.info.get("icc_profile", b""))
            encoded = output.getvalue()
    if len(encoded) >= len(data):
        return None
    return encoded, sha256(encoded).hexdigest()


def _bundled_asset(path):
    # Negotiate only the shipped files. Leave theme imports, uploads and
    # other public assets on the normal send_file path.
    css = path.name == "theme.css"
    vary = "Accept-Encoding" if css else "Accept"
    if css:
        accepted = request.accept_encodings.best_match(["gzip", "identity"]) == "gzip"
    else:
        accepted = (any(mime.lower() == "image/webp" for mime, _ in request.accept_mimetypes)
                    and request.accept_mimetypes.best_match(["image/webp", "image/png"]) == "image/webp")
    response = None
    if accepted:
        stat = path.stat()
        if stat.st_size <= 4 * 1024 * 1024:
            try:
                with _ENCODE_LOCKS[path.name]:
                    variant = _bundled_variant(path, stat.st_mtime_ns, stat.st_size)
            except (OSError, ValueError, ImportError):
                variant = None
            if variant:
                data, etag = variant
                response = send_file(BytesIO(data), mimetype="text/css" if css else "image/webp",
                                     etag=etag)
                if css:
                    response.headers["Content-Encoding"] = "gzip"
    if response is None:
        response = send_file(path)
    response.vary.add(vary)
    return response


class WebAppearance:
    """Presentation state owned by one app; no runtime or module-level proxy."""
    def __init__(self, registry, config, administration, images=None, transfer=None):
        self.registry = registry
        self.config = config
        self.administration = administration
        self.images = images
        self.transfer = transfer

    def current_template(self):
        # g may live across several requests under an enclosing app context.
        # The WSGI environment belongs to this request, even in embedded hosts.
        if has_request_context():
            packages = request.environ.setdefault('scriptneko.appearance.packages', {})
            if self not in packages:
                packages[self] = self.registry.selected(self.config)
            return packages[self]
        return self.registry.selected(self.config)

    def template_context(self):
        from scriptneko.services.appearance_customization import default_customization, validate_customization
        from scriptneko.adapters.appearance_settings import CUSTOMIZATION
        try:
            customization = validate_customization(self.config.get(CUSTOMIZATION, default_customization()))
        except ProjectError:
            customization = default_customization()
        return {'ui_appearance': self.current_template(),
                'appearance_templates': list(self.registry.templates.values()),
                'appearance_customization': customization,
                'appearance_default_images': {
                    mode: {slot: self.appearance_url(name) if name else None for slot, name in entries.items()}
                    for mode, entries in self.current_template()['default_images'].items()}}

    def appearance_url(self, filename, **query):
        return url_for('appearance.asset', tid=self.current_template()['id'], name=filename, **query)

    @admin_required
    def settings(self):
        return self._settings(False)

    @admin_required
    def save(self):
        return self._settings(True)

    def _settings(self, write):
        try:
            if request.args:
                raise ProjectError('invalid', 'Unsupported query')
            identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
            if not write:
                return jsonify(self.administration.read(*identity))
            origin = request.headers.get('Origin')
            if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin != request.host_url.rstrip('/')):
                abort(403)
            if not request.is_json:
                abort(415)
            return jsonify(self.administration.update(identity, request.get_json()))
        except (ProjectError, AccountError, HTTPException):
            raise
        except Exception:
            logging.getLogger(__name__).error('appearance_settings_unavailable')
            raise ProjectError('unavailable', 'Template settings unavailable; retry the same command') from None

    def asset(self, tid, name):
        try:
            path = self.registry.asset(tid, name)
            if (tid == "neko" and (name in _SAKURA or name == "theme.css")
                    and path == application_root() / "appearance" / "neko" / name):
                return _bundled_asset(path)
            return send_file(path)
        except ValueError:
            abort(404)

    @admin_required
    def upload_image(self):
        if (request.args or set(request.files) != {'image'} or request.form
                or len(request.files.getlist('image')) != 1):
            raise ProjectError('invalid', 'Expected one appearance image')
        origin = request.headers.get('Origin')
        if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin != request.host_url.rstrip('/')):
            abort(403)
        identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
        self.administration.authorize_images(identity)
        if self.images is None:
            raise ProjectError('unavailable', 'Appearance image storage unavailable')
        try:
            return jsonify(self.images.upload(request.files['image'].stream))
        except ProjectError:
            raise
        except (OSError, ValueError) as error:
            raise ProjectError('unavailable', 'Appearance image publication unavailable; retry the upload') from error

    def uploaded_image(self, identity):
        if self.images is None:
            abort(404)
        try:
            # These are explicitly public decoration assets, not project media.
            path = self.images.path(identity)
            mime = 'image/png' if path.suffix == '.png' else 'image/jpeg'
            response = send_file(path, mimetype=mime, max_age=31536000)
            response.headers['X-Content-Type-Options'] = 'nosniff'
            return response
        except (ProjectError, FileNotFoundError, ValueError):
            abort(404)

    @admin_required
    def export_theme(self):
        return self._transfer(False)

    @admin_required
    def import_theme(self):
        return self._transfer(True)

    def _transfer(self, importing):
        try:
            if request.args:
                raise ProjectError('invalid', 'Unsupported query')
            origin = request.headers.get('Origin')
            if request.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin != request.host_url.rstrip('/')):
                abort(403)
            if self.transfer is None:
                raise ProjectError('unavailable', 'Appearance transfer unavailable')
            identity = (session.get('user_id'), session.get('auth_stamp'), session.get('auth_session'))
            if importing:
                if (request.form or set(request.files) != {'archive'}
                        or len(request.files.getlist('archive')) != 1):
                    raise ProjectError('invalid', 'Expected one appearance archive')
                response = jsonify(self.transfer.import_archive(identity, request.files['archive'].stream))
            else:
                if not request.is_json:
                    abort(415)
                content, name = self.transfer.export(identity, request.get_json())
                response = send_file(BytesIO(content), mimetype='application/zip',
                                     as_attachment=True, download_name=name, conditional=False)
            response.headers['Cache-Control'] = 'private, no-store'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            return response
        except (ProjectError, AccountError, HTTPException):
            raise
        except Exception:
            logging.getLogger(__name__).error('appearance_transfer_unavailable')
            raise ProjectError('unavailable', 'Appearance transfer unavailable; retry the transfer') from None


def install(app, *, registry, config, administration, images=None, transfer=None):
    presentation = WebAppearance(registry, config, administration, images, transfer)
    app.extensions['scriptneko.appearance'] = presentation
    blueprint = Blueprint('appearance', __name__, url_prefix='')
    @blueprint.before_app_request
    def bound_settings_body():
        if request.endpoint in {'appearance.save', 'appearance.export_theme'}:
            request.max_content_length = 4096
        elif request.endpoint == 'appearance.upload_image':
            request.max_content_length = 8 * 1024 * 1024 + 64 * 1024
        elif request.endpoint == 'appearance.import_theme':
            from scriptneko.adapters.appearance_transfer import MAX_ARCHIVE_BYTES
            request.max_content_length = MAX_ARCHIVE_BYTES + 64 * 1024

    @blueprint.errorhandler(ProjectError)
    @blueprint.errorhandler(AccountError)
    def settings_error(error):
        return project_error(error)

    @blueprint.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith('/api/v1/settings/appearance'):
            return jsonify(success=False, error=error.name), error.code
        return error

    blueprint.add_url_rule('/api/v1/settings/appearance', endpoint='settings', view_func=presentation.settings)
    blueprint.add_url_rule('/api/v1/settings/appearance', endpoint='save', view_func=presentation.save, methods=['POST'])
    blueprint.add_url_rule('/appearance/assets/<tid>/<path:name>', endpoint='asset', view_func=presentation.asset)
    blueprint.add_url_rule('/api/v1/settings/appearance/images', endpoint='upload_image',
                          view_func=presentation.upload_image, methods=['POST'])
    blueprint.add_url_rule('/appearance/images/<identity>.jpg', endpoint='uploaded_image',
                          view_func=presentation.uploaded_image)
    blueprint.add_url_rule('/api/v1/settings/appearance/export', endpoint='export_theme',
                          view_func=presentation.export_theme, methods=['POST'])
    blueprint.add_url_rule('/api/v1/settings/appearance/import', endpoint='import_theme',
                          view_func=presentation.import_theme, methods=['POST'])
    app.register_blueprint(blueprint)
    app.jinja_environment = PackageEnvironment
    app.jinja_loader = PackageLoader(registry)
    app.add_url_rule('/static/<path:filename>', endpoint='static', view_func=static_asset)
    app.jinja_env.globals['appearance_url'] = presentation.appearance_url
    app.context_processor(presentation.template_context)


def static_asset(filename):
    # Shared application runtime has no dependency on the chosen appearance.
    return send_from_directory(application_root() / 'static', filename)
