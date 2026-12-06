"""Private, durable records for frozen physical-backup acceptance commands."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,95}")
DIGEST = re.compile(r"[a-f0-9]{64}")


def sha256(path):
    with path.open("rb") as stream:
        digest = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def private_dir(path):
    if not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError("use a canonical absolute private path")
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700:
        raise ValueError("a mode-0700 directory owned by the operator is required")


def write_once(path, data):
    """Publish complete records atomically. An existing record is never replaced."""
    pending = path.with_name("." + path.name + ".pending")
    fd = os.open(pending, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    # If interrupted, the pending file is evidence and blocks an automatic retry.
    os.link(pending, path)
    pending.unlink()
    sync_dir(path.parent)


def private_open(path, flags):
    return os.open(path, flags, 0o600)


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


class Attempt:
    def __init__(self, base, run_id, revision, files, retry_of=None, reason=None):
        private_dir(base)
        if not NAME.fullmatch(run_id) or not re.fullmatch(r"[a-f0-9]{40,64}", revision):
            raise ValueError("invalid run ID or revision")
        if not files or any(path.name != name or not DIGEST.fullmatch(digest)
                            for name, (path, digest) in files.items()):
            raise ValueError("invalid frozen file manifest")
        if retry_of is not None:
            if not NAME.fullmatch(retry_of) or reason not in {
                "guard-recovered", "reviewed-script-fix", "approved-read-only-resume",
            }:
                raise ValueError("retry needs a prior run and a fixed reason code")
            previous = base / retry_of
            private_dir(previous)
            if not (previous / "run.json").is_file():
                raise ValueError("prior run record is missing")
        elif reason is not None:
            raise ValueError("retry reason requires a prior run")

        self.path = base / run_id
        self.path.mkdir(mode=0o700)
        sync_dir(base)
        self.frozen = self.path / "scripts"
        self.frozen.mkdir(mode=0o700)
        self.hashes = {name: digest for name, (_, digest) in files.items()}
        self.event("run", revision=revision, scripts=self.hashes, retry_of=retry_of, reason=reason)
        for name, (source, expected) in files.items():
            data = source.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                self.event("freeze-failed", script=name)
                raise ValueError("script version mismatch")
            write_once(self.frozen / name, data)
        self.event("frozen")

    def event(self, event, **values):
        if not NAME.fullmatch(event):
            raise ValueError("invalid event identifier")
        write_once(self.path / (event + ".json"), encode({"utc": utc(), **values}))

    def command(self, command_id, argv, *, script, safe_args, cwd, env, timeout):
        """Only callers with fixed command definitions may supply safe_args."""
        if not NAME.fullmatch(command_id):
            raise ValueError("invalid command identifier")
        if script not in self.hashes:
            raise ValueError("command must reference a frozen script")
        for name, digest in self.hashes.items():
            if sha256(self.frozen / name) != digest:
                self.event(command_id + "-version-mismatch", script=name)
                raise ValueError("frozen script changed")
        self.event(command_id + "-start", script=script, sha256=self.hashes[script],
                   arguments=safe_args)
        output = self.path / (command_id + ".stdout")
        errors = self.path / (command_id + ".stderr")
        code = None
        failure = None
        try:
            with open(output, "xb", opener=private_open) as out, open(errors, "xb", opener=private_open) as err:
                try:
                    code = subprocess.run(argv, cwd=cwd, env=env, stdout=out, stderr=err,
                                          timeout=timeout, check=False).returncode
                finally:
                    for stream in (out, err):
                        stream.flush()
                        os.fsync(stream.fileno())
        except BaseException as exc:
            failure = type(exc).__name__
            raise
        finally:
            self.event(command_id + "-finish", exit_status=code, failure=failure,
                       artifacts={p.name: sha256(p) for p in (output, errors) if p.is_file()})
        return code, output


@contextmanager
def shared_lock(attempt, path, inode):
    """Use the existing lock inode for the complete guarded operation and cleanup."""
    attempt.event("lock-request", device=inode[0], inode=inode[1])
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as lock:
            status = os.fstat(lock.fileno())
            if not stat.S_ISREG(status.st_mode) or (status.st_dev, status.st_ino) != inode:
                raise RuntimeError("shared lock identity changed")
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            status = path.stat(follow_symlinks=False)
            if (status.st_dev, status.st_ino) != inode:
                raise RuntimeError("shared lock pathname changed")
            attempt.event("lock-acquired", device=inode[0], inode=inode[1])
            try:
                yield
            finally:
                attempt.event("lock-releasing")
    except BaseException as exc:
        attempt.event("lock-scope-failed", failure=type(exc).__name__)
        raise
    finally:
        attempt.event("lock-closed")


def guarded(attempt, probe, operation, cleanup):
    """Probe returns exactly True. Cleanup returns an integer process status."""
    def sample(event):
        try:
            value = probe()
        except BaseException as exc:
            attempt.event(event, state="hold", failure=type(exc).__name__)
            raise
        ready = value is True
        attempt.event(event, state="go" if ready else "hold")
        if not ready:
            raise RuntimeError("resource guard blocked the operation")

    try:
        sample("guard-admission")
        result = operation()
        sample("guard-final")
        return result
    finally:
        # Keep the active operation exception as context if cleanup also fails.
        try:
            attempt.event("cleanup-start")
        finally:
            try:
                status = cleanup()
                valid = type(status) is int and status == 0
                attempt.event("cleanup-finish", exit_status=status if type(status) is int else None,
                              state="pass" if valid else "hold")
                if not valid:
                    raise RuntimeError("cleanup did not verify success")
            except BaseException as exc:
                attempt.event("cleanup-error", failure=type(exc).__name__)
                raise
