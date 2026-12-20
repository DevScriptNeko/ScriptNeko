"""Authenticated PNG/JPEG project graphics API; authorize before parsing bodies."""
from functools import wraps
from io import BytesIO
import json
import sqlite3

from flask import Blueprint, Response, current_app, jsonify, request, send_file, session
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.domain.project_graphics import MAX_FILE_BYTES
from scriptneko.services.edits import Actor, EditError

project_graphics_bp = Blueprint('project_graphics_v1',__name__,url_prefix='/api/v1/projects')
MAX_COMMAND_BYTES = 512 * 1024
STATUS = dict(forbidden=403,sign_in_required=401,role_forbidden=403,not_found=404,gone=410,
    conflict=409,operation_conflict=409,state=409,disabled=409,confirmation=409,too_large=413,unavailable=503)


@project_graphics_bp.before_app_request
def bound_graphics_request():
    if request.blueprint=='project_graphics_v1':
        request.max_content_length = MAX_FILE_BYTES+256*1024 if request.mimetype=='multipart/form-data' else MAX_COMMAND_BYTES
        request.max_form_memory_size = 256*1024
        request.max_form_parts = 12


@project_graphics_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return dict(success=False,code='too_large',error='Graphics request exceeds limit'),413


def authorized(*, query=(), action='read'):
    def decorate(function):
        @wraps(function)
        def handle(project_id,**kwargs):
            runtime = current_app.extensions['scriptneko']
            uid = session.get('user_id')
            if uid is None:
                return jsonify(success=False,code='sign_in_required',error='Sign in required'),401
            actor = Actor(uid)
            try:
                service = runtime.project_graphics
                requested_action = action.get(request.method,'read') if isinstance(action,dict) else action
                if 'graphic_id' in kwargs:
                    service.authorize_resource(actor,project_id,kwargs['graphic_id'],requested_action)
                else:
                    service.authorize(actor,project_id,requested_action)
                if set(request.args)-set(query) or any(len(request.args.getlist(key))!=1 for key in request.args):
                    raise EditError('invalid','Unsupported or repeated graphics query')
                result = function(service,actor,project_id,**kwargs)
                return result if isinstance(result,Response) else jsonify(result)
            except EditError as error:
                return jsonify(success=False,code=error.code,error=str(error)),STATUS.get(error.code,400)
            except sqlite3.Error:
                return jsonify(success=False,code='unavailable',error='Graphics storage unavailable; retry the same operation'),503
        handle._access_policy = 'authenticated-service'
        handle._authorizes_before_body = True
        return handle
    return decorate


def command():
    if not request.is_json:
        raise EditError('invalid','A JSON graphics command is required')
    raw = request.get_data(cache=True)
    if len(raw)>MAX_COMMAND_BYTES:
        raise EditError('too_large','Graphics command exceeds limit')
    def unique(pairs):
        value = {}
        for key,item in pairs:
            if key in value:
                raise ValueError('Repeated JSON property')
            value[key] = item
        return value
    def constant(_):
        raise ValueError('Nonfinite number')
    try:
        value = json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_constant=constant)
    except (ValueError,UnicodeError,RecursionError):
        raise EditError('invalid','A valid unique-field JSON object is required') from None
    if type(value) is not dict:
        raise EditError('invalid','A JSON graphics command object is required')
    return value


def upload_command(*, original):
    allowed = {'operation_id','name','game_path','description','category','source_text','locale','assigned_to'} if original else {'operation_id','expected_revision','kind','locale','source_version_id'}
    required = {'operation_id','name'} if original else {'operation_id','expected_revision','kind'}
    if set(request.files)!={'file'} or len(request.files.getlist('file'))!=1 or set(request.form)-allowed or required-set(request.form) or any(len(request.form.getlist(key))!=1 for key in request.form):
        raise EditError('invalid','Expected one graphic file and supported command fields')
    values = dict(request.form)
    for name in ('expected_revision','assigned_to'):
        if name in values:
            raw = values[name]
            if name=='assigned_to' and raw=='':
                values[name] = None
            elif not raw.isascii() or not raw.isdecimal() or len(raw)>16:
                raise EditError('invalid','Invalid integer graphics field')
            else:
                values[name] = int(raw)
    uploaded = request.files['file']
    return values,uploaded.stream,uploaded.filename


