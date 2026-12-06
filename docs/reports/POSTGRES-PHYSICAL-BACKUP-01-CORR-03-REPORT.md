# POSTGRES-PHYSICAL-BACKUP-01-CORR-03 completion report

## Scope and provenance

Implemented the authorized fixture-only correction on `fix/pg16-physical-backup-review-corr`. The reviewed parent was `fbd9ad0b231f69824420533d840fdf82238ff056`, tree `e84c5cddf9ef41653dc08de77a59c6646e5cfd07`, parent `28a40d591b8423c2efc6704c4defa1a4e368354a). The worktree was clean before the change. Origin is `avrcan-stacks/data`; current `main` is the required `e567910ab785b8fb2224b6558535f6796a502ac5`.

## Correction

In `data-backup/tests/synthetic_physical_custody.py`, added fixed synthetic `USER=data-backup-ci` and `LOGNAME=data-backup-ci` to the fixture's explicit environment allowlist. The fixture still uses `patch.dict(os.environ, env, clear=True)`, so arbitrary host variables remain excluded. No production backup code, CI permissions, passwd database, or workflow security settings changed.

Before this change, the exact fixture under UID/GID 1001 with no passwd entry failed in Borg 1.2.0 `getpass.getuser()` with `KeyError: getpwuid(): uid not found: 1001`. The execution stopped during archive creation before export-key verification and the negative cases.

## Local verification

System Borg is `borg 1.2.0`, Debian package `1.2.0-1ubuntu1.22.04.1`.

- UID 0: `/usr/bin/python3 -B <snapshot>/data-backup/tests/synthetic_physical_custody.py` exited 0 and printed `Borg 1.2.0 synthetic exported-key probe PASS`.
- UID/GID 1001: verified `getent passwd 1001` returns no entry. Ran `setpriv --reuid=1001 --regid=1001 --clear-groups --no-new-privs env -i PATH=/usr/bin:/bin HOME=/tmp USER=data-backup-ci LOGNAME=data-backup-ci LC_ALL=C.UTF-8 /usr/bin/python3 -B <snapshot>/data-backup/tests/synthetic_physical_custody.py`. It exited 0 with the same PASS result.
- Both runs use the fixture's temporary local Borg repository and local test transport. They verify physical archive creation, exported-key verification and expected rejection of wrong archive ID, wrong member digest and wrong passphrase.
- This reproduced the hosted numeric identity and the required no-passwd condition. It did not run inside Docker, so the complete pinned container restrictions were not recreated.
- From the candidate source snapshot, Python 3.10.12 with pglast 8.9 ran `python -B -m unittest discover -s data-backup/tests -v`: **192 tests passed, zero skips**, 13.578 seconds. All 192 existing methods were preserved.
- `compileall`, `bash -n` on both relevant shell runners, ShellCheck 0.8.0 on both runners, and `git diff --check` passed.

## FC-01–08 disposition

- FC-01: clean worktree, expected candidate/tree, branch, remote and upstream baseline verified.
- FC-02: fixed synthetic identity variables added only to the fixture allowlist.
- FC-03: real Borg 1.2.0 fixture passed as UID 0.
- FC-04: real Borg 1.2.0 fixture passed as UID/GID 1001 without a passwd entry, including all negative custody scenarios.
- FC-05: all 192 tests passed with pglast 8.9 and no skips.
- FC-06: compile, shell syntax, ShellCheck and diff checks passed. Container-level parity was not run.
- FC-07: this sanitized report is committed and published in Issue #2.
- FC-08: no push, PR, merge, or production maintenance performed. Issue #2 remains open. Hosted CI remains pending separate authorization.

Prior F-01, F-02, F-04 and F-05 review results remain scoped to their reviewed parent. Prior 336-file evidence and Dell custody verification were not repeated.
