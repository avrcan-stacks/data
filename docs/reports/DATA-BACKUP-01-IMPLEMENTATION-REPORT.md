# DATA-BACKUP-01 implementation report

Status: **HOLD — incomplete; do not install, activate, or deploy.**

## Baseline and production safety

Issue #2 and its Q-01–Q-26 decisions were read; it had no comments. Verified GitHub main and local `origin/main`: `219a1a9547823e230516dedcbe91dc1035b7e974`. The pre-existing isolated worktree `/tmp/data-backup-01-worktree` is on `feature/data-backup-01`; the baseline is unchanged. The production checkout was at `bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b`, one commit behind, with modifications to `docker-compose.yml` and `docker-compose.local.yml`. It was not switched, reset, pulled, stashed, or edited. Implementation SHA: **not available; implementation incomplete**. Any intermediate commit must not be mistaken for an implementation-complete commit.

No production backup, production dry-run, production-data restore, Borg operation on the production repository, production prune, systemd installation, timer activation, credential rotation, production database modification, container restart, push, PR, merge, or deployment was performed. Synthetic tests created new containers with `--network=none` and tmpfs PGDATA, and removed those generated containers; they did not attach production volumes or networks.

## Work delivered in this iteration

- `data-backup/capture.py`: experimental local discovery, version checks, global role dump, per-database logical dumps, extensions and tablespaces inventory, `pg_restore --list`, manifest, capacity estimate, retained failure staging, local completion marker.
- `data-backup/offsite.py`, `backup.py`: experimental Borg identity check, zstd archive, extraction and checksum comparison, locking, last-success status and configurable email failure notification. Success is not a recovery claim.
- `data-backup/integrity.py`: shared-lock weekly integrity-check command. It has not been run on production.
- `data-backup/retention_plan.py`: disposable-local-only, ID-checked, read-only Borg retention planning. No production pruning or local retention is implemented.
- `data-backup/systemd/`: daily and weekly service/timer definitions, not installed or enabled. `data-backup.env.example` contains a recipient key only.
- `data-backup/tests/`: mocked failure injection, disposable Borg repositories and an optional network-isolated synthetic three-version PostgreSQL test.
- `.github/workflows/data-backup.yml`: CI for compile and synthetic tests; no production credentials/access. `data-backup/README.md` documents status and risks.

## Decision traceability (partial)

| Decisions | Current evidence and remaining work |
|---|---|
| Q-01 | Daily 03:00 UTC timer exists; uninstalled. |
| Q-02–Q-04 | Three-version discovery and dumps implemented and exercised with synthetic containers; full production configuration compatibility and completeness review pending. |
| Q-05 | `pg_dumpall --globals-only` implemented. Restore of globals, ownership and ACL equivalence is not implemented or validated. |
| Q-06 | No production downtime or production operation performed. |
| Q-07–Q-08 | Fixed repository and ID, zstd,3, BORG_PASSCOMMAND and SSH BatchMode in experimental offsite path; tested only against disposable local Borg. |
| Q-09–Q-12 | Policy passed to read-only disposable-local Borg planner; production retention implementation and validation remain incomplete. |
| Q-13 | Disposable test with 13 synthetic historic archives shows names and IDs unchanged by dry-run; production archive identifiers were not inspected in this work. |
| Q-14 | Last-three local retention not implemented. |
| Q-15 | SHA-256 manifest and readback verification implemented; synthetic tests only. |
| Q-16 | Integrity command and weekly timer implemented; no production check, last-success tracking or complete failure-notification integration. |
| Q-17 | Monthly isolated restore verification not implemented. Basic synthetic restores do not meet this decision. |
| Q-18 | Daily and weekly systemd units exist; monthly units missing; none installed. |
| Q-19 | Backup, offsite and integrity commands use the same supplied flock path; restore and retention locking not implemented. |
| Q-20 | Commands emit JSON on stdout/stderr for journald when run as services; operational monitoring and missed-execution detection incomplete. |
| Q-21 | Backup failure notification supports configurable recipient and detects sendmail failure; integrity/restore notification and delivery configuration remain incomplete. |
| Q-22 | Daily/weekly timers set `Persistent=true`. Lock-conflicted runs fail without an automatic retry. |
| Q-23 | Archive prefix `data-daily-` implemented. |
| Q-24 | Disposable planner restricts Borg matching to the namespace; production pruning implementation remains disabled. |
| Q-25 | No credential read for reporting, rotation, or modification. Exposure and custody risks remain open. |
| Q-26 | WAL/PITR not implemented; daily backups do not guarantee bounded RPO or cross-database atomic consistency. |

