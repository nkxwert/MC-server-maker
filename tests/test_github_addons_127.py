"""1.27: your own plugins from GitHub releases (search, install, updates)."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from mc_server_maker.core import github_addons as g


class _Meta:
    software = "paper"
    software_name = "Paper"

    def __init__(self):
        self.folder = Path(tempfile.mkdtemp())


def _jar(path: Path, name: str, version: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("plugin.yml", f"name: {name}\nversion: '{version}'\nmain: x.Y\n")


def _plugin(version="0.2.0"):
    return g.Plugin("nkxwert/fh-mc", "FHBattleRoyale", version, f"FHBattleRoyale-{version}.jar",
                    f"https://example.invalid/FHBattleRoyale-{version}.jar")


class GitHubAddonsTest(unittest.TestCase):
    def test_names_versions_and_repos(self):
        self.assertEqual(g.plugin_name("FHBattleRoyale-0.1.0.jar", "0.1.0"), "FHBattleRoyale")
        self.assertEqual(g.plugin_name("Cool_Plugin-v2.3.jar", "v2.3"), "Cool_Plugin")
        self.assertTrue(g.newer("0.10.0", "0.9.5"))
        self.assertFalse(g.newer("0.1.0", "0.1.0"))
        self.assertEqual(g.clean_repos("https://github.com/nkxwert/fh-mc.git, nkxwert/fh-mc, bad"), ["nkxwert/fh-mc"])

    def test_update_found_and_installed_over_the_old_jar(self):
        meta = _Meta()
        old = meta.folder / "plugins" / "FHBattleRoyale-0.1.0.jar"
        _jar(old, "FHBattleRoyale", "0.1.0")
        with mock.patch.object(g, "fetch", return_value=_plugin("0.2.0")):
            ups = g.check_updates(meta, ["nkxwert/fh-mc"])
        self.assertEqual([(u.title, u.old_version, u.new["version_number"]) for u in ups],
                         [("FHBattleRoyale", "0.1.0", "0.2.0")])

        def fake_download(url, dest, task=None, **_k):
            _jar(Path(dest), "FHBattleRoyale", "0.2.0")
        with mock.patch.object(g.net, "download", side_effect=fake_download):
            new = g.install(meta, ups[0].plugin, replace=ups[0].path)
        self.assertEqual(new.name, "FHBattleRoyale-0.2.0.jar")
        self.assertFalse(old.exists())
        with mock.patch.object(g, "fetch", return_value=_plugin("0.2.0")):
            self.assertEqual(g.check_updates(meta, ["nkxwert/fh-mc"]), [])

    def test_search_filters_by_words(self):
        with mock.patch.object(g, "fetch", return_value=_plugin()):
            self.assertEqual(len(g.search(["nkxwert/fh-mc"], "battle")), 1)
            self.assertEqual(g.search(["nkxwert/fh-mc"], "skyblock"), [])


if __name__ == "__main__":
    unittest.main()
