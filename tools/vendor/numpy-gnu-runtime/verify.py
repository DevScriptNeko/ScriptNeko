"""Verify pinned GNU source material offline without executing upstream code.
SPDX-License-Identifier: GPL-3.0-only
"""
from collections import Counter
import base64
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import struct


def digest(value):
    return hashlib.sha256(value).hexdigest()


def header_end(data, position):
    if data[position:position + 4] != b'\x8e\xad\xe8\x01':
        raise ValueError('Invalid RPM header')
    count, size = struct.unpack_from('>II', data, position + 8)
    end = position + 16 + count * 16 + size
    if end > len(data):
        raise ValueError('Truncated RPM header')
    return end


def verify_windows(root, parent):
    """Check recorded acceptance relationships; not a replacement crypto verifier."""
    windows = root / 'windows'
    manifest = json.loads((windows / 'manifest.json').read_bytes())
    review = json.loads((windows / 'provenance-review.json').read_bytes())
    expected = 'PASS_SCOPED_WINDOWS_COMBINED_TARGET_CODE_ROUTE'
    if any(row.get('status') != expected for row in
           [manifest, review, parent.get('windows_companion', {})]):
        raise ValueError('Windows scoped review status mismatch')
    pins = {row['file']: row for row in parent['files']}
    for row in manifest['files']:
        pin = pins.get('windows/' + row['file'], {})
        if (pin.get('sha256'), pin.get('bytes')) != (row['sha256'], row['bytes']):
            raise ValueError('Windows nested material pin mismatch')
    if (review['artifact'] != manifest['bundled_dll'] or
            review['wheel'] != manifest['wheel']):
        raise ValueError('Windows reviewed artifact mismatch')
    attestation = json.loads((windows / 'attestation-verification.json').read_bytes())
    publication = (windows / 'pypi-provenance.json').read_bytes()
    trusted_root = (windows / 'sigstore-trusted-root.json').read_bytes()
    if (attestation['status'] != 'CRYPTOGRAPHIC_PUBLISH_ATTESTATION_VERIFIED' or
            attestation['provenance_sha256'] != digest(publication) or
            attestation['trusted_root_sha256'] != digest(trusted_root) or
            attestation['artifact']['sha256'] != manifest['wheel']['sha256'] or
            attestation['certificate_source_commit'] != manifest['upstream_commit'] or
            not manifest['pypi_publication_metadata'][
                'cryptographic_attestation_signature_independently_verified']):
        raise ValueError('Windows attestation receipt binding mismatch')
    cases = {row['case']: row for row in attestation['cases']}
    for name, accepted in [('official-cli-online-trust-refresh', True),
                           ('wrong-publisher-rejected', False),
                           ('modified-wheel-rejected', False)]:
        case = cases.get(name, {})
        if case.get('expected_acceptance') is not accepted or (case.get('exit') == 0) != accepted:
            raise ValueError('Windows attestation verification cases incomplete')
    bundle = json.loads(publication)['attestation_bundles'][0]['attestations'][0]
    statement = json.loads(base64.b64decode(bundle['envelope']['statement']))
    if statement['subject'] != [{'name': attestation['artifact']['name'],
                                  'digest': {'sha256': manifest['wheel']['sha256']}}]:
        raise ValueError('Windows published subject mismatch')
    payload = json.loads((windows / 'rtools-exact-payload-review.json').read_bytes())
    if (payload['status'] != 'EXACT_PINNED_INSTALLER_AND_STATIC_OBJECT_PROVENANCE_VERIFIED' or
            payload['installer']['sha512'] != review['toolchain']['installer_sha512'] or
            payload['installer']['expected_matches'] is not True or
            payload['static_object_binding']['dll_sha256'] != manifest['bundled_dll']['sha256']):
        raise ValueError('Windows exact Rtools payload binding mismatch')
    packages = {row['metadata']['NAME'][0]: row['metadata']['VERSION'][0]
                for row in payload['packages']}
    if packages != {'mingw-w64-ucrt-x86_64-gcc': '10.3.0-9804',
                    'mingw-w64-ucrt-x86_64-gcc-fortran': '10.3.0-9804',
                    'mingw-w64-ucrt-x86_64-winpthreads-git': '9.0.0.6214.acc9b9d9e-1'}:
        raise ValueError('Windows compiler package binding mismatch')
    by_file = {row['file']: row for row in payload['selected_payload_files']}
    for actual, installed in [('winpthreads-COPYING.txt',
            'ucrt64/share/licenses/winpthreads/mingw-w64-libraries/winpthreads/COPYING'),
            ('mingw-w64-COPYING.txt', 'ucrt64/share/licenses/winpthreads/COPYING')]:
        if digest((windows / actual).read_bytes()) != by_file[installed]['sha256']:
            raise ValueError('Windows exact installed notice mismatch')
    counts = {}
    for row in payload['static_object_binding']['archives']:
        spans = [span for obj in row['matches'] for span in obj['exact_nonrelocated_executable_spans']]
        if any(span['bytes'] < 48 for span in spans):
            raise ValueError('Windows static code evidence too short')
        counts[Path(row['archive']).name] = (len(row['matches']), len(spans))
    if (counts.get('libgfortran.a') != (8, 125) or
            counts.get('libwinpthread.a') != (7, 79)):
        raise ValueError('Windows incorporated static code evidence incomplete')
    route = review['distribution_route']
    if (route['separate_gnu_binary_distributed'] is not False or
            route['full_compiler_source_delivery_required_by_selected_combined_target_code_route'] is not False or
            review['runtime_bytes_changed'] is not False or
            review['public_redistribution_legal_guarantee'] is not False):
        raise ValueError('Windows distribution scope changed')
    return {'status': expected, 'gcc_version': '10.3.0-9804',
            'winpthreads_version': '9.0.0.6214.acc9b9d9e-1',
            'attestation': 'recorded cryptographic positive and negative checks bound to exact subject',
            'static_code_matches': counts, 'cryptography_replayed_by_this_offline_check': False}


