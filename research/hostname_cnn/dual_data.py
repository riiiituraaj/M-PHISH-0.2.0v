"""Prepare one deterministic row per normalized host. No navigation or network requests."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from backend.app.services.ml.offline import canonical_hash, split_indices
from backend.app.services.ml.page_features import PAGE_FIELDS
from backend.app.services.ml.train_url_cnn import hostname_of, reuse_splits
from backend.app.services.ml.url_cnn import encode, encode_roles
from backend.app.services.observations import registrable_domain

SOURCE_SHA = "a236549cd369cd80bd478ff8e1779cbf44c58d5c3f79f7a51a1adbed7d06d1c6"
OLD_SHA = "ab4e726f63ddbc484b366569829b0be2d1234f16a9021698ae9e3af003893daa"
SEED = 42


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def dump(path, data):
    path.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf8", newline="\n")


def read(source):
    if digest(source) != SOURCE_SHA:
        raise ValueError("Only the pinned PhiUSIIL snapshot is supported")
    records = {}
    conflicts = set()
    csv.field_size_limit(10_000_000)
    with source.open(encoding="utf-8-sig", newline="") as stream:
        n = 0
        for row in csv.DictReader(stream):
            n += 1
            host = hostname_of(row["URL"])
            if not host or len(host) > 253:
                continue
            label = {"0": 1, "1": 0}[row["label"].strip()]
            if host in records:
                if label != records[host][0]:
                    conflicts.add(host)
                continue
            # First published observation. No class- or score-based choice among duplicates.
            values = tuple(int(row[k]) for k in PAGE_FIELDS)
            if min(values) < 0:
                raise ValueError("Invalid count")
            records[host] = (label, values)
    names = sorted(records.keys() - conflicts)
    labels = np.array([records[h][0] for h in names], dtype=np.uint8)
    pages = np.array([records[h][1] for h in names], dtype=np.int32)
    return names, labels, pages, {"rows": n, "conflicts": len(conflicts), "unique": len(names)}


def assignments(names, labels, groups):
    # Reconstruct the exact 20,000-host v3 experiment without needing its private files.
    retain = np.sort(np.random.RandomState(SEED).choice(len(names), 20000, replace=False))
    old = split_indices(labels[retain], groups[retain], SEED)
    previous = {s: [canonical_hash(names[retain[i]]) for i in idx] for s, idx in old.items()}
    if hashlib.sha256(json.dumps(previous).encode()).hexdigest() != OLD_SHA:
        raise ValueError("Original split hash changed")
    splits, kept = reuse_splits(names, labels, groups, previous, SEED)
    if kept != 20000:
        raise ValueError("Lost earlier assignments")
    memberships = np.zeros(len(names), dtype=np.uint8)
    memberships[np.isin(groups, groups[retain])] = 1
    memberships[retain] = 2
    sets = [set(groups[indices]) for indices in splits.values()]
    if sum(map(len, sets)) != len(set(groups)) or not np.array_equal(
        np.sort(np.concatenate(list(splits.values()))), np.arange(len(names))
    ):
        raise ValueError("Overlapping or missing groups")
    return splits, memberships


def prepare(source, output):
    output.mkdir(exist_ok=False, parents=True)
    names, labels, pages, info = read(source)
    print(info, flush=True)
    groups = np.array([registrable_domain(h) or h for h in names])
    splits, seen = assignments(names, labels, groups)
    info.update(
        {
            "source_sha256": SOURCE_SHA,
            "previous_split_sha256": OLD_SHA,
            "seed": SEED,
            "registered_groups": len(set(groups)),
            "group_overlap": 0,
            "page_fields": list(PAGE_FIELDS),
            "split_sizes": {s: len(idx) for s, idx in splits.items()},
            "new_test_groups_rows": int((seen[splits["test"]] == 0).sum()),
            "old_test_rows": int((seen[splits["test"]] == 2).sum()),
            "partition_sha256": {
                s: canonical_hash([names[i] for i in idx]) for s, idx in splits.items()
            },
        }
    )
    print(info["split_sizes"], flush=True)
    # Zero-padded, right aligned sequences. Store compact arrays without Python object serialization.
    seq = np.zeros((len(names), 2, 253), dtype=np.uint8)
    for i, name in enumerate(names):
        seq[i, 0] = encode(name, 253)
        seq[i, 1] = encode_roles(name, 253)
    info["file_sha256"] = {}
    for s, idx in splits.items():
        path = output / (s + ".npz")
        np.savez(path, seq=seq[idx], pages=pages[idx], labels=labels[idx], previous=seen[idx])
        info["file_sha256"][s] = digest(path)
    dump(output / "manifest.json", info)


def load(folder, part):
    manifest = json.loads((folder / "manifest.json").read_text())
    file = folder / (part + ".npz")
    if (
        manifest["source_sha256"] != SOURCE_SHA
        or manifest["page_fields"] != list(PAGE_FIELDS)
        or digest(file) != manifest["file_sha256"][part]
    ):
        raise ValueError("Dataset or contract changed")
    with np.load(file, allow_pickle=False) as blob:
        return {k: blob[k] for k in blob.files}


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("csv", type=Path)
    cli.add_argument("output", type=Path)
    args = cli.parse_args()
    prepare(args.csv, args.output)
