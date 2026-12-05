# DATA-BACKUP-01-CORR-02 remediation report

**HOLD — the separate second independent review was unavailable.** Implementation and local acceptance passed for the five findings supplied in the remediation request. Independent review of the corrected code and hosted CI on that revision are pending.

- Feature branch `feature/data-backup-01` in `/tmp/data-backup-01-worktree`.
- Verified baseline `219a1a9547823e230516dedcbe91dc1035b7e974`, reviewed parent `059e6a90396ee2634569579001f3fbac3694f525`, and tested code commit `5857495a9d08ee5321a9b8def83f0516823aec46`.
- Issue #2 supplies the owner decisions. PR #3 remains a draft at the reviewed parent. Its description records the prior seven findings and both hosted failures. The N1–N5 text came from the remediation request. GitHub returned no submitted reviews, inline review threads or PR conversation comments. [Owner decision record](https://github.com/avrcan-stacks/data/issues/2) · [Draft PR and review evidence](https://github.com/avrcan-stacks/data/pull/3)
- The clean starting worktree was on the specified branch and HEAD. `git merge-base 219a1a9547823e230516dedcbe91dc1035b7e974 HEAD` returned that baseline. The worktree Git directory is in `/tmp/data-backup-01-repository`. `git remote get-url origin` returned `/opt/stacks/data`.

## Prior hosted runs

Both runs used `059e6a9`. Their synthetic jobs passed 44 tests and logged persistent catch-up, lock contention notification, a successful retry, unit unloading and ordinary exit-1 failure with one notification and zero restarts. The three PostgreSQL smoke scenarios passed on both runs. The full recovery job stopped after PostgreSQL 19 when the runner's recursive cleanup could not traverse `recovery-space-0000` and could not change its mode. PostgreSQL 16 and 18 were still pending in those full-recovery attempts. [Push run](https://github.com/avrcan-stacks/data/actions/runs/47518361079) · [Pull request run](https://github.com/avrcan-stacks/data/actions/runs/47518365653)

## Findings

| Finding | Correction and local result | Remaining limit |
| --- | --- | --- |
| N1 — recovery cleanup | Each cluster gets a fresh scratch bind beneath a mode-0700 parent. The sticky bind grants only the scratch group access. Cleanup removes the writer by full container ID before running a disposable helper with the same PostgreSQL user, same immutable image and exact bind. The helper has no network or capabilities, excludes submounts, and unlinks symlinks without following them. The host checks scratch identity and removes only the empty directory. SIGTERM and SIGINT defer during acquisition and Docker teardown. The regression demonstrated host-side `shutil.rmtree` failing on UID 999 and mode 0700, then verified cleanup on success, failed recovery, unexpected container stop and SIGTERM while preserving an unrelated sentinel. A unit test verifies that a cleanup error is reported alongside the original restore error. Root and non-root smoke coverage passed. | Requires a local Linux Docker daemon with nonrecursive binds and compatible UID/GID mappings. SIGKILL, daemon outage or host loss can leave scratch to inspect. |
| N2 — disaster recovery | The runbook gives a signed Ubuntu package acquisition path, checks both Borg CLI and Python versions, documents the `repokey-blake2` matrix, and provides receipt, SSH identity, repository identity, archive identity, version, reserve, manifest and completion preflights. It gives exact locked extraction and full verifier commands. The local Borg 1.2.0 fixture exercises the guarded version and encryption gate using the packaged implementation. | Independent custody, SSH negotiation with the Storage Box, and production-data recovery require separate approval and validation. |
| N3 — Borg integration | Signed Ubuntu packages `1.2.0-1ubuntu1.22.04.1` and `1.2.8-1` ran in pinned official Ubuntu images with network disabled. Both created encrypted disposable repositories, enforced repository IDs under lock, checked archive IDs from Borg and the worker, extracted bytes, rejected same-name replacement and exercised real guarded retention. Each retained 13 protected archive IDs and an unrelated archive and removed exactly five managed archives. The 1.2.8 test explicitly exercised rejection by the production-version gate. | The matrix tests separate disposable local repositories. It establishes no expanded production support and makes no live Storage Box compatibility claim. |
| N4 — notification deduplication | Q-21 authorizes configurable failure email. Implemented an opt-in 24-hour limit for repetition of the same delivered condition, with immediate first and changed-condition submission and reminders on later failing checks. Per-job private, atomically written fingerprints survive process restarts. Tests verified reminders, reset after success, fail-open behavior on unsafe state, observable transport errors, and continued exit-1 and failure records. | The 24-hour production interval awaits owner approval. The option defaults to disabled. Actual delivery remains a release gate. |
| N5 — inventory drift | Catalog reconciliation mismatches have a dedicated exception and structured event. The opt-in daily job makes at most four attempts 15 minutes apart, with the lock released while waiting and reacquired before each attempt. Drift never reaches archive or retention. The default is one attempt. A later lock conflict ends the bounded batch with exit 1, and an initial lock conflict still takes the existing systemd exit-75 path. Tests confirmed four attempts at the documented interval, one attempt for permanent errors or with retry disabled, preserved success state, retained failed dump files and notification on every unsuppressed failure. | Production timing awaits owner approval. Retry is disabled by default. A drift fully reverted between catalog observations may escape detection. |

