"""Makes the files of our own KiCad repository, from the released packages.

    python3 tools/repository.py FOLDER dist/com.sheetsdata.kicad-0.1.1.zip [more.zip ...]

FOLDER is what https://sheetsdata.com/kicad/ serves. Engineers add
https://sheetsdata.com/kicad/repository.json to KiCad's Plugin and Content Manager,
and KiCad looks there for new versions. The address must never change.

Release the package on GitHub first: this asks for it at its address and stops
unless what comes back is the very file given here. The versions FOLDER lists
already stay listed, and a released version is never changed. Nothing is written
when nothing is new, so KiCad does not fetch what it has.
"""

import argparse
import hashlib
import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

ADDRESS = "https://sheetsdata.com/kicad/"
RELEASES = "https://github.com/octoco-ltd/sheetsdata-kicad/releases/download/v{version}/{file}"
#: KiCad 9 reads this one only, KiCad 10 both; nothing we say needs the second.
SCHEMA = "https://go.kicad.org/pcm/schemas/v1"


class Stop(Exception):
    pass


def by_number(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


def listed(package: Path, releases: str) -> dict:
    """A package's own metadata, as a repository lists it."""
    data = package.read_bytes()
    with zipfile.ZipFile(package) as archive:
        metadata = json.loads(archive.read("metadata.json"))
        size = sum(entry.file_size for entry in archive.infolist())
    [version] = metadata["versions"]
    if any(name.startswith("download_") for name in version):
        raise Stop(f"{package.name}: the metadata inside a package has no download address")
    version.update(
        download_url=releases.format(version=version["version"], file=package.name),
        download_sha256=hashlib.sha256(data).hexdigest(),
        download_size=len(data),
        install_size=size,
    )
    metadata.pop("$schema", None)
    return metadata


def fetched(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as answer:
        return answer.read()


def together(packages: list, before: list) -> list:
    """All versions of each package, the newest first and its words for all."""
    found = {}
    for package in [*before, *packages]:
        found.setdefault(package["identifier"], []).append(package)
    result = []
    for identifier, given in sorted(found.items()):
        versions = {}
        for package in given:
            for version in package["versions"]:
                known = versions.setdefault(version["version"], (version, package))
                if known[0]["download_sha256"] != version["download_sha256"]:
                    raise Stop(
                        f"{identifier} {version['version']} is out already, as another file: "
                        "give the new one a new version"
                    )
        order = sorted(versions, key=by_number, reverse=True)
        newest = versions[order[0]][1]
        result.append({**newest, "versions": [versions[number][0] for number in order]})
    return result


def pictures(packages: list) -> bytes:
    """resources.zip: each package's icon, the same bytes for the same icons."""
    kept = io.BytesIO()
    with zipfile.ZipFile(kept, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in packages:
            with zipfile.ZipFile(path) as package:
                name = json.loads(package.read("metadata.json"))["identifier"]
                entry = zipfile.ZipInfo(f"{name}/icon.png", (2026, 1, 1, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.external_attr = 0o644 << 16
                archive.writestr(entry, package.read("resources/icon.png"))
    return kept.getvalue()


def as_text(content: dict) -> bytes:
    return (json.dumps(content, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def make(folder: Path, packages: list, *, address: str, releases: str, check: bool, now: int) -> bool:
    """Writes the three files. Whether anything changed."""
    old, before = {}, []
    if (folder / "repository.json").is_file():
        old = json.loads((folder / "repository.json").read_text(encoding="utf-8"))
        before = json.loads((folder / "packages.json").read_text(encoding="utf-8"))["packages"]
    new = [listed(package, releases) for package in packages]
    if check:
        for package, entry in zip(packages, new):
            url = entry["versions"][0]["download_url"]
            if fetched(url) != package.read_bytes():
                raise Stop(f"{url} is not {package}: release this very file first")
    entries = together(new, before)
    newest = [
        package
        for package, entry in zip(packages, new)
        if any(
            e["identifier"] == entry["identifier"]
            and e["versions"][0]["version"] == entry["versions"][0]["version"]
            for e in entries
        )
    ]
    files = {"packages.json": as_text({"packages": entries})}
    if newest:
        files["resources.zip"] = pictures(newest)
    else:  # an older version was added: the icon stays the newest one's
        files["resources.zip"] = (folder / "resources.zip").read_bytes()

    def reference(kind: str, file: str) -> dict:
        """KiCad fetches a file again only when its time here is a new one."""
        sha256 = hashlib.sha256(files[file]).hexdigest()
        known = old.get(kind, {})
        stamp = known["update_timestamp"] if known.get("sha256") == sha256 else now
        return {
            # Its hash in the address: no cache on the way gives an older one.
            "url": f"{address}{file}?v={sha256[:12]}",
            "sha256": sha256,
            "update_timestamp": stamp,
            "update_time_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(stamp)),
        }

    author = entries[0]["author"]
    files["repository.json"] = as_text(
        {
            "$schema": SCHEMA,
            "name": "SheetsData",
            "maintainer": {"name": "SheetsData", "contact": author["contact"]},
            "packages": reference("packages", "packages.json"),
            "resources": reference("resources", "resources.zip"),
        }
    )
    folder.mkdir(parents=True, exist_ok=True)
    changed = False
    for file, content in files.items():
        path = folder / file
        if not path.is_file() or path.read_bytes() != content:
            path.write_bytes(content)
            changed = True
    return changed


def main(argv: list) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("packages", type=Path, nargs="+")
    test = parser.add_argument_group("to try it out elsewhere")
    test.add_argument("--address", default=ADDRESS, help="where FOLDER is served")
    test.add_argument("--releases", default=RELEASES, help="a package's address")
    test.add_argument("--unchecked", action="store_true", help="don't fetch the packages")
    given = parser.parse_args(argv)
    try:
        changed = make(
            given.folder,
            given.packages,
            address=given.address,
            releases=given.releases,
            check=not given.unchecked,
            now=int(time.time()),
        )
    except Stop as why:
        print(why, file=sys.stderr)
        return 1
    print(f"{given.folder}: {'written' if changed else 'nothing new'}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
