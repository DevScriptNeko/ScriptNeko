"""Disposable first-run browser fixture; no production paths or seeded owner."""
import argparse
from pathlib import Path
import sys
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'src')]
from scriptneko import create_app
import access_policy


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=20586)
    args=parser.parse_args()
    directory=ROOT/'.artifacts/first-run-browser-20261025/fixture-data'/uuid4().hex
    app=create_app(directory,host='127.0.0.1',port=args.port,testing=True,environ={})
    runtime=app.extensions['scriptneko']
    token=runtime.installation_setup.arm()
    def control():
        return dict(fixture=True,token=token)
    app.add_url_rule('/__setup_fixture','installation_setup_fixture',control)
    access_policy.PUBLIC.add('installation_setup_fixture')
    try:
        app.run(host='127.0.0.1',port=args.port,use_reloader=False,threaded=True)
    finally:
        runtime.close()


if __name__=='__main__':
    main()
