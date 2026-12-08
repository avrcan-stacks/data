# PG16 physical backup verification reference

Applies to the exact-image, plain-format PG16 procedure documented in Issue #2. The reference scripts live outside the installed release path for this correction. Future capture, full readback, recovery boot and pilot each require their own authorization. The owner-run custody section has a narrower, read-only scope.

## Admission, evidence and retries

1. On the operator's durable filesystem, create a mode-0700 run root outside temporary directories and backup payloads. Validate free bytes and inodes. Keep a separately reviewed Git revision and SHA-256 manifest covering the launcher and **every** script, SQL file and helper used. Use the same reviewed copies for all attempts until a revision is approved. Record new revisions in new attempts. Keep failed attempts, including partial records, and retain the prior versions. File permissions are access control. Use an independently retained hash manifest to detect changes.
2. Use `ledger.Attempt` to freeze exact bytes and record the revision, fixed safe arguments, UTC start and end, actual child status and private stdout/stderr hashes. Keep full SQL, environment, URLs, credential paths and data out of ledger arguments. Admit only reviewed outputs into protected per-command artifacts. Use fixed command IDs for preflight, create, pin, verify, inspect, stop, remove and post-cleanup. An intent/start without a finish, an I/O failure writing the ledger, or an unexpected status leaves HOLD. Record only facts. Link a retry to the earlier attempt and one of the recorded reason codes.
3. For HEL1 guarded work, open the existing shared lock by pinned device/inode and hold it through cleanup. Use `ledger.shared_lock` and the continuous site guard in addition to the pre/post checks in `ledger.guarded`. Check the 80 GiB reserve and 1 GiB reaction margin *in addition* to capture, extraction and clone budgets, free inodes and remote write capacity. Retain the previous 100,000 inode and 8 GiB MemAvailable floors. Guard production health, sender/slot state, 24 GiB WAL/slot retention, and abort on three successive I/O full avg10 samples of at least 2% or SQL probes of at least 1.5 s. Preserve raw guard samples and explicit GO/HOLD and lock transitions. Use phase-specific limits on work, runtime and bandwidth.
4. On HOLD, stop the affected child and its container/replication work, preserve allowlisted logs and pre/post inspect records, clean task-owned disposable resources and verify the source slot and base-backup progress counts are back at baseline. Fail if cleanup or evidence collection fails. Reacquire the original lock inode for a separately admitted retry. Reconcile production identities and artifact pins, record three successive I/O full avg10 samples under 1%, and use an approved lower rate if resuming a copy. A killed or timed-out Docker client can leave its container running. Use the recorded task-owned container ID for inspect, stop and removal. Verify the name and ID before each lifecycle command.

## Archive and verification gates

- Pin the production source system identifier, major, image ID and platform. Check tablespaces, symlink policy and slot headroom. Capture required WAL alongside the plain data and SHA-256 PostgreSQL manifest. Use an exact-image `pg_verifybackup -e` with WAL parsing on both capture and full readback. `verify.py wal` emits failure when that command fails. Use its read-only bind, network-none container and unique task-owned name. Keep the inspect/log/cleanup ledger under the guard. Use `verify.py outer` for the whole payload and `verify.py image` for the pinned OCI index, runtime config, children, layers and outer export digest. Retain a protected receipt that binds the manifest hashes and the exact recovery endpoint.
- Reconcile the complete protected archive name/ID inventory with the approved repo ID and encryption mode. Reserve a durable once-only intent per archive namespace, independent of the attempt directory. `borg_proof.create_once` requires authenticated pre/post listing adapters, a fixed Borg child and exact repo/archive pin matching. `create_worker.create` rechecks identity, namespace and admission inside the Borg exclusive lock. It writes the actual Borg return and worker status before loading metadata. The parent records the actual process exit before parsing any metadata. A Borg exit of 1, any nonzero or missing process exit, type error, interruption, or a failed receipt write is HOLD.
- A possibly committed create gets no automatic repeat. On separate read-only resume authorization, reconcile the exact archived name/ID against the independent pin and the unchanged complete protected inventory under the Borg lock. Keep any historical create status that was unavailable explicitly unknown. Use `borg_proof.check_member` to validate archive item paths, types and link metadata. Before full readback, the separately reviewed extraction adapter must record destination containment, canonical safe paths, absence of symlinks and absence of production mounts. A complete extraction adapter is still required. Reject links and special files. Keep process results and archived-content integrity as separate facts. `record_receipt` fails if the readback evidence is missing, any verification status is nonzero, or an existing receipt conflicts. Identical receipts are idempotent.
- For a separately authorized recovery rehearsal, use verified readback to create the disposable writable clone. Restrict its binds to clone data and isolated configuration, peer-only Unix sockets and no network/ports. Disable archiving, remote restore, standby and subscription connections, autovacuum and cron launching, and use the exact recorded image. Verify WAL consistency/end LSN, timeline and system ID. Record logs and inspect for **each** failed or successful boot. Record exact checked object/row/heap scope, checksum setting and exclusions. Verify temporary slot cleanup and stable production state after the run. The scripts here provide verification and evidence primitives. The source-specific capture and isolated recovery commands still need a separately reviewed frozen launch spec.

