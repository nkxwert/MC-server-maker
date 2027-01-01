import json
import socket
import sys
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PySide6.QtWidgets import QApplication

from mc_server_maker.core.joincheck import _packet, _varint, login_request
from mc_server_maker.core.server import ServerMeta
from mc_server_maker.gui.runner import RUNNING, SLEEPING, STOPPED, STOPPING, ServerRunner


def request(intent=2):
    return _packet(0, _varint(765) + b'\x04test\x63\xdd' + bytes([intent])) + _packet(0, b'\x04Test' + bytes(16))


class SleepTest(unittest.TestCase):
    def test_protocol(self):
        data = request()
        for i in range(len(data)):
            self.assertIsNone(login_request(data[:i]))
        self.assertTrue(login_request(data))
        for bad in (request(1), b'\xff' * 5, b'\0', b'GET / HTTP/1.1', request().replace(b'Test', b'    ')):
            self.assertFalse(login_request(bad))

    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name) / '임시 서버'
        folder.mkdir()
        self.key = str(folder)
        self.meta = ServerMeta('Test', 'paper', '1.21', folder=folder, sleep_when_empty=True)
        self.meta.save()
        self.meta.properties_path.write_text("# test\n", encoding="utf-8")
        r = self.r = ServerRunner()
        self.addCleanup(r.deleteLater)
        r.metas[self.key] = self.meta
        r.status[self.key] = RUNNING
        r.players[self.key] = set()
        self.proc = r.procs[self.key] = Mock()
        self.proc.bytesAvailable.return_value = 0
        self.proc.write.side_effect = len

    def line(self, msg):
        self.r._emit_line(self.key, '[00:00:00 INFO]: ' + msg)

    def test_confirm_and_cancel(self):
        r, key = self.r, self.key
        r._check_empty(key)
        self.proc.write.assert_called_once_with(b'list\n')
        self.line('<Test> There are 0 of a max of 20 players online:')
        self.assertEqual(r.state(key), RUNNING)
        self.line('Test joined the game')
        self.line('There are 0 of a max of 20 players online:')
        self.app.processEvents()
        self.assertEqual(r.state(key), RUNNING)
        self.line('Test left the game')
        self.assertTrue(r._idle[key].isActive())
        r._check_empty(key)
        self.line('There are 0 of a max of 20 players online:')
        self.app.processEvents()
        self.assertEqual(r.state(key), STOPPING)
        self.proc.write.assert_called_with(b'stop\n')
        with patch('mc_server_maker.gui.runner.WakeListener') as listener:
            r._finished(key, 0)
            self.assertEqual(r.state(key), SLEEPING)
            r.stop(key)
            listener.return_value.close.assert_called_once()
            self.assertEqual(r.state(key), STOPPED)

    def test_manual_stop_and_abnormal_exit_never_listen(self):
        for code in (0, 1):
            self.r.status[self.key] = RUNNING
            self.r.stop(self.key, sleeping=True)
            if code == 0:
                self.r.stop(self.key)
            with patch('mc_server_maker.gui.runner.WakeListener') as listener:
                self.r._finished(self.key, code)
                listener.assert_not_called()
            self.assertEqual(self.r.state(self.key), STOPPED)

    def test_bind_failure_and_busy_cancellation(self):
        r, key = self.r, self.key
        with patch('mc_server_maker.gui.runner.WakeListener') as factory:
            listener = factory.return_value
            listener.bind_server.side_effect = OSError('busy')
            r.stop(key, sleeping=True)
            r._finished(key, 0)
            self.assertNotIn(key, r.pending)
            listener.close.assert_called_once()
            listener.bind_server.side_effect = None
            self.assertTrue(r._listen(key))
            r._set_state(key, SLEEPING)
            r.busy.add(key)
            wake = Mock()
            r.wake_requested.connect(wake)
            r._wake(key, listener)
            r.request_stop_all()
            r.busy.clear()
            r._wake(key, listener)
            wake.assert_not_called()
            self.assertFalse(r.sleepers)

    def test_disabled_and_late_response(self):
        self.r.set_sleep_enabled(self.key, False)
        self.r._check_empty(self.key)
        self.proc.write.assert_not_called()
        self.r.set_sleep_enabled(self.key, True)
        self.r._check_empty(self.key)
        self.r._checking[self.key] -= 20
        self.line('There are 0 of a max of 20 players online:')
        self.app.processEvents()
        self.assertEqual(self.r.state(self.key), RUNNING)

    def test_settings_save_error_retry_and_preservation(self):
        from mc_server_maker.gui.tabs import SettingsTab
        path = self.meta.folder / 'server-maker.json'
        data = json.loads(path.read_text())
        del data['sleep_when_empty']
        data['future'] = {'example': 1}
        path.write_text(json.dumps(data))
        original = path.read_bytes()
        self.meta.properties_path.write_bytes(b'# custom\r\nother=123')
        tab = SettingsTab(self.r, lambda: None)
        self.addCleanup(tab.deleteLater)
        tab.set_server(ServerMeta.load(self.meta.folder))
        self.assertFalse(tab.sleep_when_empty.isChecked())
        tab.sleep_when_empty.click()
        with patch('mc_server_maker.gui.tabs.QMessageBox') as dialogs:
            with patch('os.replace', side_effect=OSError('disk full')):
                tab.btn_save.click()
            dialogs.warning.assert_called_once()
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(path.with_name(path.name + '.tmp').exists())
            self.assertTrue(tab.btn_save.isEnabled())
            tab.btn_save.click()
        self.assertTrue(ServerMeta.load(self.meta.folder).sleep_when_empty)
        self.assertEqual(json.loads(path.read_text())['future'], data['future'])
        self.assertEqual(self.meta.properties_path.read_bytes(), b'# custom\r\nother=123')

    def test_invalid_address_keeps_process_running(self):
        self.meta.properties_path.write_text("server-port=0\n")
        self.r._check_empty(self.key)
        self.line('There are 0 of a max of 20 players online:')
        self.app.processEvents()
        self.assertEqual(self.r.state(self.key), RUNNING)
        self.proc.write.assert_called_once_with(b'list\n')

    def test_ready_and_rejoin_across_server_types(self):
        from mc_server_maker.gui.runner import STARTING
        for software in ('paper', 'purpur', 'vanilla', 'fabric', 'forge', 'neoforge'):
            with self.subTest(software=software):
                self.meta.software = software
                self.r.status[self.key] = STARTING
                self.line('Done (2.0s)! For help, type "help"')
                timer = self.r._idle[self.key]
                self.assertTrue(timer.isActive())
                self.r._check_empty(self.key)
                self.line('There are 0 of a max of 20 players online:')
                self.line('Test joined the game')
                self.app.processEvents()
                self.assertFalse(timer.isActive())
                self.assertEqual(self.r.state(self.key), RUNNING)
                self.line('Test left the game')
                self.assertTrue(timer.isActive())

    def test_missing_java_releases_reservation(self):
        from mc_server_maker.gui.app import MainWindow
        from mc_server_maker.core.server import ServerError
        r, key = self.r, self.key
        r.procs.clear()
        r.status[key] = SLEEPING
        win = Mock(runner=r)
        win.start_server.side_effect = ServerError('missing Java')
        MainWindow._wake_server(win, key)
        self.assertEqual(r.state(key), STOPPED)
        self.assertIn('missing Java', r.log_lines(key)[-1])

    def wait_until(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            self.app.processEvents()
            if predicate():
                return
            time.sleep(.01)
        self.fail('Timed out: ' + str(self.r.log_lines(self.key)[-4:]))

    @patch("mc_server_maker.gui.tabs.run_async", lambda *args, **kwargs: None)
    @patch("mc_server_maker.gui.tabs.NetworkTab._public_ip", "localhost")
    @patch("mc_server_maker.gui.tabs.network.lan_ip", lambda: "localhost")
    def test_local_login_restarts_once(self):
        from mc_server_maker.gui.app import MainWindow, TunnelManager
        from mc_server_maker.core.settings import AppSettings
        from mc_server_maker.core import server as srv
        host = socket.gethostbyname('localhost')
        with socket.socket() as probe:
            probe.bind((host, 0))
            port = probe.getsockname()[1]
        self.meta.properties_path.write_text(f'server-ip={host}\nserver-port={port}\nonline-mode=true\n')
        world = self.meta.folder / 'world'
        world.mkdir()
        marker = world / 'level.dat'
        marker.write_bytes(b'world data')
        script = """
import socket, sys
s = socket.socket()
s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind((sys.argv[1], int(sys.argv[2])))
s.listen()
print('[00:00:00 INFO]: Done (1.0s)! For help, type "help"')
for command in sys.stdin:
    if command.strip() == 'list':
        print('[00:00:00 INFO]: There are 0 of a max of 20 players online:')
    if command.strip() == 'stop':
        break
"""
        r, key = self.r, self.key
        r.procs.clear()
        r.status.clear()
        r.low_priority = False
        with patch.object(srv, 'list_servers', return_value=[self.meta]), \
                patch.object(srv, 'launch_command', return_value=[sys.executable, '-u', '-c', script, host, str(port)]) as launch:
            win = MainWindow(r, AppSettings(), TunnelManager(AppSettings(), r))
            self.addCleanup(win.deleteLater)
            self.addCleanup(r.stop_all, 1000)
            r.start(self.meta)
            self.wait_until(lambda: r.state(key) == RUNNING)
            self.assertEqual(r._idle[key].interval(), 300000)
            r._idle[key].start(1)
            self.wait_until(lambda: r.state(key) == SLEEPING)
            self.assertFalse(r.is_running(key))
            self.assertTrue(win.btn_stop.isEnabled())
            self.assertFalse(win.btn_start.isEnabled())
            with socket.create_connection((host, port), timeout=1) as client:
                client.sendall(request(1))
                self.wait_until(lambda: not r.sleepers[key].clients and client_readable(client))
            self.assertEqual(launch.call_count, 1)
            with socket.create_connection((host, port), timeout=1) as client:
                client.sendall(request())
                self.wait_until(lambda: r.state(key) == RUNNING)
                self.assertTrue(client.recv(1024))
            self.assertEqual(launch.call_count, 2)
            self.assertNotIn(key, r.pending)
            win.btn_stop.click()
            self.wait_until(lambda: r.state(key) == STOPPED)
            self.assertEqual(marker.read_bytes(), b'world data')


def client_readable(client):
    import select
    return bool(select.select([client], [], [], 0)[0])
