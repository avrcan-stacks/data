# POSTGRES-PHYSICAL-BACKUP-01-REVIEW-CORR

**REVIEW CORRECTIONS HOLD — SPECIFIC BLOCKERS** · HEL1 · 2026-12-06 UTC

Evidence preservation, development corrections and inventory reconciliation are complete. No independent approved endpoint with privately provisioned credentials was available to the session. Off-host functional verification remains on HOLD. [Owner authorization](https://github.com/avrcan-stacks/data/issues/2#issuecomment-7465630104) · [Independent review](https://github.com/avrcan-stacks/data/issues/2#issuecomment-7465463509)

## Evidence preservation

- Copied all 336 regular files and six directories from `/tmp/pg16-physical-01` to `/opt/stacks/data/backups/pg16-physical-20261206T191727Z-review-corr/source/`. Checked the canonical source, root ownership and regular-file/directory types. Used an unused root-owned 0700 destination on the durable backup filesystem, outside the payload, and preserved file modes, ownership and modification times. The source remains available. The destination is gitignored and outside the effective tmpfiles rules checked for this path.
- Verified all copied files with source-generated `SHA256SUMS`. Its SHA-256 is `7fe6a5d28152fc04efd2d02431e1b78ac3fc95d55b29f1b05edcbcb47f6a0748`. The fsynced comparison matched file types, names, modes, user/group and modification times. No reboot was needed. The separate, verified correction-artifact manifest is `CORRECTION-FINAL-SHA256SUMS`, SHA-256 `2ce9a4efddae09da6f7d989728a33e85f91ae70d4d084a41a083cf23ab2b2898`.
- Claude reported 65 omitted files in the prior `control/evidence` copy. The current path comparison found 79 omissions including 15 Python bytecode files, or 64 without bytecode. The exact current set is in the protected `omissions-relative-to-original-control` register. All named omissions from the review were verified in the new copy. No historical 65-path manifest was available to reconcile the one-file count difference. The entire current source was preserved.
- The historical missing-evidence register covers earlier script revisions, failed-attempt outputs at about 20:19 and 20:20–20:22 UTC, three intermediate inspect/server-log pairs, exact exit statuses including Borg create, and terminal-only guard, lock, preflight and exit-trap output. The addendum separates surviving observations from retrospective inference. [Historical report addendum](POSTGRES-PHYSICAL-BACKUP-01-REVIEW-ADDENDUM.md)

## Procedure and tests

The dedicated local branch `fix/pg16-physical-backup-review-corr` is based on verified GitHub main `e567910ab785b8fb2224b6558535f6796a502ac5`, tree `ceea8099480d6b26e25a5e30f24420c75c0ba323`. The correction adds a physical-backup reference procedure without editing the installed release or historical report. It freezes hashed acceptance code, writes a durable per-attempt ledger, verifies actual Borg worker and child exit statuses before metadata, and separates a committed archive from a successful receipt. It requires a pinned and separately authorized read-only resume after ambiguity, and preserves strict WAL parsing, image/manifest identity, guard, isolation, slot cleanup and protected archive controls. These are development reference scripts. Future production use requires an independently reviewed frozen launch spec. [Physical backup runbook](../../data-backup/physical/RUNBOOK.md)

- The full unit suite passed **187 tests**, including eight new physical-procedure regressions, with pinned `pglast 8.9`. An initial system-Python run lacked that dependency and failed. Both attempts are retained.
- A separate disposable **Borg 1.2.0** fixture passed real worker status recording and authenticated exported-key recovery of a representative member. Its mock SSH transport spawned a local test-only Borg server. The fixture rejected mismatched passphrase, archive ID and member hash.
- Synthetic cases cover warnings, errors and interruption, metadata type failure after create, a failed receipt write and idempotent retry, namespace collisions, ledger and startup failures, changed script hashes, guard HOLD/resume, cleanup and constrained WAL verification arguments. Hosted CI and independent procedure review remain separate gates. The existing container-based integration suites and fresh live archive or restore checks were outside this run.

## Current database coverage

Bounded read-only catalog transactions at about 21:55 UTC checked the three clusters. The logical inventory's hash and size match the manifest pinned by its verified local receipt. The PG16 comparison uses the retained authenticated physical recovery database list. Coverage refers to the two specified recovery points and reflects names and PG16 OIDs. It does not imply current row contents are captured.

| Cluster | PostgreSQL | Current connectable | Dec 5 logical | Dec 6 physical | Name-level gap |
| --- | --- | ---: | ---: | ---: | --- |
| `postgis` | 16.13 | 32 | 29 | 29 | Three new Stay test databases |
| `postgres` | 19 | 6 | 6 | Outside archive scope | No logical inventory gap |
| `immich-db` | 18.7 | 4 | 4 | Outside archive scope | No logical inventory gap |
| Total | | **42** | **39** | **29 PG16** | **Three** |

All 29 captured PG16 connectable database names and OIDs match. No earlier logical database names were missing on their source cluster. One nonconnectable `template0` on each cluster is excluded from the counts. Physical `template0` appears in the historic catalog proof. PG18 and PG19 have logical coverage only in this comparison. Historical recovery and RPO limits apply as data changes between captures.

| PG16 database outside both points | OID | Owner | Bytes at query |
| --- | ---: | --- | ---: |
| `stay_final03_access_test_db` | 5034331 | `stay` | 15,916,055 |
| `test_stay_final03_access_test_db` | 5035413 | `stay` | 33,332,247 |
| `test_stay_final03_access_unit_db` | 5152344 | `stay` | 18,480,151 |

These are Stay FINAL-03 test databases based on the independent task review and test naming. The review attributes creation by the Stay role around 20:23 and 20:36 UTC. PostgreSQL's current catalog supplies ownership and OIDs, with no creation timestamps. There were no sessions against the three at sampling time and no matches in the allowlisted database-name fields of 109 running containers. The configured writers, on-demand test jobs and ephemeral lifecycle remain unconfirmed. Keep them within scope unless the owner confirms a disposable lifecycle and approves an explicit exclusion. A separately authorized fresh capture should reconcile names and owners before and after the operation, include persistent test databases, and qualify physical recovery policy independently for PG18/19 if required.

## Custody and preservation

- Three local root-owned 0600 Borg exports have a header matching the pinned repository ID. The local passphrase file, Storage Box SSH identity file and host trust file were verified by metadata. The earlier owner account of a key on Dell XPS WSL and a passphrase in a password manager remains an unverified independent custody claim. Local permissions, matching headers and historic same-host decryption cannot establish independent access.
- Privately staged the exact image export and original physical receipt with verified SHA-256s in the protected `handoff/` directory on HEL1. The image export hashes to `8d6da5fb69bd090655a70389b328c8d51ee1272800d197f37a749331dc75235e`. The OCI index, amd64 manifest, config, layers and attestations verified against pinned identity. The physical receipt hashes to `46dbf5948e0e24137f6b73379eb52146676ddeca7ebb8baa07ac5628ad2845b6`. The staged files contain no additional credential copies.
- The owner-run procedure gives exact commands for pinned SSH access under the shared lock, re-verification of the privately transferred image and original receipt, and authenticated decryption of the bounded `SHA256SUMS` member from the pinned archive using the independently exported key and hidden passphrase. The expected member SHA-256 is `38564350f36d44992c2b964addc36ea14705a433766579cae81b5a34c1c9a11c`. Credentials remain with their separate custodians. [Owner-run off-host procedure](../../data-backup/physical/RUNBOOK.md#owner-run-off-host-custody-for-pg16-physical-20261206t191727z)
- Pre/post preservation matched the historical baseline SHA-256 `32d5cc03b54ccfd493856eb4983ae0b106b0a3ec8700e58e1675e7845d42adec` for production container IDs, start times and health, production checkout and Compose, installed backup code/config/units, logical receipts and protected local archive inventory. The original physical receipt and outer manifest hashes also matched. PG16 reported zero replication slots and zero base backups in progress. The four timers were disabled and inactive, both retention flags were disabled, and lock inode `28:6` was preserved and free after cleanup. The snapshots establish local preservation. No fresh remote reconciliation was attempted.
- Production changes, new backups or restores, maintenance, collation work, pushes, merges, and deployment were outside the performed work. Issue #2 stays open. Work stopped at the pilot boundary.

## RC decision traceability

| Decisions | Evidence and state |
| --- | --- |
| RC-01 through RC-03 | Complete private-tree copy and manifest, protected path, omission register and historical gap addendum |
| RC-04 through RC-07 | Versioned procedures and acceptance scripts, ledger, Borg status/pinned resume and regressions, sanitized addendum |
| RC-08 | Read-only inventory and coverage reconciliation across all three clusters |
| RC-09 through RC-10 | HEL1 handoff prepared and validated. Independent endpoint, image availability, credential access and functional decryption HOLD |
| RC-11 through RC-12 | Pre/post preservation evidence, local development commit and Issue #2 status, pilot boundary held |
