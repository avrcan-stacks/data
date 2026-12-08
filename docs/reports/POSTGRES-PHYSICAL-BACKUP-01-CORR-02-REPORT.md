# Physical backup CORR-02 completion

The corrections address all five findings from Issue #2 comment 7466726292 on the authorized local branch, above candidate 28a40d591b8423c2efc6704c4defa1a4e368354a and main e567910ab785b8fb2224b6558535f6796a502ac5.

- F-01 / PC-01–02. Admission requires exactly boolean True. Cleanup requires exactly integer zero. Invalid samples deny success, cleanup always runs, and failed cleanup records HOLD. An active operation exception survives as exception context when cleanup also fails.
- F-02 / PC-03. Identical receipts require an operator-owned regular file with mode 0600 and one link. Retry checks inode identity and syncs the file and parent directory before success. Repeated sync failure retains HOLD. Conflicts remain errors.
- F-03 / PC-04. The existing pinned Borg 1.2.0 matrix environment now executes the physical fixture. Its step applies to the 1.2.0 matrix entry for both existing event triggers. The 1.2.8 entry retains its compatibility fixture. Failure propagates through the required job.
- F-04 / PC-05. The original symlink case now proves a valid baseline payload passes, replaces only the image with a symlink, and asserts the intended unsafe-file rejection.
- F-05 / PC-06. The runbook assigns destination containment and mount safety to the separately reviewed extraction adapter and documents callback, durability and hosted coverage contracts.

PC-07–09 validation uses synthetic callbacks and disposable repositories. All 187 original test methods are retained, with five additional regression methods covering invalid pre/post samples, numeric 2/9, bool/int ambiguity, callback exceptions, cleanup errors, operation exception context, repeated receipt sync failure, successful durable retry, symlinks, hardlinks, modes and conflicts. The original startup/ledger/lock/retry tests remain active. The first 192-test run exposed a new test expectation error for valid cleanup zero. That expectation was corrected.

Commands used include pinned-venv unittest discovery, system Python synthetic_physical_custody.py, ShellCheck on the workflow shell runners, compileall with external bytecode storage, YAML parsing, bash -n for every workflow shell block and git diff --check. Final counts and commit identity are recorded in the Issue #2 completion comment.

Changed paths comprise physical ledger.py, borg_proof.py and RUNBOOK.md, the workflow, test_physical_review.py, new test_physical_corr02.py and this report. Reviewed diff contains source, tests and sanitized documentation.

PC-10 boundaries remain in force. Hosted CI and a fresh review remain pending. The local Borg fixture used a disposable local transport and synthetic credentials. Production Docker integration, live archive operations and new custody verification were outside these checks. Existing historical uncertainty about Borg create status, sampled integrity and three uncovered Stay databases remains. Existing evidence and owner-attested custody PASS retain their prior scope.