## Owner-run off-host custody for pg16-physical-20261206T191727Z

Use the owner-controlled Dell XPS WSL or another expressly approved independent Linux/amd64 host. Use its private Linux filesystem or other access-controlled durable storage. The endpoint must be usable if HEL1 is lost. No command in this section should be run on HEL1 except the coordination lock and private transfer of the approved non-credential handoff files.

1. Retrieve the previously exported raw Borg key privately from independent custody. Confirm the operator owns it and set its mode to 0600. Retrieve the passphrase directly from the independent password manager for the hidden terminal prompt. Use a dedicated, already approved Storage Box identity whose private key is independently available. Verify the pinned SSH host key with the custodian and place only the verified entry in a private `known_hosts` file. No trust-on-first-use, new remote credentials, key reimport or remote configuration changes. Log custody routes and availability without logging secret values or hashes of passphrases.
2. Obtain the exact committed `data-backup/physical/` scripts via an approved private transfer with their Git revision and independently checked SHA-256 manifest. The local-only commit is available in the correction worktree on HEL1. An owner with that worktree can generate the manifest directly from the Git objects, with no secrets involved.

   ```bash
   set -euo pipefail
   umask 077
   worktree=/opt/stacks/data/backups/pg16-physical-review-corr-dev
   revision=$(git -C "$worktree" rev-parse HEAD)
   printf '%s\n' "$revision"
   for name in run_custody.py ledger.py borg_proof.py custody_probe.py verify.py; do
     digest=$(git -C "$worktree" show "$revision:data-backup/physical/$name" | sha256sum)
     printf '%s  %s\n' "${digest%% *}" "$name"
   done
   ```

3. Take the approved private image and physical receipt from the staged HEL1 handoff under `backups/pg16-physical-20261206T191727Z-review-corr/handoff/` using the owner's approved private transfer. Store the receipt independently and compare both file hashes to the historical Issue #2 identities as well as the staged `SHA256SUMS`. Keep the credentials separate from these files. If independent image transfer is blocked, retain HOLD. A read-only fetch of just the image member would require its own capacity and transfer budget. Verify the software versions on the recovery host using signed Ubuntu packages and the existing [Borg 1.2.0 runbook](../RUNBOOK.md#borg-client-and-compatibility).
4. Write a private SSH configuration for the single alias `pb-custody`, using the actual approved Storage Box hostname, username, port, owner-only independent `IdentityFile` and private `UserKnownHostsFile`. Use the host and port form of the custodian's pin, for example `[host]:23` for a non-default port. Use `ssh -G -F "$ssh_config" pb-custody` privately to confirm the effective settings. Use the approved Borg repository path through the alias, preserving its original absolute/relative semantics. For a Storage Box path relative to the login directory use the `ssh://pb-custody/./relative/path` form. Supply no username, secret or query in the URL. The runner forces strict checking, the explicit SSH config and batch key authentication. A mismatched SSH key, repo ID, archive ID or credential causes HOLD.
5. Coordinate an owner-approved window with no writers. On HEL1, hold the existing shared operations lock in a separate terminal for the duration of the off-host probe. Do not start that probe until the lock reports acquired. Keep the terminal alive until off-host verification and cleanup finish. The Borg probe also takes its own read lock on the remote repository.

   ```bash
   set -euo pipefail
   exec 9</run/lock/data-backup.lock
   test "$(stat -Lc '%d:%i' /proc/$$/fd/9)" = 28:6
   flock -xn 9
   test "$(stat -Lc '%d:%i' /run/lock/data-backup.lock)" = 28:6
   printf '%s\n' 'HELD. Release after the off-host probe exits.'
   read -r -p 'Press Enter after off-host completion to release. ' _
   exec 9<&-
   ```

