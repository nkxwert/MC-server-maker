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


class Review127Test(unittest.TestCase):
    def test_other_plugin_with_same_prefix_is_never_replaced(self):
        meta = _Meta()
        _jar(meta.folder / "plugins" / "FH-Lobby-1.0.jar", "FHLobby", "1.0")
        p = g.Plugin("o/fh", "FH", "1.1", "FH-1.1.jar", "https://example.invalid/FH-1.1.jar")
        self.assertIsNone(g.installed_jar(meta, p))
        with mock.patch.object(g, "fetch", return_value=p):
            self.assertEqual(g.check_updates(meta, ["o/fh"]), [])

    def test_locked_old_jar_changes_nothing(self):
        meta = _Meta()
        old = meta.folder / "plugins" / "FHBattleRoyale-0.1.0.jar"
        _jar(old, "FHBattleRoyale", "0.1.0")
        real_replace = g.os.replace

        def locked(src, dst):
            if Path(src) == old:
                raise PermissionError("in use")
            return real_replace(src, dst)
        with mock.patch.object(g.os, "replace", side_effect=locked), \
                mock.patch.object(g.net, "download", side_effect=AssertionError("must not download")):
            with self.assertRaises(g.GitHubError):
                g.install(meta, _plugin("0.2.0"), replace=old)
        self.assertEqual(sorted(p.name for p in (meta.folder / "plugins").iterdir()), ["FHBattleRoyale-0.1.0.jar"])

    def test_failed_download_puts_the_old_jar_back(self):
        meta = _Meta()
        old = meta.folder / "plugins" / "FHBattleRoyale-0.1.0.jar"
        _jar(old, "FHBattleRoyale", "0.1.0")
        with mock.patch.object(g.net, "download", side_effect=g.net.NetError("offline")):
            with self.assertRaises(g.net.NetError):
                g.install(meta, _plugin("0.2.0"), replace=old)
        self.assertEqual(sorted(p.name for p in (meta.folder / "plugins").iterdir()), ["FHBattleRoyale-0.1.0.jar"])

    def test_trailing_zeros_are_the_same_version(self):
        self.assertFalse(g.newer("1.0.0", "1.0"))
        self.assertTrue(g.newer("1.0.1", "1.0"))

    def test_fetch_is_cached(self):
        g._cache.clear()
        with mock.patch.object(g, "_fetch", return_value=_plugin()) as f:
            g.fetch("nkxwert/fh-mc")
            g.fetch("nkxwert/FH-MC")
        self.assertEqual(f.call_count, 1)
        g._cache.clear()

    def test_settings_keep_only_text_repos(self):
        import json
        import os
        from mc_server_maker.core import paths
        from mc_server_maker.core.settings import AppSettings
        d = Path(tempfile.mkdtemp())
        with mock.patch.object(paths, "BASE_DIR", d):
            (d / "settings.json").write_text(json.dumps({"my_repos": ["a/b", None, 3]}), encoding="utf-8")
            self.assertEqual(AppSettings.load().my_repos, ["a/b"])
        self.assertTrue(os.path.isdir(d))


class CoreReview127Test(unittest.TestCase):
    def test_no_exclamation_mark_in_server_folders(self):
        from mc_server_maker.core import paths
        from mc_server_maker.core import server as srv
        d = Path(tempfile.mkdtemp())
        with mock.patch.object(paths, "SERVERS_DIR", d):
            self.assertEqual(srv.folder_name_for("Fun Server!").name, "Fun Server_")

    def test_properties_dont_grow_blank_lines(self):
        from mc_server_maker.core.properties import Properties
        f = Path(tempfile.mkdtemp()) / "server.properties"
        f.write_text("a=1\n", encoding="utf-8")
        for _ in range(5):
            Properties(f).save()
        self.assertEqual(f.read_text(encoding="utf-8"), "a=1\n")

    def test_recycle_bin_helper_is_windows_only(self):
        from mc_server_maker.core import trash
        if trash.os.name != "nt":
            self.assertIsNone(trash.move_to_recycle_bin(Path(tempfile.mkdtemp())))
