# ADR 0047: Durable global-start manifest and interruption of queue creation

Status: accepted, 29.09.2026, M05b.2b.

Legacy /start rescanned on every attempt and committed successive
files without an operation identity. A lost response made it impossible to distinguish
completed files from new ones. A stop could overtake a slow scan,
which would then continue adding jobs.

We persist a durable manifest (V17) before the first job. Subsequent small steps
process one item using the shared prepare/publish and change_job.
Import/job and the item result are atomic; an individual source error is
an explicit outcome, while an infrastructure failure preserves the ability to continue.
The snapshot includes membership, job identity/revision, and source and
project hashes. Secrets and content do not enter the manifest.

Stop also covers pending manifests and advances a global fence for
starts still scanning sources. Preparation outside a transaction does not
grant permission to publish a job after stopping. A valid retry of an interrupted
operation returns interrupted without creating further jobs.

We introduce neither a second executor nor automatic manifest continuation
after restart. The UI explicitly drives steps after ACK and, after an unknown
outcome, stores the ID for manual continuation. Previously committed jobs
may already be running. This is a partially completed operation with durable
progress, not a promise of one transaction for all files.

Dry-run remains a separate parsing operation without writes or providers.
The cost of extra HTTP requests buys short transactions, preparation limited
to one file, and clear stopping/recovery.
Maximum manifest: 10000 files. Job configuration is created in the step,
with validation repeated before publication; an existing job's snapshot on
resume is not replaced with current settings.

Contract: [QUEUE_STARTS](../development/QUEUE_STARTS.md). Retention: M05b.3.
