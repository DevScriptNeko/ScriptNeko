"""Image edit jobs use existing session/CSRF and current graphics permissions."""
from functools import wraps
from io import BytesIO
import sqlite3

from flask import Blueprint,current_app,jsonify,request,send_file,session,Response
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.services.edits import EditError
from scriptneko.sdk import PluginError
from .project_graphics import command,STATUS

graphic_image_edits_bp=Blueprint('graphic_image_edits_v1',__name__,url_prefix='/api/v1/projects')


@graphic_image_edits_bp.before_app_request
def bound_image_edit_request():
    if request.blueprint=='graphic_image_edits_v1':
        request.max_content_length=64*1024


@graphic_image_edits_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return dict(success=False,code='too_large',error='Image editing request exceeds its boundary'),413


def authorized(*,write=False,paid=False,query=()):
    def decorate(fn):
        @wraps(fn)
        def handle(project_id,**kwargs):
            uid=session.get('user_id')
            if type(uid) is not int:
                return dict(success=False,code='sign_in_required',error='Sign in required'),401
            service=current_app.extensions['scriptneko'].graphic_image_edits
            try:
                service.authorize(uid,project_id,write=write,paid=paid)
                if set(request.args)-set(query) or any(len(request.args.getlist(key))!=1 for key in request.args):
                    raise EditError('invalid','Unsupported or repeated image edit query')
                result=fn(service,uid,project_id,**kwargs)
                return result if isinstance(result,Response) else jsonify(result)
            except EditError as error:
                return dict(success=False,code=error.code,error=str(error)),STATUS.get(error.code,400)
            except PluginError as error:
                return dict(success=False,code=error.code,error='Image editing plugin is unavailable or changed'),400
            except sqlite3.Error:
                return dict(success=False,code='unavailable',error='Image edit storage is unavailable'),503
        handle._access_policy='project-graphics'
        return handle
    return decorate


@graphic_image_edits_bp.get('/<project_id>/graphics/image-edits/config')
@authorized()
def configuration(service,uid,project_id):
    return service.configuration(uid,project_id)


@graphic_image_edits_bp.get('/<project_id>/graphics/image-edits')
@authorized(query=('limit','offset','graphic_id'))
def listing(service,uid,project_id):
    try:
        values=[int(request.args.get('limit','20')),int(request.args.get('offset','0'))]
    except ValueError:
        raise EditError('invalid','Invalid image edit pagination') from None
    return service.page(uid,project_id,*values,graphic_id=request.args.get('graphic_id'))


@graphic_image_edits_bp.post('/<project_id>/graphics/image-edits')
@authorized(write=True,paid=True)
def start(service,uid,project_id):
    return service.start(uid,project_id,command())


@graphic_image_edits_bp.post('/<project_id>/graphics/image-edits/quote')
@authorized(write=True,paid=True)
def quote(service,uid,project_id):
    return service.quote(uid,project_id,command())


@graphic_image_edits_bp.get('/<project_id>/graphics/image-edits/<job_id>')
@authorized()
def detail(service,uid,project_id,job_id):
    return service.read(uid,project_id,job_id)


@graphic_image_edits_bp.post('/<project_id>/graphics/image-edits/<job_id>/apply')
@authorized(write=True)
def apply(service,uid,project_id,job_id):
    return service.apply(uid,project_id,job_id,command())


@graphic_image_edits_bp.post('/<project_id>/graphics/image-edits/<job_id>/retire')
@authorized()
def retire(service,uid,project_id,job_id):
    return service.retire(uid,project_id,job_id,command())


@graphic_image_edits_bp.get('/<project_id>/graphics/image-edits/<job_id>/preview')
@authorized()
def preview(service,uid,project_id,job_id):
    data,mime,digest=service.preview(uid,project_id,job_id)
    response=send_file(BytesIO(data),mimetype=mime,download_name='ai-image-preview.webp',etag=digest,max_age=0)
    response.headers.update({'Cache-Control':'private,no-store','X-Content-Type-Options':'nosniff','Content-Security-Policy':"default-src 'none'; sandbox"})
    return response
