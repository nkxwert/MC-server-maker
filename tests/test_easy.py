"""Exercise the one-page controls with temporary servers and no external services."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from mc_server_maker.core import paths, server
from mc_server_maker.core.settings import AppSettings
from mc_server_maker.gui.app import MainWindow, ServerRunner, TunnelManager
from mc_server_maker.gui import theme


class EasyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.addCleanup(self.app.sendPostedEvents, None, QEvent.DeferredDelete)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for p in (patch.object(paths, 'BASE_DIR', self.root),
                  patch.object(paths, 'SERVERS_DIR', self.root / 'servers'),
                  patch.object(paths, 'RUNTIME_DIR', self.root / 'runtime'),
                  patch('mc_server_maker.gui.tabs.run_async'),
                  patch('mc_server_maker.gui.tabs.NetworkTab._public_ip', 'localhost'),
                  patch('mc_server_maker.gui.tabs.network.lan_ip', return_value='localhost')):
            p.start()
            self.addCleanup(p.stop)
        self.cfg = AppSettings.load()
        self.runner = ServerRunner()
        self.addCleanup(self.runner.deleteLater)

    def server(self, name='새 서버', software='paper', version='1.21.4'):
        folder = paths.SERVERS_DIR / name
        folder.mkdir(parents=True)
        m = server.ServerMeta(name, software, version, folder=folder)
        m.save()
        m.properties_path.write_text('# sample\ncustom=keep\nmax-players=1234\n', encoding='utf-8')
        return m

    def window(self):
        w = MainWindow(self.runner, self.cfg, TunnelManager(self.cfg, self.runner))
        self.addCleanup(w.deleteLater)
        return w

    def test_first_run_and_existing_preferences(self):
        self.assertEqual(self.cfg.interface, 'easy')
        self.cfg.path.write_text('{"theme":"light","future":2}')
        old = AppSettings.load()
        self.assertEqual(old.interface, 'advanced')
        old.interface = 'easy'
        old.save()
        self.assertEqual(AppSettings.load().interface, 'easy')
        self.assertEqual(json.loads(old.path.read_text())['future'], 2)

    def test_legacy_and_unknown_settings(self):
        m = self.server(version='1.12.2')
        w = self.window()
        e = w.easy
        e.mode.setCurrentIndex(1)
        e.difficulty.setCurrentIndex(3)
        self.assertEqual(m.properties().get('gamemode'), '1')
        self.assertEqual(m.properties().get('difficulty'), '3')
        self.assertIn('# sample\ncustom=keep\nmax-players=1234', m.properties_path.read_text())
        e.sleep.setCurrentIndex(e.sleep.findData(10))
        saved = server.ServerMeta.load(m.folder)
        self.assertTrue(saved.sleep_when_empty)
        self.assertEqual(saved.sleep_minutes, 10)
        self.runner.metas[w.key] = saved
        self.runner.status[w.key] = 'running'
        self.runner._reset_idle(w.key)
        self.assertEqual(self.runner._idle[w.key].interval(), 600000)

    def test_live_mode_switch_preserves_selection_and_edits(self):
        m = self.server()
        self.server('2', 'fabric')
        w = self.window()
        w._select_folder(m.folder)
        w.show()
        self.app.processEvents()
        self.addCleanup(w.hide)
        e = w.easy
        e.maximum.setValue(33)
        e.pvp.click()
        self.assertFalse(m.properties().get_bool('pvp', True))
        self.assertEqual(w.stack.currentWidget(), e)
        for target in ('advanced', 'easy') * 3:
            w.open_preferences()
            dlg = w._prefs_page
            dlg.interface.setCurrentIndex(dlg.interface.findData(target))
            with patch('mc_server_maker.gui.app.autostart.supported', return_value=False):
                w._save_preferences(dlg)
            self.app.processEvents()
            self.app.sendPostedEvents(None, QEvent.DeferredDelete)
            self.assertEqual(AppSettings.load().interface, target)
            self.assertEqual(w.key, str(m.folder))
            self.assertIs(w.runner, self.runner)
            self.assertIs(w.easy, e)
            self.assertEqual(w.side.isHidden(), target == 'easy')
            self.assertEqual(w.stack.currentWidget() is e, target == 'easy')
            self.assertEqual(w.settings_tab.max_players.value(), 33)
            self.assertEqual(e.maximum.value(), 33)
        self.assertEqual(theme.C['button'], theme.DARK['button'])

    def test_write_failures_and_retry(self):
        m = self.server()
        w = self.window()
        old = m.properties_path.read_bytes()
        with patch('os.replace', side_effect=OSError('full')), patch('mc_server_maker.gui.easy.QMessageBox.warning') as warn:
            w.easy.maximum.setValue(55)
            w.easy.sleep.setCurrentIndex(1)
            self.assertEqual(warn.call_count, 2)
        self.assertEqual(w.easy.maximum.value(), 1234)
        self.assertEqual(w.easy.sleep.currentData(), 0)
        self.assertEqual(m.properties_path.read_bytes(), old)
        self.assertFalse(list(m.folder.glob('*.tmp')))
        w.easy.maximum.setValue(55)
        self.assertEqual(m.properties().get_int('max-players'), 55)

    def test_addon_search_and_return(self):
        m = self.server()
        other = self.server('Vanilla', 'vanilla')
        w = self.window()
        w.show()
        self.addCleanup(w.hide)
        self.app.processEvents()
        w._select_folder(m.folder)
        with patch('mc_server_maker.gui.browse.run_async'), patch.object(w.addons_tab.browser, 'reload') as reload:
            w.easy.query.setText('test')
            w.easy.search.click()
            self.app.processEvents()
            self.assertTrue(w.addons_tab.browser.isVisible())
            self.assertEqual(w.addons_tab.browser.query.text(), 'test')
            reload.assert_called_once()
            w.home_button.click()
            self.assertTrue(w.easy.isVisible())
            w._select_folder(other.folder)
            self.assertFalse(w.easy.search.isEnabled())
            self.assertFalse(w.easy.query.text())

    def test_huge_setting_and_different_servers(self):
        m = self.server()
        other = self.server('another')
        m.properties_path.write_text('max-players=9999999999999999\n')
        w = self.window()
        w._select_folder(m.folder)
        self.assertEqual(w.easy.maximum.value(), 2147483647)
        w._select_folder(other.folder)
        self.assertEqual(w.easy.maximum.value(), 1234)
        self.assertEqual(m.properties_path.read_text(), 'max-players=9999999999999999\n')

    def test_creation_defaults_and_software(self):
        from mc_server_maker.gui.create_dialog import CreateServerDialog, PROVIDERS
        w = self.window()
        with patch('mc_server_maker.gui.create_dialog.run_async',
                   side_effect=lambda fetch, done, fail: done((['1.21.4'], None))):
            for simple in (True, False):
                dlg = CreateServerDialog(w, simple=simple)
                if simple:
                    self.assertEqual(dlg.simple_provider.count(), 6)
                    for i, provider in enumerate(PROVIDERS):
                        dlg.simple_provider.setCurrentIndex(i)
                        self.assertEqual(dlg._provider().id, provider.id)
                dlg.name.setText('새로운 서버')
                dlg.eula.setChecked(True)
                dlg._accept()
                self.assertEqual(dlg.options.mc_version, '1.21.4')
                self.assertEqual(dlg.options.sleep_when_empty, simple)

    def test_background_switch_while_loading(self):
        from mc_server_maker.gui.easy import Banner, read_background
        from PySide6.QtGui import QImage
        b = Banner()
        self.addCleanup(b.deleteLater)
        path = str(self.root / '내 월드.png')
        im = QImage(2048, 1024, QImage.Format_RGB32)
        im.fill(0)
        self.assertTrue(im.save(path))
        with patch('mc_server_maker.gui.easy.run_async') as worker:
            b.set_source('missing')
            b.set_source(path)
            worker.assert_called_once()
            worker.call_args.args[2]('stale')
            self.assertEqual(worker.call_count, 2)
            work, finish, fail = worker.call_args.args
            finish(work(None))
            self.assertEqual(b.image.width(), 1700)
            self.assertFalse(b.loading)
        with self.assertRaises(ValueError):
            read_background(str(self.root / 'missing.png'))