## Revalidation of earlier findings

| Original finding | Evidence |
| --- | --- |
| 1 — systemd fixture | Both reviewed hosted runs reached all runtime checkpoints. Static unit and timer checks, ShellCheck and workflow validation passed locally for the correction. Runtime on the corrected SHA remains a hosted check. |
| 2 — reserve enforcement | In the full encrypted scenario the synthetic capacity probe let archive extraction and peak restore each fit separately and rejected their combined demand on one filesystem. Injected disk pressure during a real `pg_restore` aborted recovery and removed scratch. The full nine-database restore then passed with a nonzero reserve. Existing separate-filesystem and running-writer termination tests passed. |
| 3 — repository and archive identity | Both real Borg versions passed mismatched repository, mismatched archive and replaced archive checks. The full recovery rejected a bad receipt manifest fingerprint. |
| 4 — capture consistency | The reconciliation test failed the changed inventory before `CAPTURE_COMPLETE` and kept the staged dumps. The full version-matched capture passed. |
| 5 — safe local retention | Existing tests passed for nested mounts, a FIFO marker, symlink rejection, resume from quarantine and preservation of failed or unrelated stages. |
| 6 — recovery ACLs and extensions | UID 65534 restored nine databases across PostgreSQL 16, 18 and 19 from an encrypted archive. Database and object owners and ACLs, membership, RLS policy, extension versions and schemas, representative data, and mapped tablespaces matched. PostGIS geometry and VectorChord data passed. Restored pg_cron definitions were present, with no scheduler workers or test-job writes. |
| 7 — monitor internal alerts | Missing storage and invalid configuration still reported one structured notification attempt and persisted monitor failure. Synthetic transport failure was visible. Staleness and capacity warning tests passed. |

## Local commands and results

From `/tmp/data-backup-01-worktree`, the Python suite passed **48 tests, zero failures or skips** in 13.324 seconds. `git diff --check`, workflow validation with Actionlint, the runbook Bash parse and Python compilation passed.

```bash
/usr/bin/python3 -m unittest discover -s data-backup/tests -v
/usr/bin/python3 -m compileall -q data-backup
bash -n data-backup/tests/systemd-ci.sh
/tmp/db01-shellcheck/usr/bin/shellcheck data-backup/tests/systemd-ci.sh
awk '/^```bash$/{code=1; next} /^```$/{code=0} code' data-backup/RUNBOOK.md | bash -n
git diff --check
docker run --rm --pull=never --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges --user=65534:65534 \
  --mount "type=bind,src=$PWD/.github,dst=/fixture,readonly,bind-recursive=disabled" \
  rhysd/actionlint:latest /fixture/workflows/data-backup.yml
systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer
for timer in data-backup/systemd/*.timer; do
  systemd-analyze calendar "$(sed -n 's/^OnCalendar=//p' "$timer")"
done
systemctl --user show-environment
```

