# DATA-BACKUP-01-CORR-03 targeted CI remediation report

**CI CORRECTIONS COMPLETE — PENDING HOSTED VERIFICATION**

- Owner decisions: [Issue #2](https://github.com/avrcan-stacks/data/issues/2) · Draft: [PR #3](https://github.com/avrcan-stacks/data/pull/3)
- Branch `feature/data-backup-01`. Baseline `219a1a9547823e230516dedcbe91dc1035b7e974`. Reviewed parent `7ceeb60dfe5bb1af5ddcd0090f462d8e2c457536`. Tested code commit `b56be4cc0e24cd808c913c660c9dda72af55a064`. A separate commit adds this report.
- Scope: findings R1–R3 from the third independent review. No pipeline redesign and no new features. The R4 and R5 policies are unchanged and remain disabled.

## R1 — Borg integration matrix failure

**Hosted evidence.** The push run [47530065505](https://github.com/avrcan-stacks/data/actions/runs/47530065505) and the pull-request run [47530069421](https://github.com/avrcan-stacks/data/actions/runs/47530069421) failed in all four `borg` jobs. Each job passed its rejection cases, then exited 1 on the first valid `borg_bound.py create`. The fixture discarded the worker's stderr.

**Reproduction.** The test used the local `data-backup-test-borg:1.2.0` and `:1.2.8` images and the hosted `docker run` options: `--network=none --cap-drop=ALL --security-opt=no-new-privileges`, with the read-only non-recursive fixture bind. It ran under the numeric user `1001:1001`, the hosted runner UID, and under `4242:4242`. Neither UID has a passwd entry in the image. `USER` and `LOGNAME` were unset and `HOME=/`. The unmodified fixture failed the same way on both versions and both UIDs.

**Original sanitized worker error.** On Borg 1.2.0 and 1.2.8, the worker stderr was `KeyError` and the exit status was 1. `getpass.getuser()` in the same container raised `KeyError 'getpwuid(): uid not found: 1001'`.

**Confirmed root cause.** On a successful create, Borg 1.2's `Archive.save()` records `'username': getuser()` (`borg/archive.py`, line 617 in 1.2.0). `getpass.getuser()` checks `LOGNAME`, `USER`, `LNAME` and `USERNAME`, then falls back to the password database. Docker sets none of those variables, and the runner UID is not in the image's `/etc/passwd`. Because the error is a `KeyError`, not a `RuntimeError`, `borg_bound.py` reports only its type name. Two controls confirmed the cause on both versions: UID 1001 with explicit `USER`/`LOGNAME`, and UID 65534 (`nobody`, which has a passwd entry). Both created the archive successfully. The earlier local acceptance used UID 65534, which hid the defect. Production runs as root under systemd, so the production path is not affected.

**Correction.** The workflow keeps the runner's own non-root UID/GID. It now asserts `id -u` is not 0 and passes `--env USER=data-backup-ci --env LOGNAME=data-backup-ci --env HOME=/tmp`. `synthetic_borg.py` refuses to run as root. Before any Borg operation, it resolves the user name and stops with a named cause if it cannot. The production Borg identity, version and encryption checks are unchanged.

## R2 — Fixture diagnostics

`synthetic_borg.py` now raises an assertion naming the action, archive, exit status and the worker's last non-empty stderr line. It does this for both unexpected failures and unexpected rejection results. Before the line is reported, the value of any environment variable whose name contains `PASS`, `KEY`, `SECRET`, `TOKEN` or `CREDENTIAL` is replaced with `[redacted]`, and the line is truncated to 300 characters. `borg_bound.py` already limits its own output to fixed messages or exception type names. Rerun in the original failing environment, the corrected fixture reports `borg_bound create data-daily-20250101T000000Z failed (exit 1): KeyError` without the passphrase.

## R3 — Recovery supplementary group

Running as root, the verifier created the managed scratch directory with group 0 and passed `--group-add 0` to the recovery container. This was not required: the container only needs a group that can write to the sticky mode-1770 bind.

**Correction.** When the new, empty, verified scratch directory belongs to group 0 and the verifier is root, `container_group()` assigns `nogroup` (65534). It does this with a single non-recursive `chown` that does not follow symlinks, before any container is created, and checks the result. A non-root verifier keeps its own group. A non-root verifier whose scratch directory belongs to group 0 is refused. The isolation check also rejects a created container whose `HostConfig.GroupAdd` includes `0` or `root`. The private mode-0700 parent still blocks host access. The writer and cleanup containers share the same options, and cleanup is unchanged.

## Changed files

- `.github/workflows/data-backup.yml`
- `data-backup/recovery.py`
- `data-backup/tests/synthetic_borg.py`
- `data-backup/tests/test_borg_fixture.py` (new)
- `data-backup/tests/test_recovery.py`
- `docs/reports/DATA-BACKUP-01-CORRECTION-03-REPORT.md` (this report)

## Regression tests

Ten tests were added. No existing test was removed, skipped or weakened.

- `test_borg_fixture.py`:
  - last-line diagnostic with exit status
  - redaction of passphrase, passcommand and token values
  - bounded empty and oversized output
  - refusal to run as root
  - named failure for an unresolvable numeric UID
  - acceptance of an explicit `LOGNAME`
- `test_recovery.RecoveryGroupTests`:
  - a root-owned group-0 scratch directory is reassigned to 65534
  - a failed reassignment is rejected
  - non-root scratch is unchanged, and non-root group 0 is refused
  - a container with group 0 is rejected and removed by ID

## Local results

All commands ran from `/tmp/data-backup-01-worktree`.

| Check | Result |
| --- | --- |
| `python3 -m unittest discover -s data-backup/tests -v` as UID 1001 with `USER`/`LOGNAME` (host Borg 1.2.0) | **58 tests OK**: 58 `ok`, 0 skipped, failed or errored. The 48 previous tests are included. The same suite also passed as root. |
| `compileall`, `bash -n`, ShellCheck 0.8.0, `git diff --check`, actionlint on the workflow | Passed |
| `systemd-analyze verify` on all units and timers, plus `systemd-analyze calendar` on all four schedules | Exit 0; all schedules parsed |
| `synthetic_postgres.py` and `synthetic_recovery.py` as UID 1001 with the Docker socket group only | 3 version smoke scenarios passed. Cleanup of UID 999 mode-0700 directories passed on success, failure, container stop and SIGTERM. Combined reserve was rejected before extraction. A reserve violation during `pg_restore` cleaned up. **9 databases on PostgreSQL 16, 18 and 19 verified.** No containers or scratch were left behind. |
| `synthetic_borg.py`, Borg **1.2.0** and **1.2.8**, UID 1001 with no passwd entry, exact workflow command | `PASS` on both: `repokey-blake2`, locked identity, replacement rejection, extraction, 13 historical archives preserved, 5 managed archives removed |
| Same, without `USER`/`LOGNAME` | Stops with `uid 1001 has no resolvable user name; set USER and LOGNAME or use an account with a passwd entry (KeyError)` |
| Same, as UID 0 | Refused: `run the Borg integration fixture as a non-root user` |
| Disposable root smoke test of `managed_storage` and `isolated` with the approved PostgreSQL 19 image ID | Scratch directory gid 65534, mode 1770. `GroupAdd ['65534']`. Container groups `999(postgres),101(ssl-cert),65534(nogroup)`, without group 0. `initdb` and a UID 999 tablespace directory succeeded. Scratch and containers were removed after success and after an injected failure. |

The root smoke test is not part of CI, because hosted recovery deliberately runs without root. It is a script in a disposable directory. For each of the two modes, it opens `recovery.managed_storage` and `recovery.isolated` with `recovery.IMAGES['postgres']`. It then checks the scratch group, `docker inspect` `GroupAdd`, the output of `id` inside the container, `initdb`, and a mode-0700 tablespace directory, and confirms that the scratch directory and container are gone afterwards. The local PostgreSQL fixture images were used as already built. No image was rebuilt, because these tags are the verifier's approved image IDs on this host.

## Remaining limitations

- Hosted CI has not run on the corrected revision. Pushing, re-review and green hosted checks are pending.
- The Borg matrix tests disposable local repositories only. It does not establish compatibility with the live Storage Box.
- The root-path group change is verified locally. Hosted recovery covers only the non-root path, by design.
- A root verifier now relies on `nogroup` (65534) being an unprivileged group in the approved images, as it is in the Debian-based images verified here.
- Earlier documented limits still apply:
  - a single offsite repository without append-only protection
  - plaintext local staging
  - no PITR or cross-database atomic snapshot
  - reserve checks poll every 100 ms
  - SIGKILL or a daemon outage can leave scratch for inspection

## Policies and defaults

`DATA_BACKUP_NOTIFICATION_DEDUPLICATION`, `DATA_BACKUP_INVENTORY_DRIFT_RETRY`, `DATA_BACKUP_LOCAL_RETENTION` and `DATA_BACKUP_REMOTE_RETENTION` all remain `disabled` in `data-backup.env.example`. Their code defaults are unchanged. R4 (reminder interval) and R5 (retry policy and staging growth) await separate owner approval.

## Production preservation

The production checkout is still at `bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b`, with only the original two Compose modifications:

- `docker-compose.yml` `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995`
- `docker-compose.local.yml` `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617`

The worktree's `origin` is the production checkout path, so nothing was pushed. No production backup, restore, Borg operation, dry-run, prune, credential change, systemd activation, database change, merge or deployment took place. Every Borg and PostgreSQL operation used disposable repositories, containers and synthetic data.
