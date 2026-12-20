"""Disposable full V3 application; VNDB caches are preseeded and live transport is forbidden."""
from contextlib import ExitStack
from copy import deepcopy
from io import BytesIO
from pathlib import Path
import argparse
import json
import sys
from unittest.mock import patch
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from flask import session, redirect, request
from PIL import Image
import access_policy
from test_plugin_app import application_fixture, authenticate, credential_user, seed_session, data
from fixture_data import insert_entry
from test_vndb_plugin import FakeResponse


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=20258)
    options = parser.parse_args()
    with application_fixture() as app, ExitStack() as stack:
        runtime = app.extensions['scriptneko']
        # This fixture's ZIP contains real speaker fields. Configure its private
        # recipe through the same conditional service as the format editor;
        # never modify the shared application fixture or production recipes.
        saved = runtime.recipes.get(1, 'fixture')
        recipe = deepcopy(saved['template'])
        recipe['config']['mapping']['speaker'] = {'pointer': '/speaker'}
        runtime.recipes.execute(1, dict(operation_id=uuid4().hex,
                                       revision=saved['revision'], recipe=recipe))
        runtime.config.update({'PLUGINS': {'vndb': {'enabled': True}}})
        manager = runtime.plugins
        manager.load('vndb')
        kana = sys.modules[manager.namespace + '_vndb.kana_client']
        stack.enter_context(patch.object(kana._REQUEST_BUDGET, 'wait', return_value=None))
        stack.enter_context(patch.object(kana._IMAGE_BUDGET, 'wait', return_value=None))
        buffer = BytesIO()
        Image.new('RGB', (3, 2), 'purple').save(buffer, 'PNG')
        picture = buffer.getvalue()
        image = dict(id='ch1', url='https://t.vndb.org/ch/01/1.jpg', dims=[3, 2], sexual=0, violence=0, votecount=1)
        calls, forbidden = [], []
        seeded = False
        def offline(method, url, **kwargs):
            if seeded:
                forbidden.append(url)
                raise AssertionError('UI tests must use the seeded VNDB cache')
            calls.append(url)
            if url == image['url']:
                return FakeResponse(picture, 'image/png')
            if url.endswith('/vn'):
                records = [dict(id='v1', title='Synthetic VN', alttitle=None, titles=[], olang='ja', description='An approved setting.', image=image)]
            elif url.endswith('/character'):
                records = [dict(id='c1', name='Alice', original='アリス', aliases=['Arisu'], description='Quiet speaker.', gender=['f','f'], sex=['f','f'], image=image, vns=[dict(id='v1', role='primary', spoiler=0, release=None)]),
                           dict(id='c2', name='Bob', original=None, aliases=['Bobby'], description='A curious researcher.', gender=['m','m'], sex=['m','m'], image=image, vns=[dict(id='v1', role='side', spoiler=0, release=None)])]
            elif url.endswith('/release'):
                records = []
            else:
                raise AssertionError('Unexpected synthetic source request: ' + url)
            return FakeResponse(json.dumps(dict(more=False,results=records)).encode())
        stack.enter_context(patch('requests.request', side_effect=offline))
        def login():
            user = credential_user(1)
            session.clear()
            session.update(seed_session(user))
            return redirect('/')
        app.add_url_rule('/__fixture_login',endpoint='vndb_fixture_login',view_func=login)
        def health():
            return {'fixture':True,'vndb_live_network':False}
        app.add_url_rule('/__fixture_health',endpoint='vndb_fixture_health',view_func=health)
        def case():
            folder = 'Vndb-' + uuid4().hex
            project = runtime.projects.create(1,{'folder':folder,'name':folder,'templates':['fixture']})
            (runtime.paths.projects/folder/'dialogue.json').write_text(json.dumps({'entries':[{'id':'one','text':'Hello Alice','speaker':'Alice'}]}),encoding='utf-8')
            with data().connection() as connection:
                insert_entry(connection,folder,'dialogue.json',unit_id='one',source_text='Hello Alice',speaker='Alice')
            return {'fixture':True,'project_id':project['id'],'folder':folder}
        app.add_url_rule('/__fixture_vndb_case',endpoint='vndb_fixture_case',view_func=case,methods=['POST'])
        app.add_url_rule('/__fixture_vndb_network',endpoint='vndb_fixture_network',view_func=lambda:{'seed_calls':len(calls),'forbidden':deepcopy(forbidden)})
        access_policy.PUBLIC.update({'vndb_fixture_login','vndb_fixture_health'})
        access_policy.ADMIN.update({'vndb_fixture_case','vndb_fixture_network'})
        actor = app.test_client()
        authenticate(actor)
        for include_aliases in (False, True):
            lookup = actor.post('/api/v1/plugins/vndb/actions/lookup',json={'payload':{
                'identifier':'v1','include_descriptions':True,'include_aliases':include_aliases}})
            assert lookup.status_code == 200, lookup.json
        identity = lookup.json['result']['lookup_id']
        # Seed images through the same global API that an uncreated wizard uses.
        for source_id in ('cover','c1','c2'):
            cached = actor.post('/api/v1/plugins/vndb/actions/image',json={'payload':{
                'lookup_id':identity,'source_id':source_id}})
            assert cached.status_code == 200, cached.json
        seeded = True
        runtime.config.update({'PLUGINS': {'vndb': {'enabled': False}}})
        app.run(host='127.0.0.1',port=options.port,use_reloader=False,threaded=True)


if __name__ == '__main__':
    main()
