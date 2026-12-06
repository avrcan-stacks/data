#!/usr/bin/env python3
"""Read-only proof of an independently held Borg key, passphrase and archive member."""
import argparse
import getpass
import json
import os
from pathlib import Path
import stat
import sys
import warnings

from borg_proof import archive_identity, verify_member
from ledger import DIGEST


def verify(args):
    import borg
    from borg.archive import Archive
    from borg.archiver import Archiver, with_repository
    from borg.crypto.key import KeyfileKey, Passphrase, identify_key
    from borg.helpers import Manifest
    from borg.logger import setup_logging

    if borg.__version__ != "1.2.0":
        raise RuntimeError("Borg version differs")
    expected = archive_identity(args.archive, args.archive_id, args.repo_id, "repokey-blake2")
    if not DIGEST.fullmatch(args.manifest_sha256) or not args.repo.startswith("ssh://") or "::" in args.repo:
        raise ValueError("invalid remote location or digest")
    if not args.key.is_absolute():
        raise ValueError("use an absolute export path")
    with os.fdopen(os.open(args.key, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "r",
                   encoding="ascii") as stream:
        info = os.fstat(stream.fileno())
        if (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600
                or not stat.S_ISREG(info.st_mode) or not 0 < info.st_size < 4096):
            raise ValueError("use the operator-owned mode-0600 raw Borg export")
        header, _, key_blob = stream.read().partition("\n")
    if header != f"{KeyfileKey.FILE_ID} {args.repo_id}" or not key_blob:
        raise ValueError("export header does not bind to the pinned repository")

    # Read the secret from the controlling terminal and fail if echo cannot be disabled.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        passphrase = Passphrase(getpass.getpass("Independent Borg passphrase: "))
    if not passphrase:
        raise ValueError("empty passphrase")

    class ReadOnly(Archiver):
        @with_repository(manifest=False, secure=False)
        def probe(self, parsed, repository):
            if repository.id.hex() != args.repo_id:
                raise RuntimeError("repository identity mismatch")
            encrypted_manifest = repository.get(Manifest.MANIFEST_ID)
            key_type = identify_key(encrypted_manifest)
            if key_type.ARG_NAME != expected["encryption"]:
                raise RuntimeError("repository encryption mismatch")
            # Use only the exported key and independent passphrase. No live key import,
            # overwrite, or fallback to the repository's stored key.
            key = key_type(repository)
            if not key._load(key_blob, passphrase) or key.repository_id != repository.id:
                raise RuntimeError("export failed decryption or repository binding")
            key.init_ciphers(encrypted_manifest)
            manifest, _ = Manifest.load(repository, (Manifest.Operation.READ,), key=key)
            if manifest.archives[args.archive].id.hex() != args.archive_id:
                raise RuntimeError("archive identity mismatch")
            archive = Archive(repository, key, manifest, args.archive)
            verify_member(archive, "SHA256SUMS", args.manifest_sha256, 8 * 1024**2)
            return {**expected, "manifest_sha256": args.manifest_sha256}

    setup_logging()
    worker = ReadOnly(lock_wait=10)
    worker.log_json = False
    parsed = worker.parse_args(["extract", "--remote-path", args.remote_path,
                                f"{args.repo}::{args.archive}", "SHA256SUMS"])
    result = worker.probe(parsed)
    if worker.exit_code != 0:
        raise RuntimeError("Borg reported warning or failure")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--archive", required=True)
    parser.add_argument("--archive-id", required=True)
    parser.add_argument("--repo-id", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--remote-path", default="borg")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args), sort_keys=True))
    except Exception as exc:
        # Borg diagnostics emitted by the library stay in the private ledger.
        print(f"custody proof failed ({type(exc).__name__})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