@project_graphics_bp.get('/<project_id>/graphics/references')
@authorized(query=('ids','q','limit'))
def references(service,actor,project_id):
    response = jsonify(service.references(actor,project_id,dict(request.args)))
    response.headers['Cache-Control'] = 'no-store'
    return response


@project_graphics_bp.route('/<project_id>/graphics',methods=['GET','POST'])
@authorized(query=('q','locale','status','tag_id','assigned_to','category','archived','sort','limit','offset'),action={'POST':'edit'})
def collection(service,actor,project_id):
    if request.method=='GET':
        return service.page(actor,project_id,dict(request.args))
    if request.args:
        raise EditError('invalid','Graphics imports do not accept query parameters')
    values,stream,filename = upload_command(original=True)
    return service.import_asset(actor,project_id,values,stream,filename)


@project_graphics_bp.get('/<project_id>/graphics/<graphic_id>/neighbors')
@authorized(query=('q','locale','status','tag_id','assigned_to','category','archived','sort'))
def neighbors(service,actor,project_id,graphic_id):
    return service.neighbors(actor,project_id,graphic_id,dict(request.args))


@project_graphics_bp.route('/<project_id>/graphics/<graphic_id>',methods=['GET','PATCH'])
@authorized(query=('locale',),action={'PATCH':'edit'})
def detail(service,actor,project_id,graphic_id):
    if request.method=='GET':
        return service.read(actor,project_id,graphic_id,request.args.get('locale'))
    if request.args:
        raise EditError('invalid','Graphic commands do not accept query parameters')
    return service.update(actor,project_id,graphic_id,command())


@project_graphics_bp.route('/<project_id>/graphics/<graphic_id>/versions',methods=['GET','POST'])
@authorized(query=('limit','offset'),action={'POST':'edit'})
def versions(service,actor,project_id,graphic_id):
    if request.method=='GET':
        return service.versions(actor,project_id,graphic_id,dict(request.args))
    if request.args:
        raise EditError('invalid','Version uploads do not accept query parameters')
    values,stream,filename = upload_command(original=False)
    return service.upload_version(actor,project_id,graphic_id,values,stream,filename)


@project_graphics_bp.get('/<project_id>/graphics/<graphic_id>/versions/<version_id>')
@authorized()
def version(service,actor,project_id,graphic_id,version_id):
    return service.version(actor,project_id,graphic_id,version_id)


@project_graphics_bp.post('/<project_id>/graphics/<graphic_id>/versions/<version_id>/delete')
@authorized(action='edit')
def delete_version(service,actor,project_id,graphic_id,version_id):
    return service.delete_version(actor,project_id,graphic_id,version_id,command())


@project_graphics_bp.post('/<project_id>/graphics/<graphic_id>/versions/<version_id>/review')
@authorized()
def review(service,actor,project_id,graphic_id,version_id):
    return service.review(actor,project_id,graphic_id,version_id,command())


@project_graphics_bp.patch('/<project_id>/graphics/<graphic_id>/localizations/<selected_locale>')
@authorized()
def localization(service,actor,project_id,graphic_id,selected_locale):
    return service.localization(actor,project_id,graphic_id,selected_locale,command())


@project_graphics_bp.route('/<project_id>/graphics/<graphic_id>/comments',methods=['GET','POST'])
@authorized(query=('limit','offset'))
def comments(service,actor,project_id,graphic_id):
    if request.method=='GET':
        return service.comments(actor,project_id,graphic_id,dict(request.args))
    if request.args:
        raise EditError('invalid','Comment commands do not accept query parameters')
    return service.add_comment(actor,project_id,graphic_id,command())