## Actual checks

- `python3 -m unittest discover -s data-backup/tests -v`: **21 tests passed** in 10.545 seconds, including synthetic unit and Borg integration tests.
- `python3 data-backup/tests/synthetic_postgres.py`: PostgreSQL 19, 16 and 18 each passed a network-isolated synthetic dump/restore and one-row check. Roles, ownership, permissions, cron behavior, tablespaces and production datasets were not verified.
- Disposable Borg test: 13 synthetic historical plus nine daily archives; dry-run left all archive names and IDs unchanged. Separate disposable Borg test created and read back an archive, checked SHA-256, and rejected an incorrect ID. Exit code 1 warning handling was mocked.
- `systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer` exited 0 but printed repeated `connect() failed: Operation not permitted` and an unrelated host snapd `RestartMode` warning; unit verification is therefore limited. No unit was installed.
- GitHub-hosted CI is configured and **pending**, not passed. ShellCheck is unavailable locally; code is Python rather than shell.

## Remaining implementation blockers

The missing work is engineering work, not a pending owner approval: implement and validate the isolated monthly restore mechanism (including role/ACL/owner, extensions, tablespaces, representative data and prevention of all scheduled jobs), monthly units, production-safe historical-ID-guarded remote retention and last-three local retention, comprehensive monitoring of missed/failed executions and both verification timestamps, complete failure notifications, installation/recovery/rollback runbooks, and required end-to-end and failure-injection tests. Verify production fit without performing forbidden production operations. Address capture inventory races, secure staging and state path ownership/permissions, capacity and archive failure handling, and safe retry semantics in review. Complete decision traceability and final implementation commit only once all required work passes.

## Production release gates

Independent review and green GitHub CI; verified retention namespace and historical archive protection; configured and tested email; independent recovery-key and passphrase custody; resolve or explicitly accept past passphrase-exposure risk; separately authorized live backup and isolated restore; separately authorized production activation. Append-only protection, single offsite repository, absent PITR and lack of cross-database atomicity remain documented risks. No successful recovery is claimed.

## Continuation after WIP commit e3eeade

Status remains **HOLD**. This section supersedes earlier statements that no local retention code or synthetic deletion test exists.

- `retention.py` implements an experimental local last-three helper. It checks private staging, success markers, duplicate names and every candidate manifest before any deletion; failed staging and unrelated historical directories are preserved. It is not connected to production scheduling or authorized production activation. A separate disposable-`/tmp` helper refuses the production repository ID and performs Borg prune only against a synthetic local repository.
- The disposable mixed-repository test now performs actual pruning and compares every synthetic historical name and ID afterward. Local tests remove two of five synthetic completed sets, preserve three, failed staging and unrelated historical directories, and fail closed for an invalid or nonlatest run. These tests do not establish production historical-ID protection or concurrent production retention safety.
- `monitor.py` evaluates local backup, offsite, integrity and restore success timestamps, failed execution status, and capacity. Backup and integrity now record success/failure status; an hourly monitoring unit and configurable notification path were added. Restore success/failure generation and complete independent alerting remain missing. Notification transport and its failures were mocked in tests.
- `tests/synthetic_recovery.py` created isolated fresh synthetic sources and targets for PostgreSQL 16, 18 and 19; created and extracted a disposable Borg archive; restored globals and a database; and checked role restoration, database and table owners, connect/schema/table privileges, pgcrypto, a schema and three representative rows. All three versions passed. This is a synthetic rehearsal, not the monthly verifier. It does not cover custom tablespaces, `pg_cron`, all database variants, failure cleanup or production recovery.
- `RECOVERY-DRAFT.md` records operational steps and unresolved installation, recovery and security prerequisites; it is not an approved or complete production runbook.
- Latest `python3 -m unittest discover -s data-backup/tests -v`: **26 tests passed** in 12.701 seconds. This includes the original 21 tests. Static `systemd-analyze verify` returned 0, with 254 sandbox connection failures and one unrelated host snapd warning on stderr; this is not runtime validation. GitHub-hosted CI is pending.

Outstanding implementation remains the actual monthly verifier and timer, safe tablespace mapping, pg_cron/scheduled-job suppression checks and full catalog/data comparisons; a production-safe remote historical-ID guard and lock/race handling; integration of local retention only after the current complete success; integrity/restore notification and state end-to-end coverage; full unattended monitoring and retry handling; completed production runbooks; and remaining synthetic end-to-end/failure tests. There is no external authorization blocker for this engineering work. Neither synthetic evidence nor static unit checks establish production recoverability or readiness.
