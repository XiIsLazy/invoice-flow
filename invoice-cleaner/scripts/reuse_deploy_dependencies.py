"""Reuse unchanged dependencies from a known deployment ZIP without downloading.

Only the listed package directories and one metadata version per distribution
are copied. Source code and config always come from the current checkout.
"""
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZipFile

VERSIONS = {
    "openpyxl": "3.1.5",
    "requests": "2.33.0",
    "et_xmlfile": "2.0.0",
    "charset_normalizer": "3.5.2",
    "idna": "3.20",
    "urllib3": "2.8.0",
    "certifi": "2026.7.22",
}


def reuse(source: Path, target: Path) -> None:
    allowed = set(VERSIONS) | {f"{name}-{version}.dist-info" for name, version in VERSIONS.items()}
    with ZipFile(source) as archive:
        for name, version in VERSIONS.items():
            metadata = archive.read(f"{name}-{version}.dist-info/METADATA").decode("utf-8")
            if f"\nVersion: {version}\n" not in metadata:
                raise ValueError(f"Dependency version mismatch: {name}")
            if not any(n.startswith(name + "/") for n in archive.namelist()):
                raise ValueError(f"Dependency package missing: {name}")
        for item in archive.infolist():
            path = PurePosixPath(item.filename)
            if not path.parts or path.parts[0] not in allowed:
                continue
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("Unsafe archive path")
            if (item.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError("Dependency archive contains a symlink")
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".so", ".pyd"}:
                continue
            archive.extract(item, target)
    print("Reused dependency versions:", VERSIONS)


if __name__ == "__main__":
    reuse(Path(sys.argv[1]), Path(sys.argv[2]))
