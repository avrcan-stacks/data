"""Reference Borg 1.2.0 worker for a separately authorized physical create.

The caller supplies the pinned launch spec and runs this in a dedicated child
process with the protected payload as cwd. There is intentionally no live CLI.
"""
import json

from borg_proof import archive_identity, pins_match, status_ok
from ledger import encode, write_once


def create(location, repo_id, history, status_file, remote_admission, *, remote_path):
    import borg
    from borg.archive import Archive
    from borg.archiver import Archiver, with_repository
    from borg.helpers import Manifest
    from borg.logger import setup_logging

    if borg.__version__ != "1.2.0":
        raise RuntimeError("expected Borg 1.2.0")

    class Physical(Archiver):
        @with_repository(exclusive=True, compatibility=(Manifest.Operation.WRITE,))
        def run(self, args, repository, manifest, key):
            name = args.location.archive
            if repository.id.hex() != repo_id or key.ARG_NAME != "repokey-blake2":
                raise RuntimeError("repository identity or encryption differs")

            def listing():
                return {item.name: item.id.hex() for item in manifest.archives.list()}

            pins_match(listing(), history, name)
            if remote_admission() is not True:
                raise RuntimeError("remote capacity guard is on hold")
            code = Archiver.do_create.__wrapped__(self, args, repository, manifest, key)
            # Borg 1.2.0 accumulates warnings in exit_code. Check both results here,
            # before building any metadata or entering a receipt path.
            write_once(status_file, encode({"return_status": code, "worker_status": self.exit_code}))
            status_ok(code)
            status_ok(self.exit_code)
            pin = manifest.archives[name].id.hex()
            pins_match(listing(), history, name, pin)
            archive = Archive(repository, key, manifest, name)
            return {**archive_identity(name, pin, repo_id, key.ARG_NAME),
                    "original_bytes": archive.metadata.get("size"),
                    "file_count": archive.metadata.get("nfiles")}

    setup_logging()
    worker = Physical(lock_wait=10)
    worker.log_json = False
    parsed = worker.parse_args(["create", "--remote-path", remote_path, "--upload-ratelimit",
                                "40960", "--compression", "zstd,3", "--checkpoint-interval",
                                "86400", location, "."])
    print(json.dumps(worker.run(parsed), sort_keys=True))
    return 0
