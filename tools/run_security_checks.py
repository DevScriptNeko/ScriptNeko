"""Repeatable security regressions using disposable fixtures, never live data.

Run the browser attack checks separately: pnpm test:security:ui. This command
does not scan for new advisories or replace the manual audit and deployment review.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
AREAS = {
    'auth': ('test_security_auth_audit', 'test_security_request_body', 'test_password_policy_security', 'test_http_security', 'test_guest_link_security_review',
             'test_account_hash_boundary', 'test_task_posts_security'),
    'uploads': ('test_security_uploads_archives', 'test_security_package_uploads', 'test_formats',
                'test_attachment_capacity', 'test_appearance_transfer'),
    'realtime': ('test_security_realtime', 'test_security_engineio', 'test_localization_security',
                 'test_security_bootstrap', 'test_plugin_administration', 'test_device_connections'),
    'sql': ('test_security_sql_injection', 'test_security_dependencies',
            'test_dialogue_queries_http', 'test_job_queries', 'test_notifications'),
    'mcp': ('test_mcp_configuration', 'test_mcp_oauth', 'test_mcp_client_metadata',
            'test_mcp_transport', 'test_mcp_workspace', 'test_mcp_mutations',
            'test_mcp_write_transport_cancellation', 'test_mcp_integration', 'test_global_settings'),
}


class ReceiptResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.identities = []

    def startTest(self, test):
        self.identities.append(test.id())
        super().startTest(test)


def worker(area, output):
    # Imports resolve solely against this checkout, including untracked tests.
    sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'tests'), str(ROOT)]
    started = time.monotonic()
    suite = unittest.defaultTestLoader.loadTestsFromNames(AREAS[area])
    with (output / (area + '.log')).open('w', encoding='utf-8') as stream:
        result = unittest.TextTestRunner(stream=stream, verbosity=2, resultclass=ReceiptResult).run(suite)
    receipt = dict(area=area, modules=list(AREAS[area]), tests=result.testsRun,
                   seconds=round(time.monotonic() - started, 3), success=result.wasSuccessful(),
                   failures=[test.id() for test, _ in result.failures],
                   errors=[test.id() for test, _ in result.errors],
                   skipped=[dict(test=test.id(), reason=reason) for test, reason in result.skipped],
                   identities=result.identities)
    (output / (area + '.json')).write_text(json.dumps(receipt, indent=2) + '\n', encoding='utf-8')
    return int(not result.wasSuccessful())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / '.artifacts/security-checks')
    parser.add_argument('--workers', type=int, choices=(1, 2), default=2)
    parser.add_argument('--area', choices=AREAS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if args.area:
        return worker(args.area, output)
    env = dict(os.environ)
    env.pop('SCRIPTNEKO_DATA_DIR', None)
    env['PYTHONIOENCODING'] = 'utf-8'
    def run(area):
        print('Security area started: ' + area, flush=True)
        receipt_path = output / (area + '.json')
        receipt_path.unlink(missing_ok=True)
        with (output / (area + '-process.log')).open('w', encoding='utf-8') as stream:
            result = subprocess.run([sys.executable, str(Path(__file__).resolve()), '--area', area,
                                     '--output', str(output)], cwd=ROOT, env=env,
                                    stdout=stream, stderr=subprocess.STDOUT, check=False)
        receipt = json.loads(receipt_path.read_text(encoding='utf-8')) if receipt_path.exists() else {
            'area': area, 'success': False, 'tests': 0, 'identities': [], 'process_error': result.returncode}
        if result.returncode:
            receipt['success'] = False
        print(f"Security area finished: {area}, tests={receipt['tests']}, success={receipt['success']}", flush=True)
        return receipt
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        receipts = list(pool.map(run, AREAS))
    combined = dict(success=all(r['success'] for r in receipts),
                    tests=sum(r['tests'] for r in receipts),
                    unique_tests=len({identity for r in receipts for identity in r['identities']}),
                    areas=receipts)
    (output / 'receipt.json').write_text(json.dumps(combined, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in combined.items() if key != 'areas'}))
    return int(not combined['success'])


if __name__ == '__main__':
    raise SystemExit(main())
