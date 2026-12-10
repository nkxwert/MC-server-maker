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
        folder = paths.SHARED_DIR / "paper-26.3-273"
        self.assertIn(f"-DbundlerRepoDir={folder}", args)
        self.assertEqual(args[-3:], ["-jar", str(folder / "paper-26.3-273.jar"), "nogui"])
        with mock.patch.object(paths, "SHARED_DIR", self.home / "my files" / "shared"):
            srv.write_start_scripts(m)
        self.assertIn('"-DbundlerRepoDir=', (m.folder / "start.bat").read_text(encoding="utf-8"))

    def test_move_old_server_to_shared_and_clean_up(self):
        old = self._meta("Old")
        (old.folder / "server.jar").write_bytes(b"x" * 1000)
        for d in srv.DUPLICATE_DIRS:
            (old.folder / d).mkdir()
            (old.folder / d / "f").write_bytes(b"y" * 1000)
        found, size = srv.duplicate_files([old])
        self.assertEqual([m.name for m in found], ["Old"])
        self.assertGreaterEqual(size, 4000)
        srv.move_to_shared(old)
        self.assertEqual(old.launch["type"], "shared")
        self.assertFalse((old.folder / "server.jar").exists())
        self.assertFalse(any((old.folder / d).exists() for d in srv.DUPLICATE_DIRS))
        self.assertTrue((paths.SHARED_DIR / "paper-26.3-273" / "paper-26.3-273.jar").exists())
        self.assertFalse(srv.shared_jar_missing(old))
        # a version no server uses any more is removed, the used one stays
        (paths.SHARED_DIR / "paper-26.2-100").mkdir()
        (paths.SHARED_DIR / "paper-26.2-100" / "paper-26.2-100.jar").write_bytes(b"z")
        srv.remove_unused_shared([old])
        self.assertFalse((paths.SHARED_DIR / "paper-26.2-100").exists())
        self.assertTrue((paths.SHARED_DIR / "paper-26.3-273").exists())

    def test_missing_jar_is_noticed(self):
        m = self._meta("Moved", {"type": "shared", "dir": "paper-26.3-273", "jar": "paper-26.3-273.jar"})
        self.assertTrue(srv.shared_jar_missing(m))


if __name__ == "__main__":
    unittest.main()
