"""Borg control checks shared by the physical procedure and its custody probe."""
import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import stat

from ledger import DIGEST, NAME, encode, write_once, sync_dir


ARCHIVE_NAME = re.compile(r"pg16-physical-[0-9]{8}T[0-9]{6}Z")
ENCRYPTION = "repokey-blake2"


def status_ok(status):
    if type(status) is not int or status != 0:
        raise RuntimeError(f"Borg status is not a verified zero ({status!r})")


def integer(value):
    # Borg 1.2 metadata may represent a count as decimal text.
    if type(value) is str and re.fullmatch(r"[0-9]{1,20}", value):
        value = int(value)
    if type(value) is not int or not 0 < value < 2**64:
        raise ValueError("invalid archive count")
    return value


def archive_identity(name, archive_id, repo_id, encryption):
    if (not ARCHIVE_NAME.fullmatch(name) or not DIGEST.fullmatch(archive_id)
            or not DIGEST.fullmatch(repo_id) or encryption != ENCRYPTION):
        raise ValueError("archive identity is outside the physical backup policy")
    return dict(name=name, archive_id=archive_id, repo_id=repo_id, encryption=encryption)


def pins_match(listing, history, name, pin=None):
    if not ARCHIVE_NAME.fullmatch(name) or name in history:
        raise RuntimeError("archive namespace collision")
    if pin is not None and not DIGEST.fullmatch(pin):
        raise ValueError("invalid authorized resume pin")
    expected = history if pin is None else {**history, name: pin}
    if listing != expected:
        raise RuntimeError("archive inventory or authorized pin differs")


def create_once(attempt, intent, name, repo_id, history, listing, borg_create):
    """Call under the shared host lock. The worker takes the exclusive Borg lock.

    borg_create is a fixed command adapter returning (actual child status, JSON path).
    JSON is read only after the status and the post-create listing are recorded.
    Both listing callbacks authenticate the repository and acquire a Borg read lock.
    The namespace intent is durable and unique across attempts.
    """
    pins_match(listing(), history, name)
    write_once(intent, encode({"archive": name, "run": attempt.path.name}))
    status, metadata_path = borg_create()
    attempt.event("borg-create-status", exit_status=status)
    status_ok(status)
    current = listing()
    pins_match(current, history, name, current.get(name))
    if name not in current:
        raise RuntimeError("successful child omitted the expected archive")
    attempt.event("borg-created-pin", archive_id=current[name])
    return read_candidate(metadata_path, name, current[name], repo_id)


def read_candidate(path, name, pin, repo_id):
    raw = json.loads(path.read_bytes())
    candidate = archive_identity(raw["name"], raw["archive_id"], raw["repo_id"], raw["encryption"])
    if candidate["name"] != name or candidate["archive_id"] != pin or candidate["repo_id"] != repo_id:
        raise RuntimeError("candidate metadata differs from locked archive identity")
    return {**candidate, "original_bytes": integer(raw["original_bytes"]),
            "file_count": integer(raw["file_count"])}


def record_receipt(path, candidate, proof):
    """Publish only after independent, pinned readback and strict WAL verification.

    The caller supplies recorded verification results, never a create result alone.
    """
    if (proof["archive_id"] != candidate["archive_id"] or proof["repo_id"] != candidate["repo_id"]
            or not DIGEST.fullmatch(proof["outer_sha256"])
            or proof["wal_parsed"] is not True or proof["full_hashes"] is not True):
        raise RuntimeError("missing pinned full readback proof")
    status_ok(proof["extract_exit_status"])
    status_ok(proof["pg_verifybackup_exit_status"])
    if proof["create_exit_status"] is None:
        if not NAME.fullmatch(proof.get("approved_resume", "")):
            raise RuntimeError("an unknown create status requires an approved resume reference")
    else:
        status_ok(proof["create_exit_status"])
    receipt = encode({"candidate": candidate, "proof": proof})
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
                raise RuntimeError("unsafe existing receipt")
            if stream.read() != receipt:
                raise RuntimeError("existing receipt conflicts")
            os.fsync(stream.fileno())
            current = path.lstat()
            if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                raise RuntimeError("receipt identity changed")
            sync_dir(path.parent)
            return
    except FileNotFoundError:
        write_once(path, receipt)
        return
    raise RuntimeError("existing receipt conflicts")


def check_member(item):
    path = PurePosixPath(item.path)
    if (path.is_absolute() or ".." in path.parts or item.get("source")
            or not (stat.S_ISDIR(item.mode) or stat.S_ISREG(item.mode))):
        raise RuntimeError("unsafe archive member")


def verify_member(archive, member, expected_sha, byte_limit):
    """Authenticate and stream a single regular member without writing its contents."""
    matched = False
    for item in archive.iter_items(filter=lambda item: item.path == member):
        check_member(item)
        if matched or not stat.S_ISREG(item.mode) or "chunks_healthy" in item or "chunks" not in item:
            raise RuntimeError("invalid or duplicate selected member")
        matched = True
        declared = integer(item.get("size"))
        if declared > byte_limit:
            raise RuntimeError("selected member exceeds approved budget")
        digest = hashlib.sha256()
        size = 0
        for data in archive.pipeline.fetch_many([chunk.id for chunk in item.chunks]):
            size += len(data)
            if size > declared:
                raise RuntimeError("selected member exceeded declared size")
            digest.update(data)
        if size != declared or digest.hexdigest() != expected_sha:
            raise RuntimeError("selected member checksum or length mismatch")
    if not matched:
        raise RuntimeError("selected member missing")
