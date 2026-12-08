#!/usr/bin/env python3
"""Run the pinned custody probe and image check with a durable private ledger."""
import argparse
import os
from pathlib import Path
import re
import sys

from ledger import Attempt, DIGEST
from borg_proof import status_ok


SCRIPTS = ("run_custody.py", "ledger.py", "borg_proof.py", "custody_probe.py", "verify.py")
ARCHIVE = "pg16-physical-20261206T191727Z"
ARCHIVE_ID = "a9c7b19c22903f8ee6fa8c9d109528985e75e9b32c4644caf00041b0c42714c3"
REPO_ID = "0d89819fb0aa07c6adc1583c0f0696955391535a536b6645141b9bc10ce1b86b"
OUTER_SHA256 = "38564350f36d44992c2b964addc36ea14705a433766579cae81b5a34c1c9a11c"
IMAGE_ID = "sha256:33e372cc42ccaa91156d5072e48836abb2e532063dfdc79aa30e17df333a3bf0"
RUNTIME_ID = "sha256:a7a7ccae17b99cc10aeec867fbc1ea54d26666d3758ee3aa94ba804807817fbe"
CONFIG_ID = "sha256:d4d26a7ede75337c064865754d0ce5e05cb9eab8ffa957bfe505d5c6338d3afd"
IMAGE_SHA256 = "8d6da5fb69bd090655a70389b328c8d51ee1272800d197f37a749331dc75235e"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--script-manifest", type=Path, required=True)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--ssh-config", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    parser.add_argument("--retry-of")
    parser.add_argument("--reason")
    args = parser.parse_args()
    base = Path(__file__).resolve().parent
    if not re.fullmatch(r"/[a-zA-Z0-9_./-]+", str(args.ssh_config)):
        parser.error("use an absolute simple path for the private SSH configuration")
    if not re.fullmatch(r"ssh://pb-custody(?:[:][0-9]{1,5})?/[a-zA-Z0-9_./~-]+", args.repo):
        parser.error("use the dedicated private SSH alias and repository path")
    hashes = {}
    for line in args.script_manifest.read_text().splitlines():
        digest, name = line.split("  ", 1)
        if name in hashes or name not in SCRIPTS or not DIGEST.fullmatch(digest):
            parser.error("invalid reviewed script manifest")
        hashes[name] = digest
    if set(hashes) != set(SCRIPTS):
        parser.error("missing reviewed script hashes")

    run = Attempt(args.ledger, args.run_id, args.revision,
                  {name: (base / name, digest) for name, digest in hashes.items()},
                  args.retry_of, args.reason)
    home = Path.home()
    env = {"HOME": str(home), "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8",
           "PYTHONDONTWRITEBYTECODE": "1",
           "BORG_BASE_DIR": str(run.path),
           "BORG_RSH": (f"/usr/bin/ssh -F {args.ssh_config} -o BatchMode=yes "
                        "-o StrictHostKeyChecking=yes -o IdentitiesOnly=yes "
                        "-o GlobalKnownHostsFile=/dev/null -o VerifyHostKeyDNS=no "
                        "-o UpdateHostKeys=no -o ConnectTimeout=10")}
    safe_args = {"archive": ARCHIVE, "archive_id": ARCHIVE_ID, "repo_id": REPO_ID,
                 "member": "SHA256SUMS", "sha256": OUTER_SHA256}
    try:
        # Verify the local independent image before opening a remote session.
        code, _ = run.command(
            "image", ["/usr/bin/python3", str(run.frozen / "verify.py"), "image",
                      str(args.image), IMAGE_ID, RUNTIME_ID, CONFIG_ID, IMAGE_SHA256],
            script="verify.py", safe_args={"image_id": IMAGE_ID, "sha256": IMAGE_SHA256},
            cwd=run.path, env=env, timeout=300)
        status_ok(code)
        code, _ = run.command(
            "custody", ["/usr/bin/python3", str(run.frozen / "custody_probe.py"),
                        "--repo", args.repo, "--key", str(args.key), "--archive", ARCHIVE,
                        "--archive-id", ARCHIVE_ID, "--repo-id", REPO_ID,
                        "--manifest-sha256", OUTER_SHA256],
            script="custody_probe.py", safe_args=safe_args, cwd=run.path, env=env, timeout=180)
        status_ok(code)
    except BaseException as exc:
        run.event("result", state="hold", failure=type(exc).__name__)
        raise SystemExit("HOLD. Review the private attempt ledger.") from None
    run.event("result", state="pass", **safe_args)
    print("Custody probe PASS. Retain the private ledger and report the endpoint attestation.")


if __name__ == "__main__":
    main()
