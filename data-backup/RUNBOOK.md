# DATA-BACKUP-01 operator runbook

## Installation, configuration, and first acceptance

These procedures are for separately authorized release and incident operations. Implementation review, green GitHub CI, verified historical archive protection, notification delivery, and the custody gates below precede production activation.

### Evidence V2 release sequence

1. Review the exact candidate independently, including the semantic adapter, owner repair allowlist, image custody and synthetic failure results.
2. Obtain green hosted CI on that exact candidate SHA, including the runtime systemd check.
3. Obtain separate merge authorization, then merge the reviewed candidate.
4. Verify post-merge CI on the resulting SHA.
5. Obtain separate installation authorization and record the previous code, service configuration and immutable image policy. Keep all four timers inactive and both retention flags disabled.
6. Obtain separate authorization to run one new production V2 capture. Discover the current production inventory independently, recording all connectable databases and the explicit exclusion. The prior 39-database count is historical.
7. Verify the encrypted Borg archive, locked full readback, receipt, format marker and pinned manifest. Preserve the 13 protected archive identities and existing daily archive.
8. Obtain separate authorization for a full isolated verifier run against that new receipt and current inventory.
9. Require strict restore and V2 evidence PASS for every expected database, matching globals, extension and scheduler checks, and successful cleanup. Keep the receipt and matching report private. A successful upload and readback certify archive integrity.
10. Obtain separate timer activation authorization after complete recovery acceptance and the monitoring and custody gates.
11. Obtain separate retention activation authorization and reconcile the protected archive inventory and retention safeguards independently.

### Installation procedure

