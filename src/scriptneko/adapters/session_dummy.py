"""Precomputed non-credential for equal-cost missing-account verification.

This is the hash of the public string ``not-a-user-credential``. It is never
stored on an account. Sessions still rejects a missing account even when this
hash matches; retaining its normal verification cost avoids a username oracle.
The dependency-policy regression must be updated if Werkzeug's defaults change.
"""

DUMMY_PASSWORD_HASH = (
    'scrypt:32768:8:1$MEhTqKRQke3549sL$'
    '0534b5336368ad4feb0d0861d4cee11c625113d81bdf1f2f72f99105006e0fac8'
    'fe806b2a210f1bc6c4fd4919be643f3e2741dd429e4c4334b7f1a8c0271ea22'
)
