# Recovery and operations draft — HOLD

This document is incomplete and is **not an authorization to install or operate the service**. The production recovery verifier, tablespace mapping, retention guard, and full validation are not complete. Do not rely on this draft to restore a production cluster without a separately reviewed, specific recovery plan.

## Prerequisites and custody

Record the expected repository ID, backup archive name, PostgreSQL and extension image versions, database list, owners, role memberships, database and object grants, collations, and tablespace mapping. Verify sufficient free space for encrypted archive retrieval, extracted logical dumps, all restored databases, WAL, indexes and temporary files. Use a disposable recovery host and dedicated storage; keep the affected production cluster and all previous backups untouched. Independent custody of both the Borg recovery key and passphrase remains unverified. Confirm retrieval and decryption access independently, using secure channels, before any disaster. Never record the passphrase, role password hashes, or decrypted globals in logs or Git.

The repository is encrypted with repokey BLAKE2b. Recovering it requires both the repository key material and passphrase; custody and disaster retrieval must be verified outside the source host. The `/root/.config/borg-postgres/passphrase` source is not independent custody. Potential previous passphrase exposure must be resolved or explicitly accepted by the owner. Rotation is a separate task.

## First-backup acceptance and monitoring

After separate activation and live-backup authorization, first verify repository identity, three source cluster versions, database discovery including non-connectable exclusions, successful dumps, manifest verification, archive creation and full readback. A `CAPTURE_COMPLETE` marker establishes only local capture; an offsite marker establishes only archive readback, not recoverability. Confirm delivery of a test email to an explicitly configured recipient and independently watch journald, last-local and last-offsite timestamps, recent failures, capacity, integrity and restore timestamps. Monitoring reports absent or stale verification timestamps. The default local thresholds are 26 hours for backup, eight days for integrity and 32 days for restore; calibrate to actual runtime and incident response.

Persistent systemd timers can catch missed scheduled activations but do not retry an execution that fails because the shared lock is held. An operator must investigate the logged failure and determine whether an authorized manual retry is appropriate. A backup may be stale even while the host, systemd or notification channel is down; independent monitoring is still needed.

## Retention and historical protection

The approved policy is 7 daily, 4 weekly, 12 monthly and 3 yearly under `data-daily-`, plus the last three successful local daily sets. Preserve all 13 historical archives indefinitely and all historical local backups and failed staging. A disposable mixed repository test now executes scoped deletion and verifies historical IDs remain unchanged, but production retention is **not implemented or approved for activation**. The experimental helper rejects the production repository ID and supports only disposable local repositories. Before future activation require a reviewed namespace and full immutable historical-ID inventory, shared-lock and race tests, a fail-closed candidate review, independent restore evidence, and separate owner authorization for production pruning. Never run prune, compact, delete, or repair as part of this order.

## Disaster, individual database, and cluster recovery

1. Establish incident authority, preserve the affected source, and provision a separate recovery host and empty storage with no production application networks, bind mounts, credentials, or published ports. Use version-compatible images with the required PostGIS, vector, vchord, and pg_cron binaries. Ensure no scheduled jobs can launch and prove isolation before processing dumps.
2. Verify repository identity, select an approved archive, extract it to a private, capacity-checked location and verify all SHA-256 manifest entries. Do not treat archive listing or a checksum as proof of recoverability.
3. Review the globals export and establish a conflict-free bootstrap administrator. Role exports include sensitive password hashes. Create a reviewed mapping from each non-default source tablespace to an empty isolated target location before executing any restore; never replay source paths on another host without this mapping. The required automatic mapping is not implemented.
4. Restore global roles and grants, then each selected database with version-matched tools and `--exit-on-error`. An individual-database restore also needs its owning and referenced roles, tablespaces, database creation attributes and grants. A whole-cluster restore must additionally handle existing `postgres` and template databases, shared objects and role conflicts. The current implementation does not automate or fully validate these cases.
5. Compare source inventory and restored owners, memberships, database/object ACLs, extensions and versions, schemas, representative data and application-specific checks. Disable and inspect restored jobs, especially pg_cron, before any application network is connected. Record failures and evidence; never label a recovery successful if any required check was skipped. Historical PostGIS strict restores failed for two databases and must be investigated without silently filtering errors.
6. Application cutover, connection of recovered services, credential changes and any cleanup require their own incident authorization and reviewed rollback plan. No production recovery has been tested by the synthetic checks.

## Installation and rollback status

Installation is blocked until the code, configuration, local and hosted tests, recovery verifier, monitoring, retention design and security gates pass independent review. The unit files are version-controlled examples only; none is installed. A future authorized installation must use root-owned private paths, a configured email recipient and secure Borg passphrase source, verify static units and runtime behavior in isolation, then obtain explicit owner activation approval. Back up existing unit/configuration files before changing them.

If a future authorized deployment must be rolled back, stop and disable only the newly installed timers and services, verify no backup process holds the shared lock, and restore the previously recorded unit/configuration versions. Preserve all backup staging, archives, existing historical backups and credentials. Do not perform production pruning or delete data as a rollback shortcut.

## Other risks

The single offsite repository is not append-only. A daily interval targets roughly a 24-hour recovery point only when jobs succeed; missed runs, cross-database snapshot skew, and outages prevent a guaranteed bounded RPO. No WAL archiving or PITR is implemented. Plaintext local staging, shared-host capacity and PostgreSQL snapshot I/O require review.
