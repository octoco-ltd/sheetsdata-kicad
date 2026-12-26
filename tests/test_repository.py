"""The files KiCad reads at our own address."""

import hashlib
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import repository

METADATA = json.loads((Path(__file__).resolve().parents[1] / "metadata.json").read_text("utf-8"))


class Repository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.site = self.root / "site"

    def package(self, version, words="", icon=b"icon", name=None):
        path = self.root / (name or f"com.sheetsdata.kicad-{version}.zip")
        metadata = json.loads(json.dumps(METADATA))
        metadata["versions"][0]["version"] = version
        metadata["description"] += words
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("metadata.json", json.dumps(metadata))
            archive.writestr("resources/icon.png", icon)
            archive.writestr("plugins/main.py", "print()")
        return path

    def make(self, *packages, now=1000, check=False):
        return repository.make(
            self.site, list(packages), address="https://sheetsdata.com/kicad/",
            releases=repository.RELEASES, check=check, now=now,
        )

    def read(self, file):
        return json.loads((self.site / file).read_text("utf-8"))

    def test_the_files_say_where_each_other_and_the_package_are(self):
        zipped = self.package("0.1.0")
        self.assertTrue(self.make(zipped))
        whole = self.read("repository.json")
        for kind, file in (("packages", "packages.json"), ("resources", "resources.zip")):
            sha256 = hashlib.sha256((self.site / file).read_bytes()).hexdigest()
            self.assertEqual(whole[kind]["sha256"], sha256)
            self.assertEqual(
                whole[kind]["url"], f"https://sheetsdata.com/kicad/{file}?v={sha256[:12]}"
            )
            self.assertEqual(whole[kind]["update_timestamp"], 1000)
        self.assertEqual(whole["packages"]["update_time_utc"][:4], "1970")
        [package] = self.read("packages.json")["packages"]
        [version] = package["versions"]
        self.assertEqual(version["runtime"], "ipc")
        self.assertEqual(
            version["download_url"],
            "https://github.com/octoco-ltd/sheetsdata-kicad/releases/download/v0.1.0/"
            "com.sheetsdata.kicad-0.1.0.zip",
        )
        self.assertEqual(version["download_size"], zipped.stat().st_size)
        self.assertEqual(
            version["download_sha256"], hashlib.sha256(zipped.read_bytes()).hexdigest()
        )
        with zipfile.ZipFile(self.site / "resources.zip") as archive:
            self.assertEqual(archive.namelist(), ["com.sheetsdata.kicad/icon.png"])

    def test_a_new_version_comes_first_and_the_old_one_stays(self):
        self.make(self.package("0.9.0"))
        self.assertTrue(self.make(self.package("0.10.0", " New words."), now=2000))
        [package] = self.read("packages.json")["packages"]
        self.assertEqual([v["version"] for v in package["versions"]], ["0.10.0", "0.9.0"])
        self.assertTrue(package["description"].endswith("New words."))
        whole = self.read("repository.json")
        self.assertEqual(whole["packages"]["update_timestamp"], 2000)
        self.assertEqual(whole["resources"]["update_timestamp"], 1000)  # the same icon

    def test_an_older_version_added_later_changes_no_words_and_no_icon(self):
        self.make(self.package("0.2.0", " New.", icon=b"new"))
        icon = (self.site / "resources.zip").read_bytes()
        self.make(self.package("0.1.0", icon=b"old"), now=2000)
        [package] = self.read("packages.json")["packages"]
        self.assertTrue(package["description"].endswith("New."))
        self.assertEqual((self.site / "resources.zip").read_bytes(), icon)

    def test_the_same_again_changes_nothing(self):
        zipped = self.package("0.1.0")
        self.make(zipped)
        before = {f.name: f.read_bytes() for f in self.site.iterdir()}
        self.assertFalse(self.make(zipped, now=9999))
        self.assertEqual({f.name: f.read_bytes() for f in self.site.iterdir()}, before)

    def test_a_released_version_is_never_changed(self):
        self.make(self.package("0.1.0"))
        before = (self.site / "packages.json").read_bytes()
        with self.assertRaisesRegex(repository.Stop, "a new version"):
            self.make(self.package("0.1.0", icon=b"other"))
        self.assertEqual((self.site / "packages.json").read_bytes(), before)

    def test_what_is_released_must_be_the_file_given(self):
        zipped = self.package("0.1.0")
        real = repository.fetched
        self.addCleanup(setattr, repository, "fetched", real)
        repository.fetched = lambda url: b"something else"
        with self.assertRaisesRegex(repository.Stop, "release this very file first"):
            self.make(zipped, check=True)
        self.assertFalse(self.site.exists())
        repository.fetched = lambda url: zipped.read_bytes()
        self.assertTrue(self.make(zipped, check=True))


if __name__ == "__main__":
    unittest.main()