@project_graphics_bp.patch('/<project_id>/graphics/<graphic_id>/comments/<comment_id>')
@authorized()
def edit_comment(service,actor,project_id,graphic_id,comment_id):
    return service.edit_comment(actor,project_id,graphic_id,comment_id,command())


@project_graphics_bp.route('/<project_id>/graphics/tags',methods=['GET','POST'])
@authorized(query=('q','limit','offset'),action={'POST':'edit'})
def tags(service,actor,project_id):
    if request.method=='GET':
        return service.tags(actor,project_id,dict(request.args))
    if request.args:
        raise EditError('invalid','Tag commands do not accept query parameters')
    return service.create_tag(actor,project_id,command())


@project_graphics_bp.patch('/<project_id>/graphics/<graphic_id>/tags')
@authorized(action='edit')
def assign_tags(service,actor,project_id,graphic_id):
    return service.assign_tags(actor,project_id,graphic_id,command())


@project_graphics_bp.route('/<project_id>/graphics/<graphic_id>/tasks',methods=['GET','POST'])
@authorized()
def tasks(service,actor,project_id,graphic_id):
    if request.method=='GET':
        return service.task_links(actor,project_id,graphic_id)
    return service.task(actor,project_id,graphic_id,command())


@project_graphics_bp.post('/<project_id>/graphics/<graphic_id>/archive')
@authorized(action='edit')
def archive(service,actor,project_id,graphic_id):
    return service.archive(actor,project_id,graphic_id,command())


@project_graphics_bp.post('/<project_id>/graphics/<graphic_id>/purge')
@authorized(action='purge')
def purge(service,actor,project_id,graphic_id):
    return service.purge(actor,project_id,graphic_id,command())


@project_graphics_bp.get('/<project_id>/graphics/<graphic_id>/activity')
@authorized(query=('limit','offset'))
def activity(service,actor,project_id,graphic_id):
    return service.activity(actor,project_id,graphic_id,dict(request.args))


def image_response(service,actor,project_id,graphic_id,version_id,representation):
    # Existing task attachments and history keep immutable image URLs readable.
    # These routes never select a version for a new edit, review or AI action.
    descriptor = service.version(actor,project_id,graphic_id,version_id,historical=True)['version']
    data,mime,digest = service.image(actor,project_id,graphic_id,version_id,representation,historical=True)
    if representation=='download':
        response = send_file(BytesIO(data),mimetype=mime,as_attachment=True,download_name=descriptor['filename'],etag=digest,max_age=0)
    else:
        response = Response(data,mimetype=mime,headers={'ETag':'"'+digest+'"'})
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@project_graphics_bp.get('/<project_id>/graphics/<graphic_id>/versions/<version_id>/thumbnail')
@authorized()
def thumbnail(service,actor,project_id,graphic_id,version_id):
    return image_response(service,actor,project_id,graphic_id,version_id,'thumbnail')


@project_graphics_bp.get('/<project_id>/graphics/<graphic_id>/versions/<version_id>/preview')
@authorized()
def preview(service,actor,project_id,graphic_id,version_id):
    return image_response(service,actor,project_id,graphic_id,version_id,'preview')


@project_graphics_bp.get('/<project_id>/graphics/<graphic_id>/versions/<version_id>/download')
@authorized()
def download(service,actor,project_id,graphic_id,version_id):
    return image_response(service,actor,project_id,graphic_id,version_id,'download')


@project_graphics_bp.post('/<project_id>/graphics/export')
@authorized()
def export(service,actor,project_id):
    archive,filename,manifest = service.export(actor,project_id,command())
    try:
        response = send_file(archive,mimetype='application/zip',as_attachment=True,download_name=filename,max_age=0)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-ScriptNeko-Graphics-Exported'] = str(len(manifest['files']))
        response.headers['X-ScriptNeko-Graphics-Missing'] = str(len(manifest['missing']))
        response.call_on_close(archive.close)
        return response
    except BaseException:
        archive.close()
        raise
