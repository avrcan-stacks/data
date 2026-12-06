#!/usr/bin/env python3
"""Verify physical image identity, inventory and an exact-image WAL parse."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import tarfile

from ledger import sha256


IMAGE_ID = re.compile(r"sha256:[a-f0-9]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify_image(path, expected, runtime, config, checksum):
    require(sha256(path) == checksum, "image export SHA-256 differs")
    with tarfile.open(path, "r:") as archive:
        members = {}
        for item in archive.getmembers():
            target = Path(item.name)
            require(not target.is_absolute() and ".." not in target.parts
                    and item.name not in members and (item.isfile() or item.isdir()),
                    "unsafe or duplicate tar member")
            members[item.name] = item

        def read(name):
            require(members[name].isfile(), "image member must be a regular file")
            return archive.extractfile(members[name])

        def blob(digest):
            require(IMAGE_ID.fullmatch(digest), "invalid image digest")
            return "blobs/sha256/" + digest[7:]

        def document(name):
            with read(name) as stream:
                return json.load(stream)

        verified = set()

        def verify(desc):
            digest = desc["digest"]
            name = blob(digest)
            require(type(desc["size"]) is int and members[name].size == desc["size"],
                    "OCI blob size differs")
            if digest not in verified:
                with read(name) as stream:
                    digest_value = hashlib.sha256()
                    for data in iter(lambda: stream.read(1024**2), b""):
                        digest_value.update(data)
                require(digest_value.hexdigest() == digest[7:], "OCI blob digest differs")
                verified.add(digest)

        exports = document("index.json")["manifests"]
        docker_entries = document("manifest.json")
        require("repositories" not in members and all(not item.get("RepoTags") for item in docker_entries),
                "image export would import a tag")
        require(any(item["digest"] == expected for item in exports), "exact image index missing")
        for item in exports:
            verify(item)
        index = document(blob(expected))
        require(index["mediaType"] == "application/vnd.oci.image.index.v1+json",
                "expected OCI image index")
        children = {item["digest"]: item for item in index["manifests"]}
        require(len(children) == len(index["manifests"]), "duplicate OCI index entry")
        require(children[runtime]["platform"] == {"os": "linux", "architecture": "amd64"},
                "unexpected runtime platform")
        for desc in children.values():
            verify(desc)
            manifest = document(blob(desc["digest"]))
            verify(manifest["config"])
            for layer in manifest["layers"]:
                verify(layer)
        manifest = document(blob(runtime))
        require(manifest["config"]["digest"] == config, "image config differs")
        configuration = document(blob(config))
        require(configuration["os"] == "linux" and configuration["architecture"] == "amd64"
                and len(configuration["rootfs"]["diff_ids"]) == len(manifest["layers"]),
                "image runtime config differs")
        runtime_entries = [item for item in docker_entries if item["Config"] == blob(config)]
        require(len(runtime_entries) == 1
                and runtime_entries[0]["Layers"] == [blob(layer["digest"]) for layer in manifest["layers"]],
                "docker manifest does not describe the pinned OCI runtime")

    return dict(image_id=expected, runtime=runtime, config=config, sha256=checksum)


def verify_outer(base, expected):
    manifest = base / "SHA256SUMS"
    require(manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_nlink == 1
            and sha256(manifest) == expected, "outer manifest SHA-256 differs")
    require({path.name for path in base.iterdir()} == {"data", "metadata", "production-image.tar", "SHA256SUMS"},
            "unexpected payload root entries")
    require(all((base / name).is_dir() and not (base / name).is_symlink()
                for name in ("data", "metadata"))
            and (base / "production-image.tar").is_file(), "wrong physical payload layout")
    observed = {}
    for path in base.rglob("*"):
        relative = path.relative_to(base).as_posix()
        info = path.lstat()
        require(not info.st_mode & 0o7000 and not any(c in relative for c in "\r\n\\"),
                "unsafe payload metadata or name")
        if stat.S_ISDIR(info.st_mode):
            continue
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "unsafe payload file")
        if path != manifest:
            observed[relative] = sha256(path)
    with manifest.open() as stream:
        require("".join(f"{observed[name]}  {name}\n" for name in sorted(observed)) == stream.read(),
                "payload inventory or content hashes differ")
    return dict(files=len(observed), sha256=expected)


def wal_argv(data, image, container, uid_gid):
    """Fixed strict pg_verifybackup flags. The runbook handles guard and cleanup."""
    require(IMAGE_ID.fullmatch(image), "an exact Docker image ID is required")
    require(re.fullmatch(r"pb-verify-[a-z0-9-]{1,60}", container), "invalid disposable name")
    require(re.fullmatch(r"[1-9][0-9]*:[0-9]+", uid_gid), "use a dedicated non-root numeric user")
    require(data.is_absolute() and data.resolve(strict=True) == data and data.is_dir() and "," not in str(data),
            "use an absolute, canonical private data directory")
    return ["/usr/bin/docker", "run", "--pull=never", "--name", container, "--network=none",
            "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges", "--user", uid_gid,
            "--mount", f"type=bind,src={data},dst=/verify,readonly",
            "--entrypoint", "pg_verifybackup", image, "-e", "/verify"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="command", required=True)
    image = modes.add_parser("image")
    image.add_argument("export", type=Path)
    for pin in ("image_id", "runtime", "config", "sha256"):
        image.add_argument(pin)
    outer = modes.add_parser("outer")
    outer.add_argument("payload", type=Path)
    outer.add_argument("sha256")
    wal = modes.add_parser("wal")
    wal.add_argument("data", type=Path)
    wal.add_argument("image_id")
    wal.add_argument("container")
    wal.add_argument("uid_gid")
    args = parser.parse_args()
    if args.command == "wal":
        return subprocess.run(wal_argv(args.data, args.image_id, args.container, args.uid_gid),
                              check=False).returncode
    result = (verify_image(args.export, args.image_id, args.runtime, args.config, args.sha256)
              if args.command == "image" else verify_outer(args.payload, args.sha256))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
