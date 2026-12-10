"""1.28: servers of the same version share one copy of the server jar and its unpacked files."""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mc_server_maker.core import paths, providers
from mc_server_maker.core import server as srv
from mc_server_maker.core.tasks import Task


class SharedTest(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(paths, "SHARED_DIR", self.home / "shared"),
                        mock.patch.object(paths, "SERVERS_DIR", self.home / "servers")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _meta(self, name, launch=None, build="273"):
        folder = self.home / "servers" / name
        folder.mkdir(parents=True)
        (folder / "server.properties").write_text("server-port=25565\n")
        m = srv.ServerMeta(folder=folder, name=name, software="paper", mc_version="26.3", build=build,
                           java_path="java", java_major=25, launch=launch or {})
        m.save()
        return m

    def test_second_server_downloads_nothing(self):
        calls = []
        with mock.patch.object(providers.net, "download", side_effect=lambda url, dest, task=None, **k: (
                calls.append(url), Path(dest).write_bytes(b"jar"))):
            a = providers.shared_jar("paper", "26.3", "273", "https://x/paper.jar", Task())
            b = providers.shared_jar("paper", "26.3", "273", "https://x/paper.jar", Task())
        self.assertEqual(len(calls), 1)
        self.assertEqual(a, b)
        self.assertEqual(a["launch"], {"type": "shared", "dir": "paper-26.3-273", "jar": "paper-26.3-273.jar"})

    def test_launch_args_and_quoted_start_script(self):
        m = self._meta("A", {"type": "shared", "dir": "paper-26.3-273", "jar": "paper-26.3-273.jar"})
        args = srv.launch_args(m, windows=True)
        rel = Path("..") / ".." / "shared" / "paper-26.3-273"  # relative: no user name or "&" in it
        self.assertIn(f"-DbundlerRepoDir={rel}", args)
        self.assertEqual(args[-3:], ["-jar", str(rel / "paper-26.3-273.jar"), "nogui"])
        srv.write_start_scripts(m)
        bat = (m.folder / "start.bat").read_text(encoding="utf-8")
        self.assertIn(f'"-DbundlerRepoDir={rel}"', bat)
        self.assertIn("'-jar'", (m.folder / "start.sh").read_text(encoding="utf-8"))

    def test_move_old_server_to_shared_and_clean_up(self):
        import os
        import time
        import zipfile
        old = self._meta("Old")
        with zipfile.ZipFile(old.folder / "server.jar", "w") as z:
            z.writestr("META-INF/libraries.list", "h\tg:a:1\tg/a/1/a-1.jar\n")
            z.writestr("META-INF/versions.list", "h\t26.3\t26.3/paper-26.3.jar\n")
        for rel in ("libraries/g/a/1/a-1.jar", "versions/26.3/paper-26.3.jar", "cache/mojang_26.3.jar",
                    "libraries/plugin-lib/x.jar"):
            f = old.folder / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(b"y" * 1000)
        found, size = srv.duplicate_files([old])
        self.assertEqual([m.name for m in found], ["Old"])
        self.assertGreaterEqual(size, 4000)
        srv.move_to_shared(old)
        self.assertEqual(old.launch["type"], "shared")
        self.assertFalse((old.folder / "server.jar").exists())
        self.assertFalse((old.folder / "versions").exists() or (old.folder / "cache").exists())
        self.assertFalse((old.folder / "libraries" / "g").exists())
        self.assertTrue((old.folder / "libraries" / "plugin-lib" / "x.jar").exists())  # a plugin's library stays
        self.assertTrue((paths.SHARED_DIR / "paper-26.3-273" / "paper-26.3-273.jar").exists())
        self.assertFalse(srv.shared_jar_missing(old))
        # a version no server uses any more is removed (once it's older than 10 minutes), the used one stays
        unused = paths.SHARED_DIR / "paper-26.2-100"
        unused.mkdir()
        (unused / "paper-26.2-100.jar").write_bytes(b"z")
        long_ago = time.time() - 3600
        for d in (unused, paths.SHARED_DIR / "paper-26.3-273"):
            os.utime(d, (long_ago, long_ago))
        with mock.patch.object(paths, "SERVERS_DIR", self.home / "servers"):
            srv.remove_unused_shared()
        self.assertFalse(unused.exists())
        self.assertTrue((paths.SHARED_DIR / "paper-26.3-273").exists())

    def test_cleanup_skipped_when_a_server_file_cant_be_read(self):
        import os
        import time
        m = self._meta("B", {"type": "shared", "dir": "paper-26.3-2", "jar": "paper-26.3-2.jar"})
        d = paths.SHARED_DIR / "paper-26.3-2"
        d.mkdir(parents=True)
        os.utime(d, (time.time() - 3600,) * 2)
        with mock.patch.object(Path, "read_text", side_effect=OSError("locked")):
            srv.remove_unused_shared()
        self.assertTrue(d.exists())
        self.assertEqual(m.name, "B")

    def test_missing_jar_is_noticed(self):
        m = self._meta("Moved", {"type": "shared", "dir": "paper-26.3-273", "jar": "paper-26.3-273.jar"})
        self.assertTrue(srv.shared_jar_missing(m))


if __name__ == "__main__":
    unittest.main()


class WhitelistDefaultTest(SharedTest):
    def test_missing_setting_becomes_off(self):
        m = self._meta("W")
        self.assertTrue(srv.fix_default_whitelist(m))
        self.assertFalse(m.properties().get_bool("white-list", True))

    def test_games_default_on_with_empty_list_is_turned_off_once(self):
        m = self._meta("W2")
        p = m.properties()
        p.set("white-list", True)
        p.save()
        (m.folder / "whitelist.json").write_text("[]")
        self.assertTrue(srv.fix_default_whitelist(m))
        self.assertFalse(m.properties().get_bool("white-list", True))
        p = m.properties()  # the user turns it on later: stays on
        p.set("white-list", True)
        p.save()
        self.assertFalse(srv.fix_default_whitelist(srv.ServerMeta.load(m.folder)))
        self.assertTrue(m.properties().get_bool("white-list", False))

    def test_on_with_players_listed_stays_on(self):
        m = self._meta("W3")
        p = m.properties()
        p.set("white-list", True)
        p.save()
        (m.folder / "whitelist.json").write_text('[{"uuid": "x", "name": "Steve"}]')
        self.assertFalse(srv.fix_default_whitelist(m))
        self.assertTrue(m.properties().get_bool("white-list", False))
