#!/usr/bin/env python3
"""Exercise the actual Borg 1.2.0 custody probe on a tiny disposable repo."""
from argparse import Namespace
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "physical"))
from create_worker import create
from custody_probe import verify
from ledger import sha256


def main():
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="pb-custody-fixture-") as directory:
        root = Path(directory)
        fake_ssh = root / "fake-ssh"
        fake_ssh.write_text("#!/bin/sh\nexec /usr/bin/borg serve\n")
        fake_ssh.chmod(0o700)
        env = {
            "PATH": "/usr/bin:/bin", "HOME": str(root), "BORG_BASE_DIR": str(root / "borg"),
            "BORG_RSH": str(fake_ssh), "BORG_PASSPHRASE": "synthetic-only",
            "LC_ALL": "C.UTF-8", "USER": "data-backup-ci", "LOGNAME": "data-backup-ci",
        }
        repo = "ssh://fixture" + str(root / "repo")
        archive = "pg16-physical-20261206T191727Z"
        target = f"{repo}::{archive}"
        payload = root / "payload"
        payload.mkdir(mode=0o700)
        member = payload / "SHA256SUMS"
        member.write_text("synthetic bytes\n")
        key = root / "export"

        def borg(*args):
            return subprocess.run(["/usr/bin/borg", *args], env=env, cwd=root,
                                  capture_output=True, check=True).stdout

        borg("init", "--encryption=repokey-blake2", repo)
        repo_id = json.loads(borg("list", "--json", repo))["repository"]["id"]
        status = root / "create-status"
        stdout = io.StringIO()
        cwd = Path.cwd()
        try:
            os.chdir(payload)
            with patch.dict(os.environ, env, clear=True), redirect_stdout(stdout):
                code = create(target, repo_id, {}, status, lambda: True, remote_path="borg")
        finally:
            os.chdir(cwd)
        if code != 0 or json.loads(status.read_text())["worker_status"] != 0:
            raise RuntimeError("actual create status was not recorded")
        metadata = json.loads(stdout.getvalue())
        if metadata["name"] != archive or metadata["repo_id"] != repo_id:
            raise RuntimeError("physical worker metadata differed")
        borg("key", "export", repo, str(key))
        info = json.loads(borg("info", "--json", target))
        change_time = (root / "repo" / "config").stat().st_mtime_ns
        args = Namespace(repo=repo, archive=archive, repo_id=info["repository"]["id"],
                         archive_id=info["archives"][0]["id"], key=key,
                         remote_path="borg", manifest_sha256=sha256(member))
        del env["BORG_PASSPHRASE"]
        with patch.dict(os.environ, env, clear=True), patch("getpass.getpass", return_value="synthetic-only"):
            result = verify(args)
            if result["manifest_sha256"] != args.manifest_sha256:
                raise RuntimeError("manifest hash was not reported")
            for key_name in ("archive_id", "manifest_sha256"):
                changed = Namespace(**{**vars(args), key_name: "0" * 64})
                try:
                    verify(changed)
                except RuntimeError:
                    pass
                else:
                    raise RuntimeError(f"mismatched {key_name} unexpectedly passed")
        with patch.dict(os.environ, env, clear=True), patch("getpass.getpass", return_value="wrong"):
            try:
                verify(args)
            except RuntimeError:
                pass
            else:
                raise RuntimeError("wrong independent passphrase unexpectedly passed")
        if (root / "repo" / "config").stat().st_mtime_ns != change_time:
            raise RuntimeError("repository configuration changed")
    print("Borg 1.2.0 synthetic exported-key probe PASS")


if __name__ == "__main__":
    main()
