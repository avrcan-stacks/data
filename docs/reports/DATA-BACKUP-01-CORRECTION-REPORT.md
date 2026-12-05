# DATA-BACKUP-01-CORR-01 correction report

**CORRECTIONS COMPLETE — PENDING INDEPENDENT REVIEW AND HOSTED CI**

- Owner decisions: [Issue #2](https://github.com/avrcan-stacks/data/issues/2)
- Existing draft: [PR #3](https://github.com/avrcan-stacks/data/pull/3)
- Feature branch: `feature/data-backup-01`
- Verified baseline: `219a1a9547823e230516dedcbe91dc1035b7e974`
- Original implementation: `3f07023eaac7449f26cf36c0e9dd98de4f1644f4`
- Reviewed parent: `ac97b81e5539b6a641004717fab329c01492b9ef`
- Correction implementation commit: `7bd9992679c9f701a1435ec6454ecf19c7112362`. A separate evidence commit records this exact code commit.

The starting worktree was clean, the expected baseline was an ancestor of the reviewed HEAD, and GitHub's draft matched that HEAD against the same baseline. The [push run](https://github.com/avrcan-stacks/data/actions/runs/47516128583) and [PR run](https://github.com/avrcan-stacks/data/actions/runs/47516196294) failed on the reviewed parent. Both recovery jobs passed. Both systemd jobs reached the catch-up and retry success assertions, then failed when `reset-failed` encountered an unloaded unit. These are historical outcomes. GitHub has no run for the local correction commit.

## Finding reconciliation

The independent review listed seven findings without IDs. The identifiers follow its original order and preserve the original severity and source.

| Original finding | Severity | Root cause | Corrective implementation | Regression and actual result | Remaining limitation |
| --- | --- | --- | --- | --- | --- |
| 1 — systemd-ci.sh:72 | P1 | The timer service could unload after stopping the timer, so resetting that service aborted the fixture before the ordinary-failure test. | A known past one-shot schedule exercises catch-up. A synchronized lock holder exposes exit 75 and its notification before release. A separate unit tests ordinary exit 1, no retry and one email. The script removes the timer service before the second test and asserts it is no longer loaded. Cleanup exposes unexpected errors. | `bash -n` and ShellCheck 0.8.0 passed. Static production units passed parser checks. Corrected runtime assertions are pending hosted CI because the local systemd bus is unavailable. | End-to-end runtime assertions require a GitHub-hosted manager. |
| 2 — capture/offsite/recovery reserve | P1 | Independent checks could consume the reserve on a shared filesystem. | `capacity.py` combines demands by filesystem. Capture budgets both copies, checks actual readback size and estimates extraction plus peak restored-cluster footprint. The verifier binds only a new empty scratch directory so the exact database-write filesystem is observable. Writer checks run before, during and after subprocesses. A reserve violation stops the writer and unwinds the isolated resources. | Tests for shared and separate filesystems, insufficient storage, concurrent consumption that stops a real fixture process, and interrupted extraction passed. The full encrypted recovery suite passed using the scratch bind. | Checks use 100 ms polling and a 1 GiB margin. Concurrent unrelated writes, kernel writeback and estimates prevent an absolute guarantee without quotas or dedicated storage. |
| 3 — offsite/recovery Borg identity | P2 | IDs were queried independently from the operations that created or extracted content. | The locked Borg worker validates the repository ID inside create and returns the created ID from that manifest while still locked. Readback and recovery validate the expected archive ID under the extraction lock, enforce a regular-file/directory archive tree and return the ID actually read. | Disposable repository test rejected the wrong repository for create and extract, and rejected an archive replaced under the same name before extraction. No files appeared in the target after either rejection. The encrypted integration fixture passed. | An authorized external writer can still remove a verified archive after the lock is released. The offsite repository is not append-only. |
| 4 — capture/evidence consistency | P2 | The post-capture check considered only names and whether connections were allowed. Globals and catalogs were read in separate sessions. | Record database OIDs and compare in-memory catalog fingerprints before discovery and after all captures. The fingerprint includes database identities and ownership, roles, membership, role settings, parameter grants, and tablespaces. It does not persist the password catalog or digest. Drift fails before the local success marker. | The injected catalog-change test rejected the stage before success. The normal three-version capture passed with reconciliation enabled. | Separate sessions and database snapshots cannot detect a change fully reverted between observations or supply a cross-database atomic snapshot. |
| 5 — local retention | P2 | A top-level device check did not protect mounted children. Interrupted recursive deletion could leave a partially deleted stage with a success marker. | Open canonical directories by file descriptor, validate trusted ancestry, ownership, file type and Linux mount IDs, and check regular completion markers. Move verified deletion candidates to a private, journaled quarantine before recursion. Resume checks the saved inode and mount before deleting. | Tests rejected simulated nested mounts, a FIFO marker and symlink. Real disposable deletion preserved unrelated paths, failed staging and the latest three sets. Interrupted deletion removed a disposable file, then resumed only in quarantine. | Linux mount and file-descriptor semantics are required. The shared lock coordinates maintenance processes. Retention remains disabled by default. |
| 6 — recovery ACLs and extensions | P2 | Evidence omitted RLS enforcement and policy definitions. Fixtures lacked PostGIS and VectorChord data. | Compare RLS and force-RLS flags and policy role/command predicates. Add PostGIS in a nondefault schema with geometry data, vector and VectorChord on PG18, and an RLS policy. Retain the ownership, role, ACL, tablespace, data and scheduled-job checks. | Docker recovery passed for nine databases across 16, 18 and 19. The fixture verified RLS evidence, extension schemas and versions, representative geometry/vector values and cron isolation. | Representative/catalog checks do not replace application-specific recovery or a full comparison of all rows. |
| 7 — monitor internal alerts | P3 | Invalid configuration and missing storage could fail outside the notification path. | Resolve thresholds inside the guarded path. Emit a persistent `last-monitor-failure.json` and one structured alert attempt for execution failures, including transport failure details. | Tests passed for invalid configuration, missing storage, notification failure without recursion, staleness and capacity warnings. The synthetic transport test also passed. | Confirm actual delivery and external heartbeat monitoring separately at release. |

## Local verification and production release

- `python3 -m unittest discover -s data-backup/tests -v` passed **44 tests, zero failures**. All 36 original tests remained in discovery.
- `python3 data-backup/tests/synthetic_postgres.py && python3 data-backup/tests/synthetic_recovery.py` passed three version-specific smoke scenarios and the encrypted nine-database recovery scenario.
- `python3 -m compileall -q data-backup`, `bash -n data-backup/tests/systemd-ci.sh`, `/tmp/db01-shellcheck/usr/bin/shellcheck data-backup/tests/systemd-ci.sh`, and `git diff --check ac97b81e5539b6a641004717fab329c01492b9ef..HEAD` passed. ShellCheck was extracted to temporary storage.
- `systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer` exited 0 with 250 sandbox connection denials and a host snapd `RestartMode` warning. `systemctl --user show-environment` failed with `Failed to connect to bus: Operation not permitted`. No local or production systemd units were started.
- Production HEAD remained `bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b` and the Compose modifications matched the original hashes: `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995` for `docker-compose.yml` and `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617` for `docker-compose.local.yml`.

The 26 decisions in the [implementation report](DATA-BACKUP-01-IMPLEMENTATION-REPORT.md) remain in scope. Production release still requires independent review and green hosted CI on the corrected SHA, confirmation of email delivery and the 13 production historical archive IDs, independent recovery-key and passphrase custody, explicit resolution or acceptance of exposure risk, and separate authorization for live backup, isolated production-data restore, activation and retention. The single offsite repository, absent append-only protection, plaintext local staging, and no PITR or cross-database atomic snapshot remain documented constraints.

No push, GitHub mutation, production backup, restore, Borg operation, pruning, credential change, deployment or merge took place during remediation.

## Changed paths from the reviewed HEAD

- `data-backup/RUNBOOK.md`
- `data-backup/backup.py`
- `data-backup/borg_bound.py`
- `data-backup/capacity.py`
- `data-backup/capture.py`
- `data-backup/evidence.py`
- `data-backup/monitor.py`
- `data-backup/offsite.py`
- `data-backup/recovery.py`
- `data-backup/retention.py`
- `data-backup/tests/synthetic_recovery.py`
- `data-backup/tests/systemd-ci.sh`
- `data-backup/tests/test_capacity.py`
- `data-backup/tests/test_capture.py`
- `data-backup/tests/test_local_retention.py`
- `data-backup/tests/test_monitor.py`
- `data-backup/tests/test_offsite.py`
- `data-backup/tests/test_recovery.py`
- `docs/reports/DATA-BACKUP-01-IMPLEMENTATION-REPORT.md`
- `docs/reports/DATA-BACKUP-01-CORRECTION-REPORT.md`
