"""Project-admin Madman commands over the existing authenticated HTTP boundary."""
from flask import Blueprint, request
from scriptneko.adapters.http.ai_team import team_request
from scriptneko.services.edits import EditError

automation_bp=Blueprint('project_automation_v1',__name__,url_prefix='/api/v1/projects')

def install_limits(app):
    @app.before_request
    def automation_limit():
        if request.blueprint=='project_automation_v1':request.max_content_length=32768

@automation_bp.get('/<project_id>/automation/config')
@team_request(admin=True)
def configuration(runtime,uid,project_id,body):
    return runtime.project_automation.configuration(uid,project_id)

@automation_bp.post('/<project_id>/automation/preflight')
@team_request(admin=True)
def preflight(runtime,uid,project_id,body):
    if set(body)!={'plan'}:raise EditError('invalid','Supply one complete Madman plan')
    return runtime.project_automation.preflight(uid,project_id,body['plan'])

@automation_bp.get('/<project_id>/automation/runs')
@team_request(admin=True)
def runs(runtime,uid,project_id,body):
    return runtime.project_automation.runs(uid,project_id)

@automation_bp.post('/<project_id>/automation/runs')
@team_request(admin=True)
def start(runtime,uid,project_id,body):
    return runtime.project_automation.start(uid,project_id,body)

@automation_bp.get('/<project_id>/automation/runs/<run_id>')
@team_request(admin=True,query=('after',))
def detail(runtime,uid,project_id,body,run_id):
    raw=request.args.get('after','0')
    if not raw.isascii()or not raw.isdecimal()or len(raw)>15:raise EditError('invalid','Use a nonnegative event cursor')
    return runtime.project_automation.read(uid,project_id,run_id,after=int(raw))

@automation_bp.post('/<project_id>/automation/runs/<run_id>/control')
@team_request(admin=True)
def control(runtime,uid,project_id,body,run_id):
    return runtime.project_automation.control(uid,project_id,run_id,body)