6. From a real terminal on the independent endpoint, substitute the private paths and verified Git revision in the block below. Do not enable tracing. Stage handoff files and scripts before the lock window. Retain private artifacts independently. The selected `SHA256SUMS` member is authenticated and streamed into the SHA-256 calculation without writing or printing its contents. The probe uses the independently exported key in memory and needs no live key import, even into a disposable repository.

   ```bash
   set -euo pipefail
   umask 077
   test "$(/usr/bin/borg --version)" = 'borg 1.2.0'
   test "$(/usr/bin/python3 -c 'import borg; print(borg.__version__)')" = '1.2.0'
   cd /absolute/private/handoff
   sha256sum --strict -c SHA256SUMS
   printf '%s  %s\n' \
     46dbf5948e0e24137f6b73379eb52146676ddeca7ebb8baa07ac5628ad2845b6 physical-receipt.json \
     8d6da5fb69bd090655a70389b328c8d51ee1272800d197f37a749331dc75235e production-image.tar |
     sha256sum --strict -c
   install -d -m 700 /absolute/private/custody-ledger
   /usr/bin/python3 -B /absolute/private/scripts/run_custody.py \
     --ledger /absolute/private/custody-ledger --run-id "custody-$(date -u +%Y%m%d%H%M%S)" \
     --revision FULL_VERIFIED_LOCAL_COMMIT \
     --script-manifest /absolute/private/custody-script.sha256 \
     --ssh-config /absolute/private/ssh-config \
     --repo ssh://pb-custody/./APPROVED_RELATIVE_REPOSITORY_PATH \
     --key /absolute/private/exported-borg-key \
     --image /absolute/private/handoff/production-image.tar
   ```

7. Verify `image-finish.json`, `custody-finish.json` and `result.json` in the durable ledger. Require both exits 0 and result `pass`. Release the HEL1 lock and record completion or the failure class. For a retry, use a unique run ID with `--retry-of PRIOR_RUN_ID --reason approved-read-only-resume` after reconciling the cause and confirming the window. Report only independent endpoint attestation, UTC times, command IDs/statuses, approved content/identity hashes and limits. Retain HOLD pending independent evidence. This verifies recovery of the key, passphrase, access, one pinned member and the separate image export. A full restore is a separate operation.


## Correction contracts

Admission callbacks return exactly boolean True for success. False, integers including zero,
missing values and exceptions hold the operation. Cleanup callbacks return an integer process
status, with exactly zero indicating success. Boolean values are invalid cleanup statuses.
Cleanup runs on every exit path. Its failure invalidates success and preserves an active
operation exception in the exception context and a separate cleanup ledger record.

Identical receipt retries verify ownership, mode, regular-file type, link count and inode,
then fsync the file and parent directory. Any failure keeps HOLD. Conflicting bytes remain
an error. Independent archive pins and readback proof are required on every call.

The Borg matrix runs the physical fixture in its pinned 1.2.0 image for push and pull request
events. The 1.2.8 matrix retains the existing compatibility fixture.
