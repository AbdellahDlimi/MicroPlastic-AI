"""Inspect the SLoPP/SLoPP-E release without extracting or modifying it."""

import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from io import BytesIO
from itertools import pairwise
import json
from math import isfinite
from pathlib import Path, PurePosixPath
import re
from zipfile import ZipFile

from openpyxl import load_workbook


LIBRARIES = ("SLoPP", "SLoPP-E")
DEFAULT_ARCHIVE = Path("data/raw/slopp-and-slopp-e.zip")


def spectrum_id(value: str) -> str:
    """Ignore case and formatting differences around the Library ID punctuation."""
    return re.sub(r"\s*\.\s*", ".", " ".join(value.casefold().split()))


def read_spectrum(data: bytes) -> tuple[tuple[float, ...], tuple[float, ...]]:
    rows = []
    for number, line in enumerate(data.decode("utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        fields = line.split("\t")
        if len(fields) != 2:
            raise ValueError(f"line {number}: expected two tab-separated fields")
        try:
            x, y = map(float, fields)
        except ValueError as error:
            raise ValueError(f"line {number}: non-numeric field") from error
        if not (isfinite(x) and isfinite(y)):
            raise ValueError(f"line {number}: non-finite value")
        rows.append((x, y))
    if len(rows) < 2:
        raise ValueError("expected at least two numeric rows")
    x_values, y_values = zip(*rows)
    if any(right <= left for left, right in pairwise(x_values)):
        raise ValueError("Raman shift is not strictly increasing")
    return x_values, y_values


def read_inventory(data: bytes, *, include_source: bool = False) -> dict:
    inventory = defaultdict(list)
    book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    try:
        for library in LIBRARIES:
            rows = book[library].values
            columns = list(next(rows))
            id_index = columns.index("Library ID")
            label_index = columns.index("Polymer")
            source_index = columns.index("Source") if include_source else None
            for row in rows:
                identifier = row[id_index]
                if identifier:
                    key = library, spectrum_id(str(identifier))
                    entry = {"id": identifier, "polymer": row[label_index]}
                    if source_index is not None:
                        entry["source"] = row[source_index]
                    inventory[key].append(entry)
    finally:
        book.close()
    return inventory


def read_archive_inventory(archive: ZipFile, *, include_source: bool = False) -> dict:
    workbooks = [
        item for item in archive.infolist()
        if not item.is_dir() and item.filename.lower().endswith(".xlsx")
    ]
    if len(workbooks) != 1:
        raise ValueError("expected exactly one inventory workbook")
    return read_inventory(archive.read(workbooks[0]), include_source=include_source)


def inspect(path: Path) -> dict:
    classes = {library: Counter() for library in LIBRARIES}
    files = defaultdict(list)
    content = defaultdict(list)
    numeric_content = defaultdict(list)
    labels = {library: defaultdict(Counter) for library in LIBRARIES}
    lengths, formats = Counter(), Counter()
    issues, negative, constant = {}, [], []
    grids = set()
    lower_bounds, upper_bounds = [], []
    with ZipFile(path) as archive:
        entries = sorted(
            (item for item in archive.infolist() if not item.is_dir()),
            key=lambda item: item.filename,
        )
        inventory = read_archive_inventory(archive)
        spectrum_stems, instrument_stems = set(), set()
        for item in entries:
            name = item.filename
            entry = PurePosixPath(name)
            suffix = entry.suffix.lower()
            formats[suffix] += 1
            if suffix == ".l6s":
                instrument_stems.add(str(entry.with_suffix("")))
            if suffix != ".txt":
                continue
            spectrum_stems.add(str(entry.with_suffix("")))
            if len(entry.parts) != 4 or entry.parts[1] not in LIBRARIES:
                issues[name] = "unexpected spectrum path"
                continue
            library, label = entry.parts[1:3]
            key = library, spectrum_id(entry.stem)
            files[key].append(name)
            classes[library][label] += 1
            for row in inventory.get(key, []):
                labels[library][label][str(row["polymer"] or "")] += 1
            raw = archive.read(item)
            content[sha256(raw).hexdigest()].append(name)
            try:
                x, y = read_spectrum(raw)
            except ValueError as error:
                issues[name] = str(error)
                continue
            numeric_content[x, y].append(name)
            lengths[len(x)] += 1
            grids.add(x)
            lower_bounds.append(x[0])
            upper_bounds.append(x[-1])
            if min(y) < 0:
                negative.append(name)
            if min(y) == max(y):
                constant.append(name)

    common_range = None
    if lower_bounds and max(lower_bounds) <= min(upper_bounds):
        common_range = [max(lower_bounds), min(upper_bounds)]
    return {
        "archive": path.name,
        "file_formats": formats,
        "library_totals": {name: sum(counts.values()) for name, counts in classes.items()},
        "folder_class_counts": classes,
        "folder_to_workbook_labels": labels,
        "inventory_rows": sum(map(len, inventory.values())),
        "spectra_without_inventory_id": [
            name for key in sorted(files.keys() - inventory.keys()) for name in files[key]
        ],
        "inventory_without_spectrum_id": [
            {"library": key[0], **row}
            for key in sorted(inventory.keys() - files.keys())
            for row in inventory[key]
        ],
        "repeated_inventory_ids": [
            {"library": key[0], "rows": rows}
            for key, rows in sorted(inventory.items())
            if len(rows) > 1
        ],
        "repeated_spectrum_ids": [names for names in files.values() if len(names) > 1],
        "paired_txt_l6s": len(spectrum_stems & instrument_stems),
        "unpaired_stems": sorted(spectrum_stems ^ instrument_stems),
        "valid_spectra": sum(lengths.values()),
        "points_per_spectrum": lengths,
        "distinct_grids": len(grids),
        "common_range_cm-1": common_range,
        "byte_identical_txt": [names for names in content.values() if len(names) > 1],
        "numerically_identical_spectra": [names for names in numeric_content.values() if len(names) > 1],
        "negative_intensity": negative,
        "constant_intensity": constant,
        "invalid_spectra": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=DEFAULT_ARCHIVE)
    args = parser.parse_args()
    if not args.archive.is_file():
        parser.error(f"archive introuvable : {args.archive}")
    print(json.dumps(inspect(args.archive), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