1. Review the approved implementation revision and image IDs. Install Python 3.10+, Docker, Borg client 1.2.0 for the existing Storage Box, and a configured sendmail-compatible executable. Keep the existing SSH alias, pinned host key and root-only `/root/.config/borg-postgres/passphrase` source. The expected repository is `ssh://storagebox/./backups/postgres/repository`, ID `0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b`, repokey BLAKE2b. Confirm the ID and encryption mode during the separately authorized first backup. Never initialize a replacement repository at that URL.
2. Stage the reviewed code in the service path `/opt/stacks/data/data-backup`. Record previous unit and configuration versions. Create private root-owned directories `/var/lib/data-backup`, `/opt/stacks/data/backups/data-daily`, and `/opt/stacks/data/backups/data-backup-scratch` with `install -d -m 0700`. Leave historical directories untouched. The lock is `/run/lock/data-backup.lock`. Use the same inode and path for every operation and never remove the file while an operation might hold it.
3. Install a root-owned 0600 `/etc/data-backup.env` using the example. Set an explicitly approved email recipient and an absolute sendmail-compatible transport path. Test submission and confirm delivery with the recipient out of band. Keep both retention options disabled for initial acceptance. Set local and remote warning and reserve thresholds in bytes. The default free-space reserve is 80 GiB on each target filesystem, plus a 1 GiB reaction margin. The backup estimates twice the discovered source sizes for logical output and budgets staging and readback together on shared filesystems. It checks the reserve before and during writers and checks the actual stage size before readback. The Storage Box preflight budgets the entire stage plus 20 GiB by default using `df -m`. The capacity probe uses the documented Storage Box SSH command. [Hetzner capacity documentation](https://docs.hetzner.com/storage/storage-box/available-disk-space/)
4. Stage the reviewed images and per-cluster image policy using the [recovery image procedure](#recovery-images-and-offline-custody). Use a Linux Docker Engine with `bind-recursive=disabled`. The verifier budgets archive extraction plus the original conservative largest-cluster estimate of twice the captured cluster size and 1 GiB. It enforces the reserve during each writer. Each database gets a fresh scratch bind beneath the private verifier-owned parent. On teardown Docker removes the writer by ID. A short-lived network-disabled container running as the same PostgreSQL user removes the contents of that exact bind. The host removes only the empty directory. A reserve violation stops the writer and triggers the same teardown. A cleanup failure stops the campaign and identifies the disposable resources for separately authorized inspection. [Docker bind mount options](https://docs.docker.com/engine/storage/bind-mounts/#recursive-mounts)
5. After separate authorization to install units, copy the versioned services and timers to `/etc/systemd/system`, run `systemd-analyze verify /etc/systemd/system/data-backup*.{service,timer}`, and run `systemctl daemon-reload`. Keep timers disabled during first acceptance. After authorization for a live first backup, start `data-backup.service` once. Inspect `journalctl -u data-backup.service`, the local success timestamp, and `last-success.json`. Check database count, explicit exclusions, archive ID and size, execution time, and the archived manifest fingerprint. After the separately authorized isolated production restore, start `data-backup-restore.service` once and review the recovery receipt and every row in `last-restore-report.json` for the same archive ID. Resolve any error. Historical strict restore exceptions for `farma_db` and `mozzart_db` require specific investigation if reproduced. Do not waive strict errors to mark acceptance successful.
6. Only after explicit production activation approval, enable and start `data-backup.timer`, `data-backup-integrity.timer`, `data-backup-restore.timer`, and `data-backup-monitor.timer`. Check `systemctl list-timers 'data-backup*'` and verify the configured schedules and alert destination.

## Evidence formats and verification

Evidence V1 is the original inventory and checksum manifest without a format marker. Its reader preserves the established CHECK syntax and catalog-proven explicit-default ACL comparisons. A definition difference requiring historical bindings remains failed with `insufficient_historical_semantic_evidence` when the diagnostic spelling can be recognized. V1 source bindings cannot be recreated from a recovery target or from today's application database. The approved historical archive and its receipts retain their original format and integrity pins.

Evidence V2 adds the canonical manifest member `EVIDENCE-FORMAT.json`, cluster-level version flags and a mandatory database envelope in `inventory.json`. Every envelope matches the database name, exact source PostgreSQL version, dump member, byte size and SHA-256 from the authenticated manifest. The receipt carries the version. Duplicate JSON keys, unknown versions, unbound dumps, missing fields or contradictory markers end verification. Never edit a stored archive, receipt or checksum to override an evidence result.

The semantic adapter compares PostgreSQL 16, 18 and 19 on supported Linux/amd64 datum layouts, with an exact `server_version_num` match between source and recovery. Install the matching immutable recovery image before admission. OIDs are resolved to qualified identities independently on each server. Resolved operators, routine definition fingerprints, type and cast evidence, constraint flags and links, index properties and predicate, trigger mode and execution fields, dependencies, and named and database-default collation evidence all participate. The comparison preserves casts and permits the two display forms of the verified implicit-capable builtin binary `varchar` to `text` relabel with identical operands, output typmod and collation. Unsupported catalog and node forms fail closed. See the [schema and phase results](../docs/reports/DATA-BACKUP-03-FINAL-CORRECTION-REPORT.md).

Each database dump uses `pg_dump --snapshot` in the same exported repeatable-read snapshot imported by the read-only local catalog and bounded row evidence queries. The exporter lives through dump completion. Evidence sessions fix `search_path`, string, time and numeric rendering settings. The capture checks a local schema witness after dumping and reconciles cluster-wide catalogs separately. Per-database snapshots are independent. Sequence state, external data, filesystem-backed runtime objects, and cluster globals lack the same MVCC guarantee. A snapshot-time witness only detects relevant changes visible at its reconciliation boundaries. Arrange a period without concurrent DDL if the capture rejects catalog drift. Review the staging and readback size budget after introducing V2 catalog evidence.

Recorded and actual source collation versions are separate fields. A stale historical source produces `source_collation_version_mismatch`. Different recovery collation provider, configuration, determinism or version evidence produces `recovery_collation_evidence_differs`. Review the source version and locale before authorizing a new capture. Collation refresh, index maintenance and PostGIS upgrades have separate approval and validation procedures.

### Faithful PostGIS member recovery

After strict restore into a managed recovery target, the PG16.13 verifier can transfer the three reviewed `public` members `spatial_ref_sys`, `geometry_columns` and `geography_columns` under PostGIS 3.4.3 or 3.6.2. It verifies the captured owner, recovered bootstrap owner, roles and exact dependency scope, and uses typed table and view owner statements in one transaction. Parent transfers carry the supported dependent objects and rewrite the affected owner grantors. Exact archived grantees, privileges and grant options are required. The transaction verifies resulting object evidence, role graph, extension membership, sampled application rows and effective privileges. V2 supplies an independent source effective-privilege and dependency profile for this scope. V1 requires the archived explicit ACL and preserved roles to establish the corresponding privileges. A discrepancy rolls back the transaction and the database remains failed. Treat an unsupported owner, extension member or grant chain as an incident requiring separate review.

## Retention activation

- **Policy.** Keep seven daily, four weekly, twelve monthly, and three yearly Borg archives in `data-daily-YYYYMMDDTHHMMSSZ`. The code uses Borg 1.2 UTC retention buckets. Keep the latest three completed local sets in the dedicated staging root. Preserve failed staging and unrelated local directories.
- **Historical inventory.** In a later authorized review, reconcile a read-only Borg archive listing with the 13 historical archives. Record the exact archive name → full ID mapping as root-owned, mode-0600 JSON in a private directory. Review it independently against migration records and retain an independent copy. An incomplete list, changed ID, malformed daily name, checkpoint, or daily archive without a matching verified receipt blocks deletion. Resolve interrupted uploads manually under separate authorization and preserve evidence.
- **Local retention.** Only after separate authorization set `DATA_BACKUP_LOCAL_RETENTION=enabled`. The daily service runs local retention under the same lock only after offsite readback and durable success reporting. If a valid candidate's manifest fails or the latest completed directory cannot be established, retention stops before deletion. Retention rejects symlinks, special files, and nested mounts, including bind mounts on the same device. Eligible older directories are renamed into a private quarantine with durable inode receipts before deletion. A later successful run can resume an interrupted quarantine cleanup without recognizing the incomplete directory as a successful backup. Review `last-local-retention-success.json` or `last-local-retention-failure.json` and journal output.
- **Remote retention.** The following command plans under an exclusive Borg lock. It must only be run with fresh authorization covering production repository access. Do not enable a timer. Review the plan before any apply operation.

```bash
/usr/bin/python3 /opt/stacks/data/data-backup/guarded_prune.py \
  --historical /var/lib/data-backup/protected/historical.json \
  --state-dir /var/lib/data-backup --lock-file /run/lock/data-backup.lock
```

After separate production-pruning approval, use the same command with `--apply` and the explicitly set `DATA_BACKUP_REMOTE_RETENTION=enabled` environment setting for that invocation. Candidate checks and deletion run together under the same Borg repository lock and commit in one transaction. Reconcile all 13 historical IDs and nonmatching archives after the run. The procedure does not compact or repair the repository. A remote or local error preserves historical data and requires operator investigation.

## Disaster preparation and key custody

Obtain incident authorization and preserve the affected source, credentials and historical backups. Use a disposable recovery host with sufficient independent storage. Recover the reviewed repository ID, SSH host fingerprint, independent Borg key export and passphrase from their designated custodians. Verify both custody paths from a separate endpoint, including retrieval and an approved decryption check. Keep recovery key and passphrase separately in owner-approved custody. Do not print the files, include hashes from role dumps in incident logs, or store secrets in Git. Resolve or formally accept potential previous passphrase exposure. Rotation is a separate task.

### Borg client and compatibility

Use the **Borg 1.2.0** CLI and the Borg 1.2.0 Python module from the same package for recovery of the approved Storage Box repository. It uses Borg 1.x `repokey-blake2` encryption and requires the repository key and its passphrase. The guarded worker checks repository encryption and identity within the extraction lock.

| Client package | Verified disposable `repokey-blake2` operations | Approved Storage Box recovery |
| --- | --- | --- |
| Ubuntu 22.04 `borgbackup=1.2.0-1ubuntu1.22.04.1` | Locked create and extract with the version and encryption gate enabled, archive replacement rejection, historical protection and scoped retention | Supported client. Storage Box access and custodial recovery require separately authorized verification. |
| Ubuntu 24.04 `borgbackup=1.2.8-1` | Locked create and extract, archive replacement rejection, historical protection and scoped retention using a disposable repository | The guarded Storage Box path rejects this client version. |

Each integration run creates its own repository. Borg 2 and other client versions are outside the verified matrix.

Provision a fresh Ubuntu 22.04 LTS recovery host or VM with official signed Ubuntu repositories and `jammy-updates` Universe enabled. Install the tested package and verify both entry points. If that package is unavailable, obtain it and its dependencies through an approved mirror of the signed Ubuntu archive, or use a previously verified recovery host image. Stop if APT authentication fails or either version check fails. [Ubuntu Jammy package](https://packages.ubuntu.com/jammy-updates/borgbackup) · [Ubuntu Noble package](https://packages.ubuntu.com/noble/borgbackup)

```bash
set -euo pipefail
sudo apt-get update -o APT::Update::Error-Mode=any
apt-cache policy borgbackup
sudo apt-get install --no-install-recommends borgbackup=1.2.0-1ubuntu1.22.04.1
test "$(/usr/bin/borg --version)" = 'borg 1.2.0'
test "$(/usr/bin/python3 -c 'import borg; print(borg.__version__)')" = '1.2.0'
```

### Preflight and locked extraction

Use the newest verified receipt suitable for the incident. Independently reconcile the archive name, archive ID and manifest hash against a retained receipt. Confirm the repository URL and pinned SSH host key through the recovery custodian. Check that the selected backup includes the required PostgreSQL major versions, extensions and tablespace inventory. Provide private scratch on a filesystem with room for the archive's uncompressed size, the largest restored-cluster estimate and the configured reserve. Confirm the approved, locally available recovery image IDs if restoring databases on this host. The extraction preflight checks the reserve against the archive size under the lock.

With read access authorized, set `CODE`, `SCRATCH`, `REPO`, `REPO_ID`, `ARCHIVE`, `ARCHIVE_ID`, `MANIFEST_SHA256` and `RESERVE_BYTES` from the reviewed code, host plan and verified receipt. Use absolute paths for `CODE` and `SCRATCH`. Replace the passphrase file path with the private file issued by the custodian. Use a dedicated recovery account with a provisioned SSH alias and pinned `known_hosts` entry. If Borg reports an identity or location warning, stop and have the custodian reconcile the discrepancy.

```bash
set -euo pipefail
umask 077
export PATH=/usr/bin:/bin:/usr/sbin:/sbin
for setting in "${!BORG_@}"; do unset "$setting"; done
export BORG_RSH='ssh -o BatchMode=yes -o StrictHostKeyChecking=yes'
export BORG_PASSCOMMAND='cat /secure/private/approved-passphrase-file'
test "$(borg --version)" = 'borg 1.2.0'
test "$(python3 -c 'import borg; print(borg.__version__)')" = '1.2.0'
PYTHONPATH="$CODE" python3 - "$SCRATCH" "$REPO" "$REPO_ID" "$ARCHIVE" "$ARCHIVE_ID" <<'PY'
import json
import os
from pathlib import Path
import sys
import backup
import offsite

scratch, repo, repo_id, archive, archive_id = sys.argv[1:]
backup.private_directory(Path(scratch))
if repo != offsite.REPOSITORY or repo_id != offsite.REPOSITORY_ID:
    sys.exit('unexpected approved repository URL or ID')
if offsite.repository_id(repo, os.environ) != repo_id:
    sys.exit('repository identity mismatch')
info = json.loads(offsite.borg(['info', '--json', f'{repo}::{archive}'], os.environ))
if len(info['archives']) != 1 or info['archives'][0]['id'] != archive_id:
    sys.exit('archive identity mismatch')
PY
STAGING=$(mktemp -d -- "$SCRATCH/data-recovery-extract.XXXXXXXX")
(cd "$STAGING" && python3 "$CODE/borg_bound.py" extract "$REPO::$ARCHIVE" \
  "$REPO_ID" --archive-id "$ARCHIVE_ID" --encryption repokey-blake2 --reserve "$RESERVE_BYTES")
test -f "$STAGING/CAPTURE_COMPLETE"
PYTHONPATH="$CODE" python3 -c \
  'import capture,sys; from pathlib import Path; capture.verify(Path(sys.argv[1]))' "$STAGING"
printf '%s  %s\n' "$MANIFEST_SHA256" "$STAGING/SHA256SUMS.json" | sha256sum --check --status
```

For a complete unattended verification on a prepared recovery host, place the reviewed receipt at `$STATE/last-success.json` in a private state directory and provision the verifier's root-only passphrase source and pinned SSH configuration. Run the verifier under the same lock used by other backup jobs on that host. `IMAGES` is the absolute path to the reviewed image policy. The command performs locked extraction, image selection and comparison against the archived evidence.

```bash
/usr/bin/python3 "$CODE/recovery.py" --scratch "$SCRATCH" --state-dir "$STATE" \
  --lock-file "$LOCK" --images-json "$IMAGES"
```

## Recovery images and offline custody

`DATA_BACKUP_RECOVERY_IMAGES` accepts a regular, root-owned JSON file on the root-run verifier. The file must have exactly the keys `postgres`, `postgis`, and `immich-db`. Each value is one immutable local Docker `sha256:` ID or an ordered list of such IDs. Supply both reviewed PostGIS images for mixed inventories. Keep the approved policy with the configuration revision and record its hash. The existing built-in policy has the original single candidate per cluster. Configure the additional legacy image before verifying an archive that requires it.

The verifier checks the Docker platform and the inspected image ID, boots each locally available candidate without networking, and checks its PostgreSQL major, fresh extension defaults, fixed schemas, and prerequisites against each database's complete captured extension inventory. It chooses the first compatible image in the reviewed order and rechecks the major and defaults on the actual restore target. Legacy PostGIS 3.4.3 also requires the tested routine inventory. Different GEOS builds of the same SQL version can contain different routines. The probe checks the 15 legacy extension members and the absence of the three overlapping newer signatures on a clean installation. Missing images, missing prerequisites, unsupported combinations, and incompatible versions produce an explicit failed selection. Image probes and restore containers use `--pull=never`.

| Source cluster | PostgreSQL | Recovery candidates |
| --- | --- | --- |
| `postgres` | 19 | Approved standard PostgreSQL 19 image with the captured extension defaults and dependencies. |
| `postgis` | 16 | Approved Bookworm PostGIS 3.6.2 with the captured pg_cron, pgvector and VectorChord defaults where required. For legacy PostGIS 3.4.3, the reviewed Bullseye image retains the legacy routines and supports matching pg_cron and pgvector. Its VectorChord combination is unsupported. |
| `immich-db` | 18 | Approved PostgreSQL 18 image with matching Immich extension defaults and dependencies. |

Build the recovery candidate on a separate Linux/amd64 synthetic builder with Docker BuildKit and access to the signed Debian and PGDG indexes. Pull the approved base by digest there, reconcile its Docker ID and architecture, and run the checked-in builder. The Bullseye recipe pins PostgreSQL 16.13, the 3.4.3 script and binary packages and the required auxiliary versions. The Bookworm recipe pins the 3.6.2 script and binary packages on a separately reviewed PostgreSQL 16 Bookworm parent.

```bash
bash data-backup/recovery-images/build-postgis16.sh 3.4.3 recovery-postgis16:3.4.3
bash data-backup/recovery-images/build-postgis16.sh 3.6.2 recovery-postgis16:3.6.2
```

The public CA bundle is mounted only during the signed package retrieval step. The recipes pin the Linux/amd64 registry manifests and exact PGDG package versions. The signed Debian snapshots dated `20261204T000000Z` fix the native dependency versions. The Bookworm security snapshot uses a source-specific `check-valid-until=no` because its signed metadata expires. APT still verifies the Release signatures and package hashes. Each build reruns the dependency layer. Record the actual resulting Docker ID and selected OCI manifest, signing-key provenance, package versions and hashes, build logs, recipe revision and independent reviewer approval. Retain the reviewed image as an export with its verified hash in independent custody alongside separate backup-key custody. Load the reviewed export on the recovery host before the run and reconcile its image ID and platform again. Keep the image and locally required dependencies available offline. [PGDG archive](https://apt-archive.postgresql.org/) · [PostGIS image lineage](https://github.com/postgis/docker-postgis) · [PostgreSQL extension catalog](https://www.postgresql.org/docs/16/view-pg-available-extension-versions.html)

For a legacy archive, include the reviewed 3.4.3 candidate and replay the original dump intact. Restore archived role memberships, routine ownership and grants, tablespaces, database properties, and extension configuration. Run the same evidence checks as for any other archive. The legacy build uses a 3.4.3 library and glibc 2.31. Some archived production databases had 3.4.3 SQL, a 3.6.2 binary library, and glibc 2.36. The captured inventory cannot prove binary or libc equivalence. Treat any surviving evidence discrepancy as a failure. Extension upgrades, membership repairs, and collation remediation are separate from archive restoration. [PostGIS upgrade guidance](https://postgis.net/docs/manual-3.6/en/postgis_administration.html)

## Individual database recovery

1. Provision an empty compatible instance with network mode none, Unix sockets only, no published ports or mounts of existing host data, no application containers, and no credentials for external services. Use a reviewed image and initialize with the source bootstrap role named in `inventory.json` under `roles.bootstrap` so grantor identity is preserved. Create a separate empty maintenance database. Set `max_worker_processes=0`, `max_logical_replication_workers=0`, `cron.launch_active_jobs=off`, and `cron.max_running_jobs=0` from startup. Where needed preload only the required pg_cron or vchord library. For pg_cron set `cron.database_name` to the database being restored. Verify the effective configuration and isolation before replay.
2. Load `roles.sql` through `psql -X -w -v ON_ERROR_STOP=1` inside the isolated instance. Preserve role attributes and memberships, omitting only the exact `CREATE ROLE` for the already created bootstrap role. The verifier implements this in `prepare_target`. Remap tablespaces before replay. Use `recovery.tablespace_sql` with the reviewed `tablespaces.sql` and `tablespace_metadata` to generate mapped SQL. Create each mapped empty directory inside the disposable storage, owned by the server's OS user, then apply the generated SQL through the same strict `psql` command. Preserve tablespace names, owners, options and grants. Never replay a source location.
3. Select the matching `db-NNNN.dump` from the inventory. Restore with `pg_restore -w --exit-on-error --create -U "$BOOTSTRAP" -d "$MAINTENANCE"` using the dump on stdin inside the isolated target. For a database that already exists in this disposable target, require a clean target or deliberate, reviewed `--clean --if-exists --create` against that target. The `--create` option restores database-level ACLs and settings in addition to the database's contents. Do not run these commands against a live application instance.
4. Use the version-aware verifier to compare database identity, owner and ACLs, schema, object owners and ACLs, extension versions, tablespace assignments and representative data against the archive inventory. Use its bounded owner repair only when all archived prerequisites match. Confirm no subscription is enabled and no scheduled worker ran. Verify application-level invariants in isolation. Record the selected archive, elapsed time, verified criteria and any failure before proposing any cutover.

## Complete cluster recovery

The automated verifier uses one empty target per database, including `postgres` and connectable templates. Each target replays the same archived cluster globals and remapped tablespaces, checks them before and after the restore, then compares the selected database to its captured metadata. Clear the initialized `template1` template flag before restoring it, and verify the restored flag. The initialized system `template0` remains excluded. This provides independent per-database evidence across mixed images. A combined incident cluster requires a documented image compatible with its entire intended inventory, or separate quarantined recovery instances and a separately reviewed migration.

The monthly verifier always disposes of its target. For an incident candidate, maintain a separate quarantined recovery instance, take an independently verified backup, document application-specific cutover and rollback, and obtain separate incident authority before connecting application networks or enabling any scheduler. Prevent reuse of production endpoints, jobs or credentials before the review. Final application-level validation, cutover and any cleanup are incident actions.

## Monitoring, incidents, and rollback

- Inspect the JSON events with `journalctl -u data-backup.service -u data-backup-integrity.service -u data-backup-restore.service -u data-backup-monitor.service` and the status files in `/var/lib/data-backup`. A `CAPTURE_COMPLETE` marker certifies local dump validation only. `last-success.json` certifies offsite readback. `last-restore-success.json` records the separately verified isolated restore and archive ID. The private `last-restore-report.json` records per-database dump tokens, image IDs, extension compatibility, strict restore and evidence results, elapsed times, failure categories and cleanup. An overall PASS requires all expected databases, their globals and metadata, scheduler checks and extraction cleanup to pass. NOT TESTED identifies a stage that did not run. A failed restore or comparison may be followed by a new independent target. Cleanup, interruption or disk-reserve failure stops further attempts. Keep experimental runs in separate state directories so they cannot replace acceptance evidence.
- Backup and offsite status warn after 26 hours. Integrity and recovery warn after eight and 32 days. Capacity warnings cover local free space and the Storage Box reading from the last successful upload. Review failures newer than their corresponding success and whether the transport accepted the notification. Confirm final delivery separately. Monitor the host or heartbeat independently to detect host, timer and mail outages.
- Daily runs are scheduled at 03:00 UTC, integrity weekly on Sunday at 05:00 UTC and recovery on the first day of each month at 07:00 UTC. Persistent timers catch up one missed calendar trigger. All mutating or verification jobs share the lock. Exit 75 marks contention and permits up to four total starts in six hours with a 15-minute retry interval. Exit 1 propagates without an automatic retry. Review the holder and any missed/stale status before considering an authorized manual retry. A backup failure retains staging and never initiates retention.
- If an authorized installation must be rolled back, disable and stop only the four DATA-BACKUP-01 timers, stop the corresponding services, verify the shared lock is unheld and inspect only verifier-owned temporary resources. Restore the recorded verifier revision, systemd configuration and reviewed image policy together. Confirm the policy's images still resolve to their recorded IDs, then run `systemctl daemon-reload` and check timer state. Retain both reviewed image exports, archives, staging, receipts, credentials and recovery reports. Keep a V2-capable verifier in independent custody for any V2 archive written before rollback. Disable retention settings independently if only retention needs to be suspended.
- Capture reconciles database OIDs, ownership, connection flags, roles, membership, privileges, and tablespace metadata before and after the online operation. It can detect catalog drift that persists through a reconciliation boundary. It cannot detect a change that is fully reverted between observations. Per-database snapshots are independent. If the inventory drifts, investigate the logged failure and retry in a period without concurrent DDL.

### Proposed notification and retry policies

Both settings default to `disabled` pending owner approval of the intervals.

- `DATA_BACKUP_NOTIFICATION_DEDUPLICATION=enabled` sends the first or materially changed condition immediately. An identical condition is rate limited for 24 hours following a successful submission. The next failed run or hourly monitor check after the interval sends a reminder. A successful run clears its job's notification state. The private state directory holds mode-0600 fingerprints and timestamps per job. Transport or state failures are logged in the same event, and unsuccessful submission is eligible for another attempt on the next check. The underlying exit status and failure and staleness records continue for every run.
- `DATA_BACKUP_INVENTORY_DRIFT_RETRY=enabled` gives an explicitly detected catalog reconciliation mismatch up to four total attempts within the daily service invocation, with a 15-minute wait between attempts. Each attempt reacquires the shared lock and writes a fresh stage. Rejected stages remain for diagnosis. Previous verified archives and receipts remain available, and failure notifications and staleness monitoring continue. Final drift failure exits 1. Contention on the initial attempt still uses the existing systemd exit-75 policy. Contention during a drift retry ends that batch with exit 1. With the default setting, detected inventory drift is logged as a distinct failure with exit 1 after the first attempt.
- Reserve monitoring polls long writes at 100 ms intervals and includes an additional 1 GiB margin. Use dedicated storage or enforce filesystem quotas if the reserve must be guaranteed against unrelated writers. An independent process can allocate space between polls, and cancellation and kernel writeback take time. Capacity estimates do not guarantee that a restore will fit.
- Open release risks include the single offsite repository, absent append-only protection, plaintext local staging, unresolved credential exposure and custody, no PITR, and no atomic cross-database snapshot. Local disk and backup workload share host resources. Recovery points and duration depend on successful schedules, capacity and observed restore times.
