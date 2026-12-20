"""Signed-in multipart adapter for private approved AI image staging."""
from io import BytesIO
from flask import Blueprint, current_app, request,send_file
from werkzeug.exceptions import RequestEntityTooLarge

from scriptneko.domain.project_graphics import MAX_FILE_BYTES
from scriptneko.services.edits import EditError
from .project_graphics import authorized

graphic_uploads_bp=Blueprint('graphic_uploads_v1',__name__,url_prefix='/api/v1/projects')


@graphic_uploads_bp.before_app_request
def bound_upload_request():
    if request.blueprint=='graphic_uploads_v1':
        request.max_content_length=MAX_FILE_BYTES+256*1024 if request.mimetype=='multipart/form-data' else 64*1024
        request.max_form_memory_size=64*1024
        request.max_form_parts=4


@graphic_uploads_bp.errorhandler(RequestEntityTooLarge)
def too_large(_):
    return dict(success=False,code='too_large',error='Private graphic upload exceeds limit'),413


def service():
    return current_app.extensions['scriptneko'].graphic_uploads


@graphic_uploads_bp.post('/<project_id>/graphics/uploads')
@authorized(action='edit')
def stage(_,actor,project_id):
    if (request.mimetype!='multipart/form-data' or set(request.files)!={'file'} or len(request.files.getlist('file'))!=1
            or set(request.form)!={'operation_id'} or len(request.form.getlist('operation_id'))!=1):
        raise EditError('invalid','Supply exactly one PNG/JPEG file and a private upload operation_id')
    uploaded=request.files['file']
    response=service().stage(actor,project_id,dict(operation_id=request.form['operation_id']),uploaded.stream,uploaded.filename)
    return response


@graphic_uploads_bp.get('/<project_id>/graphics/uploads/<upload_id>')
@authorized(action='edit')
def status(_,actor,project_id,upload_id):
    return service().status(actor,project_id,upload_id)


@graphic_uploads_bp.get('/<project_id>/graphics/uploads/<upload_id>/preview')
@authorized(action='edit')
def preview(_,actor,project_id,upload_id):
    data,mime,hash_value=service().preview(actor,project_id,upload_id)
    response=send_file(BytesIO(data),mimetype=mime,download_name='private-graphic-preview.webp',etag=hash_value,max_age=0)
    response.headers.update({'Cache-Control':'private,no-store','X-Content-Type-Options':'nosniff',
        'Content-Security-Policy':"default-src 'none'; sandbox"})
    return response


@graphic_uploads_bp.delete('/<project_id>/graphics/uploads/<upload_id>')
@authorized(action='edit')
def cancel(_,actor,project_id,upload_id):
    if request.content_length not in (None,0):
        raise EditError('invalid','Private upload cancellation does not accept a body')
    return service().cancel(actor,project_id,upload_id)
