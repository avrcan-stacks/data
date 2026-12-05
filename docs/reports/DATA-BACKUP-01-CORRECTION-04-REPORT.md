# DATA-BACKUP-01-CORR-04 — diagnostic allowlist

**R2 CORRECTED — PENDING FINAL REVIEW AND CI**

- Authorization: [Issue #2](https://github.com/avrcan-stacks/data/issues/2).
- Existing draft: [PR #3](https://github.com/avrcan-stacks/data/pull/3), unchanged.
- Worktree: `/tmp/data-backup-01-worktree`; branch: `feature/data-backup-01`.
- Verified starting HEAD: `d75a98ff243132eeaec8e2bfbab5c0497150f3e8`; starting worktree clean.
- Exact implementation correction commit SHA: `c904af06c56365193ab918e0a25acf9ba7440ab7`.
- This report is added in a separate local documentation commit so it can record the exact implementation SHA. Its own SHA is supplied in the completion response; it does not change the tested code.

## R2 root cause

The fixture forwarded the last nonempty stderr line after replacing selected environment values. Replacement depended on variable names matching `PASS|KEY|SECRET|TOKEN|CREDENTIAL` and values having at least four characters. Short values, fragments of multiline values, credentials under other names and exception details could pass through. Truncation bounded output length without preventing disclosure.

## Allowlist design

Only the synthetic fixture changes. `worker_diagnostic()` returns one of 14 predefined category strings for exact known worker messages, or a predefined empty/unknown category. It accepts a single optional trailing LF, matching the worker's `print()` output. It does not strip arbitrary whitespace or select a last line. Prefixes, suffixes, extra lines, tracebacks, control characters, unknown exception details, non-text inputs and oversized messages return `UNKNOWN_WORKER_DIAGNOSTIC`. Empty or absent stderr returns `NO_WORKER_DIAGNOSTIC`.

The categories identify repository/archive identity problems, encryption/version mismatches, invalid archive metadata or members, Borg create/extract warnings/errors and the known `KeyError` failure. Lookup returns fixture-owned constants; no stderr substring is interpolated, and no environment lookup or redaction is needed.

`worker_failure()` preserves numeric exit codes, including negative signal statuses. An unexpected non-integer status gets the constant `unknown`. Action labels come from the fixed create/extract mapping. Archive labels come from the seven exact names used by this fixture (`data-daily-20250101T000000Z` through `data-daily-20250101T000006Z`). Unknown labels become `unknown-action`/`unknown-archive`. Worker stdout is never included. Thus output consists of fixed text, validated fixture identifiers, an integer process status and a constant diagnostic category.

The production diagnostic handling, backup, recovery, retention and scheduling implementation and workflow requirements are unchanged.

## Regression coverage

The baseline suite passed all 58 tests before modification. All 55 tests outside the three obsolete diagnostic tests remain unchanged. The three diagnostic tests were strengthened to assert exact constant output instead of permitting redacted or truncated arbitrary text; 11 additional tests bring the complete suite to 69. No test is skipped and no unrelated assertion is weakened.

Coverage includes:

- Synthetic secrets of lengths one, two and three, alone and embedded in messages.
- Multiline synthetic credentials and individual leaked fragments.
- Credentials under arbitrary environment variable names, including ordinary path settings.
- Unknown exception names/messages and traceback-like content.
- Unexpected stderr before/after a known message, including the former known-last-line case.
- NUL, ANSI escape, CR, tab, backspace, DEL and Unicode control/separator characters.
- Empty/absent stderr, whitespace-only stderr, non-text stderr and up to one million characters of stderr.
- All 14 recognized messages, with and without one LF, plus strict rejection of modified forms.
- Generic unknown fallback, independent of the environment.
- Exact full failure messages, validated action/archive names, rejection of injected labels, numeric exit statuses and non-integer status fallback.

The shared unknown-case assertion checks both the category and the entire failure message for exact equality. This prevents arbitrary stderr or stdout from being reflected in a prefix, suffix or supposedly sanitized diagnostic.

## Actual local verification

Commands ran from `/tmp/data-backup-01-worktree`, using synthetic values and disposable repositories only.

| Command/check | Actual result |
| --- | --- |
| Baseline `python3 -m unittest discover -s data-backup/tests -v` | 58 tests, 13.622 s, OK; no failures/errors/skips. |
| Corrected `python3 -m unittest discover -s data-backup/tests -v` | **69 tests, 13.533 s, OK**; no failures/errors/skips. Host Borg 1.2.0. |
| Real disposable Borg 1.2.0 scenario | **PASS**, exit 0. |
| Real disposable Borg 1.2.8 scenario | **PASS**, exit 0. |
| `python3 -m compileall -q data-backup` | Passed, exit 0. |
| `bash -n data-backup/tests/systemd-ci.sh` | Passed, exit 0. |
| `/tmp/db01-shellcheck/usr/bin/shellcheck data-backup/tests/systemd-ci.sh` | Passed, exit 0 (existing extracted ShellCheck 0.8.0). |
| Existing `rhysd/actionlint:1.7.9` container, `-shellcheck= .github/workflows/data-backup.yml` | Passed, exit 0; shell script checked separately above. |
| `systemd-analyze verify data-backup/systemd/*.service data-backup/systemd/*.timer` | Exit 0; host warning about unrelated `/lib/systemd/system/snapd.service` key `RestartMode`. Initial sandbox invocation emitted socket permission warnings; read-only verification outside that restriction also exited 0. No units started or modified. |
| `systemd-analyze calendar` for all four timer schedules | All parsed successfully, exit 0. |
| `git diff --check` | Passed. |

Both Borg runs used the existing local `data-backup-test-borg` images, UID/GID `1001:1001` with `USER` and `LOGNAME` set to `data-backup-ci`, `HOME=/tmp`, no network, no capabilities, no-new-privileges and a read-only non-recursive fixture bind. No image was rebuilt or pulled. The fixture verifies the real Borg version before proceeding.

Exact integration command, run once for each `VERSION` value `1.2.0` and `1.2.8`:

```bash
docker run --rm --pull=never --network=none --cap-drop=ALL \
  --security-opt=no-new-privileges --user 1001:1001 \
  --env USER=data-backup-ci --env LOGNAME=data-backup-ci --env HOME=/tmp \
  --mount type=bind,src=/tmp/data-backup-01-worktree/data-backup,dst=/fixture,readonly,bind-recursive=disabled \
  "data-backup-test-borg:$VERSION" /usr/bin/python3 -B \
  /fixture/tests/synthetic_borg.py --expected-version "$VERSION"
```

Key output:

```text
Ran 69 tests in 13.533s
OK
Borg fixture identity: uid 1001, user data-backup-ci
PASS Borg 1.2.0: repokey-blake2, locked identity, replacement rejection, extraction, 13 historical archives preserved, 5 managed archives removed
Borg fixture identity: uid 1001, user data-backup-ci
PASS Borg 1.2.8: repokey-blake2, locked identity, replacement rejection, extraction, 13 historical archives preserved, 5 managed archives removed
```

Local logs: `/tmp/db01-corr04-unittest.log`, `/tmp/db01-corr04-borg-1.2.0.log`, `/tmp/db01-corr04-borg-1.2.8.log`, `/tmp/db01-corr04-systemd.out`, `/tmp/db01-corr04-systemd.err`.

Hosted CI is pending for this local correction. The hosted-only systemd runtime fixture was not activated locally; it requires a fresh GitHub-hosted VM. PostgreSQL/full recovery scenarios were not rerun for this diagnostic-only correction. The complete local unittest suite and both requested real Borg scenarios were run.

## Changed files

- `data-backup/tests/synthetic_borg.py`: constant diagnostic classification and fixture identifier validation.
- `data-backup/tests/test_borg_fixture.py`: stricter diagnostic assertions and new regressions.
- `docs/reports/DATA-BACKUP-01-CORRECTION-04-REPORT.md`: this report.

## Production checkout preservation

Read-only checks before and after the implementation correction found identical production checkout state at `/opt/stacks/data`:

```text
git rev-parse HEAD
bc191c45f0fbe06de1e4485b8ed6ebe30c1a185b
git symbolic-ref HEAD
refs/heads/main
git status --porcelain=v1
 M docker-compose.local.yml
 M docker-compose.yml
git diff --binary | sha256sum
fe171b02685e789a6a4453a52010d948c2351cf558c3d7d65c58d0a43bdb3a53  -
sha256sum docker-compose.yml docker-compose.local.yml
763e1a75563a5f66a1117c5273327652f5f06557b0a6bf671d8908d53e4b1995  docker-compose.yml
7d804b01b1e1fd751139e5fc751e231c1ec72152c2c54889794a7df77ebf4617  docker-compose.local.yml
```

The two Compose modifications predate this task. No production data paths were read or modified. No production backup, restore, retention, scheduling, credential or service operation occurred. No push, merge, deployment, new issue, branch or PR occurred. Commits are local to the existing feature branch.

`DATA_BACKUP_NOTIFICATION_DEDUPLICATION`, `DATA_BACKUP_INVENTORY_DRIFT_RETRY`, `DATA_BACKUP_LOCAL_RETENTION` and `DATA_BACKUP_REMOTE_RETENTION` all remain `disabled`. Their example configuration and implementation defaults are unchanged.
