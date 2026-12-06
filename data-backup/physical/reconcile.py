#!/usr/bin/env python3
"""Compare protected read-only inventory against the retained recovery points."""
import argparse
import json
from pathlib import Path

from ledger import sha256


def compare(evidence, physical_list, logical_receipt):
    receipt = json.loads(logical_receipt.read_bytes())
    stage = Path(receipt["local_stage"])
    manifest = stage / "SHA256SUMS.json"
    if sha256(manifest) != receipt["manifest_sha256"]:
        raise ValueError("logical manifest differs from the receipt")
    metadata = json.loads(manifest.read_bytes())
    inventory = stage / "inventory.json"
    if metadata["inventory.json"] != {"sha256": sha256(inventory), "size": inventory.stat().st_size}:
        raise ValueError("logical inventory differs from the pinned manifest")
    logical = json.loads(inventory.read_bytes())
    physical = {}
    for line in physical_list.read_text().splitlines():
        oid, name = line.split("|")
        if name in physical:
            raise ValueError("duplicate physical database")
        physical[name] = int(oid)
    if set(logical) != {"postgis", "postgres", "immich-db"}:
        raise ValueError("unexpected logical cluster inventory")
    summary = {}
    for cluster, capture in logical.items():
        current = json.loads((evidence / f"inventory-{cluster}.json").read_bytes())
        live = {row["name"]: int(row["oid"]) for row in current["databases"] if row["connectable"]}
        old = set(capture["database_metadata"])
        summary[cluster] = {
            "current_connectable": len(live), "logical_connectable": len(old),
            "new": sorted(live.keys() - old), "missing": sorted(old - live.keys()),
        }
        if cluster == "postgis":
            summary[cluster].update(
                physical_connectable=len(physical), physical_new=sorted(live.keys() - physical.keys()),
                physical_missing=sorted(physical.keys() - live.keys()),
                oid_changes=sorted(name for name in live.keys() & physical.keys()
                                   if live[name] != physical[name]),
            )
    if sum(c["logical_connectable"] for c in summary.values()) != receipt["database_count"]:
        raise ValueError("logical inventory count differs from the verified receipt")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence", type=Path)
    parser.add_argument("physical_list", type=Path)
    parser.add_argument("logical_receipt", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.evidence, args.physical_list, args.logical_receipt), indent=2))