Static systemd verification exited 0 with 250 sandbox connection denials and one warning about the host snapd unit. All timetable expressions parsed. The local systemd user bus returned `Operation not permitted`. No production or local systemd unit was started. Hosted CI must rerun the disposable runtime check for catch-up, lock retry and ordinary failure.

The four PostgreSQL Docker scenarios passed on Engine 29.10.1. The host verifier used UID/GID 65534 and supplemental group 999 for the Docker socket. A separate disposable UID 0 smoke check initialized PostgreSQL 19 and removed a UID 999 tablespace and its scratch directory.

```bash
setpriv --reuid=65534 --regid=65534 --groups=999 \
  env -i PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin TMPDIR=/tmp \
  bash -c 'id; /usr/bin/python3 data-backup/tests/synthetic_postgres.py && /usr/bin/python3 data-backup/tests/synthetic_recovery.py'
```

```text
PASS PostgreSQL 19: synthetic dump and restore, 1 row
PASS PostgreSQL 16: synthetic dump and restore, 1 row
PASS PostgreSQL 18: synthetic dump and restore, 1 row
PASS uid 65534 cleanup of uid 999 mode-0700 PGDATA and tablespaces on success, failure, container stop and SIGTERM
PASS combined extraction and restore reserve rejected on one filesystem before extraction
PASS reserve violation during pg_restore cleaned staging and database scratch
PASS uid 65534, PostgreSQL 16, 18, 19: 9 databases, roles/membership, ACLs, owners, extension/schema/data, remapped tablespaces, inactive cron
```

Both disposable Borg jobs passed. The Docker builds resolved the official Jammy and Noble base images to digests `b000e69a50ff940390233025e7a337fb8469b509e2334fa4d018ac30f3e18cdb` and `562111b88caa79c71391c0c4d3c2114a7d5c35915c20561fd893cb1e07929e6b`. The workflow pins those digests.

```bash
(
  cd data-backup/tests
  docker build --build-arg UBUNTU_IMAGE=ubuntu:22.04 --build-arg BORG_PACKAGE=1.2.0-1ubuntu1.22.04.1 \
    --build-arg BORG_VERSION=1.2.0 -t data-backup-test-borg:1.2.0 -f Dockerfile.borg .
  docker build --build-arg UBUNTU_IMAGE=ubuntu:24.04 --build-arg BORG_PACKAGE=1.2.8-1 \
    --build-arg BORG_VERSION=1.2.8 -t data-backup-test-borg:1.2.8 -f Dockerfile.borg .
)
for version in 1.2.0 1.2.8; do
  docker run --rm --pull=never --network=none --cap-drop=ALL --security-opt=no-new-privileges \
    --user=65534:65534 --mount "type=bind,src=$PWD/data-backup,dst=/fixture,readonly,bind-recursive=disabled" \
    "data-backup-test-borg:$version" /usr/bin/python3 -B /fixture/tests/synthetic_borg.py --expected-version "$version"
done
```

## Hosted checks and production restrictions

The corrected workflow runs Python, shell and disposable systemd checks, four PostgreSQL scenarios with the full recovery explicitly non-root, and both encrypted Borg matrix entries. No hosted run exists for the corrected SHA.

Production HEAD remained `bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b` and both original Compose modifications matched their starting SHA-256 hashes. The local and remote retention defaults are disabled, and `/etc/data-backup.env` was absent. The production repository, database, credentials and service configuration were outside the test scope. All backup, restore and retention exercises used disposable fixtures. The existing remote, issue and PR were read only.

- `docker-compose.yml` — `763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995`
- `docker-compose.local.yml` — `7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617`
