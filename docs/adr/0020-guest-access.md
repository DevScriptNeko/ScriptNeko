# ADR 0020: One atomic guest-settings aggregate

## Current reading — 2026-10-27

The atomic administrator aggregate and password-work boundary remain. The final
paragraph's proposed grant version belongs to the original checkpoint. Current
guest policy changes can rotate `_guest_policy_generation` and revoke the editor
capability link in the same conditional update. Current links and their limits
are documented in [ADR 0055](0055-project-editor-capability-links.md).

Accepted 25.09.2026, M04g.

Three separate HTTP settings paths read and wrote flags independently. Setting
a password and enabling guests required two patches. Replace them with
project-ID-based GuestAccess GET/PATCH carrying the complete boolean set,
optional password and revision. Data remains in project metadata without a
new table.

Password hashing/comparison happens outside SQLite. Current administrator
authority and revision are rechecked inside the write transaction. One commit
saves every flag and the hash, or rolls everything back. The panel owns one
snapshot, blocks controls before reading/during writes and provides explicit
conflict reload.

Retry sets the desired state without receipts containing plaintext or a fast
password digest. The same password preserves its salt; a different password
rotates access. Revisions fingerprint content rather than count history. This
explicit change from the old POST and the idempotency boundaries are described
in [GUEST_ACCESS_ADMIN](../development/GUEST_ACCESS_ADMIN.md).

The six old routes and three TemplateManager facades are removed after caller
migration. Guest sign-in and other permission readers still use the same fields.
A new grant version for forcibly signing everyone out and an audit of change
ordering require separate work.