def verify(root=None):
    root = Path(root) if root else Path(__file__).resolve().parent
    manifest = json.loads((root / 'manifest.json').read_text(encoding='utf8'))
    for entry in manifest['files']:
        name = entry['file']
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or '\\' in name or ':' in name:
            raise ValueError('Unsafe material name')
        target = root.joinpath(*relative.parts)
        if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
            raise ValueError('Escaping material path')
        content = target.read_bytes()
        if len(content) != entry['bytes'] or digest(content) != entry['sha256']:
            raise ValueError('Changed material: ' + name)
    windows = verify_windows(root, manifest)
    rpm = (root / manifest['source_rpm']['name']).read_bytes()
    if digest(rpm) != manifest['source_rpm']['sha256']:
        raise ValueError('Source RPM mismatch')
    signature_end = header_end(rpm, 96)
    payload_start = header_end(rpm, (signature_end + 7) // 8 * 8)
    payload = gzip.decompress(rpm[payload_start:])
    expected = {entry['name']: entry for entry in manifest['source_payload_members']}
    observed = Counter()
    position = 0
    while position + 110 <= len(payload):
        if payload[position:position + 6] not in {b'070701', b'070702'}:
            raise ValueError('Invalid CPIO entry')
        fields = [int(payload[position + 6 + i * 8:position + 14 + i * 8], 16)
                  for i in range(13)]
        size, name_size = fields[6], fields[11]
        name = payload[position + 110:position + 110 + name_size - 1].decode('utf8')
        start = (position + 110 + name_size + 3) // 4 * 4
        if name == 'TRAILER!!!':
            break
        content = payload[start:start + size]
        entry = expected.get(name)
        if entry is None or len(content) != entry['bytes'] or digest(content) != entry['sha256']:
            raise ValueError('Changed source member: ' + name)
        observed[name] += 1
        if name == 'gcc.spec' and content != (root / 'gcc.spec').read_bytes():
            raise ValueError('Extracted spec mismatch')
        position = (start + size + 3) // 4 * 4
    if observed != Counter({name: 1 for name in expected}):
        raise ValueError('Source payload inventory mismatch')
    return {'status': 'PASS', 'files': len(manifest['files']),
            'source_members': len(observed), 'downstream_patches': manifest['patches'],
            'source_rpm_sha256': digest(rpm), 'network_requests': 0,
            'upstream_scripts_executed': 0, 'runtime_bytes_changed': False,
            'windows_companion': windows,
            'public_redistribution_legal_guarantee': False}


if __name__ == '__main__':
    print(json.dumps(verify(), indent=2))
