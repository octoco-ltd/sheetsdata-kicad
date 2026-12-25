"""Makes the package KiCad installs, and the metadata its repository wants.

    python tools/build.py [https://address.of/the/package.zip]

writes dist/<identifier>-<version>.zip and, given the address the package will be
downloaded from, dist/<identifier>/metadata.json and icon.png for a merge request to
https://gitlab.com/kicad/addons/metadata. The same files give the same package.
"""

import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "plugins"))

from sheetsdata_kicad import IDENTIFIER, VERSION  # noqa: E402


def files():
    yield ROOT / "metadata.json"
    yield ROOT / "resources" / "icon.png"
    for path in sorted((ROOT / "plugins").rglob("*")):
        if path.is_file() and "__pycache__" not in path.parts and not path.name.startswith("."):
            yield path


def main() -> None:
    metadata = json.loads((ROOT / "metadata.json").read_text(encoding="utf-8"))
    [version] = metadata["versions"]
    assert metadata["identifier"] == IDENTIFIER, "the identifiers differ"
    assert version["version"] == VERSION, "the versions differ"
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    package = dist / f"{IDENTIFIER}-{VERSION}.zip"
    size = 0
    with zipfile.ZipFile(package, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files():
            entry = zipfile.ZipInfo(path.relative_to(ROOT).as_posix(), (2026, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            content = path.read_bytes()
            size += len(content)
            archive.writestr(entry, content)
    print(package, package.stat().st_size, "bytes")
    if len(sys.argv) > 1:
        version.update(
            download_url=sys.argv[1],
            download_sha256=hashlib.sha256(package.read_bytes()).hexdigest(),
            download_size=package.stat().st_size,
            install_size=size,
        )
        listing = dist / IDENTIFIER
        listing.mkdir(exist_ok=True)
        text = json.dumps(metadata, indent=2, ensure_ascii=False) + "\n"
        (listing / "metadata.json").write_text(text, encoding="utf-8")
        (listing / "icon.png").write_bytes((ROOT / "resources" / "icon.png").read_bytes())
        print(listing / "metadata.json")


if __name__ == "__main__":
    main()
