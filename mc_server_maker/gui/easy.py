"""Single-page controls for the current server. The runner and tools belong to MainWindow."""

from PySide6.QtCore import Qt, QRectF, QSignalBlocker, QSize
from PySide6.QtGui import QColor, QImageReader, QLinearGradient, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QDialogButtonBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QSpinBox, QVBoxLayout, QWidget,
)

from mc_server_maker.core import addons, paths, server as srv
from mc_server_maker.gui import theme
from mc_server_maker.gui.runner import RUNNING, SLEEPING, STARTING, STOPPING
from mc_server_maker.gui.tabs import PropertiesDialog, ToggleSwitch, UpgradeSection, set_spin
from mc_server_maker.gui.widgets import ask
from mc_server_maker.gui.workers import run_async
from mc_server_maker.i18n import t


def button(text, action, kind="ghost"):
    b = theme.set_kind(QPushButton(text), kind)
    b.clicked.connect(action)
    return b


def label(text, name=""):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setObjectName(name)
    return widget


def read_background(path):
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.isEmpty() or size.width() * size.height() > 40_000_000:
        raise ValueError(t("Choose an image up to 40 megapixels."))
    if size.width() > 1700 or size.height() > 1200:
        reader.setScaledSize(size.scaled(QSize(1700, 1200), Qt.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        raise ValueError(reader.errorString())
    return image


class Banner(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("EasyHero")
        self.default = QPixmap()
        self.image = self.default
        self.source = ""
        self.loading = False

    def set_source(self, path):
        if path == self.source:
            return
        self.source = path
        self.image = self.default
        self.setToolTip("")
        self.update()
        if path and not self.loading:
            self._load()

    def _load(self):
        # Only one decoder at a time, even when switching servers rapidly.
        self.loading = True
        path = self.source

        def finish(image=None, error=""):
            self.loading = False
            if self.source != path:
                if self.source:
                    self._load()
                return
            if error:
                self.setToolTip(error)
                if self.isVisible():
                    QMessageBox.warning(self, t("Background"), error)
            else:
                self.image = QPixmap.fromImage(image)
                self.update()

        run_async(lambda task: read_background(path), finish, lambda error: finish(error=error))

    def paintEvent(self, event):
        if self.image.isNull() and self.default.isNull():
            self.default = QPixmap(str(paths.resource("valley.jpg")))
            self.image = self.default
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 16, 16)
        painter.setClipPath(clip)
        painter.fillRect(self.rect(), QColor("#172d52"))
        if not self.image.isNull():
            scale = max(self.width() / self.image.width(), self.height() / self.image.height())
            source = QRectF(0, 0, self.width() / scale, self.height() / scale)
            source.moveCenter(QRectF(self.image.rect()).center())
            painter.setRenderHint(QPainter.SmoothPixmapTransform)
            painter.drawPixmap(QRectF(self.rect()), self.image, source)
        fade = QLinearGradient(0, 0, self.width(), 0)
        fade.setColorAt(0, QColor(4, 18, 44, 245))
        fade.setColorAt(.38, QColor(6, 21, 49, 195))
        fade.setColorAt(.88, QColor(6, 21, 49, 22))
        painter.fillRect(self.rect(), fade)
        painter.end()


class EasyPage(QScrollArea):
    def __init__(self, window):
        super().__init__()
        self.win = window
        self.loaded_key = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        self.setWidget(body)
        row = QHBoxLayout(body)
        row.setContentsMargins(16, 0, 16, 18)
        content = QWidget()
        content.setMaximumWidth(1024)
        row.addWidget(content)
        layout = QVBoxLayout(content)
        layout.setSpacing(16)
        layout.setContentsMargins(0, 10, 0, 0)
        mast = QHBoxLayout()
        icon = label("")
        icon.setPixmap(theme.icon_pixmap(paths.resource("icon.png"), 34))
        mast.addWidget(icon)
        mast.addWidget(label("Bartizan", "Big"))
        mast.addWidget(label(t("Easy mode"), "EasyBadge"))
        mast.addStretch()
        self.servers = QComboBox()
        self.servers.setMaximumWidth(190)
        self.servers.activated.connect(window.list.setCurrentRow)
        mast.addWidget(self.servers)
        mast.addWidget(button("+ " + t("New server"), window.create_server))
        mast.addWidget(button(t("App settings"), window.open_preferences))
        layout.addLayout(mast)

        self.banner = Banner()
        head = QVBoxLayout(self.banner)
        head.setContentsMargins(30, 24, 30, 24)
        head.setSpacing(9)
        self.status = label("", "HeroStatus")
        head.addWidget(self.status)
        name_row = QHBoxLayout()
        self.name = label("", "HeroTitle")
        self.name.setMinimumWidth(10)
        self.name.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)
        name_row.addWidget(self.name)
        name_row.addWidget(button(t("Rename"), lambda: window.rename_server(window.meta)))
        name_row.addStretch()
        head.addLayout(name_row)
        self.message = label("")
        self.message.setWordWrap(True)
        head.addWidget(self.message)
        actions = QHBoxLayout()
        self.start = button(t("Start with friends"), window.start_server, "primary")
        self.invite = button(t("Copy invitation"), self.copy_invite, "primary")
        self.stop = button(t("Stop"), self.stop_server)
        self.restart = button(t("Save and restart"), window._restart)
        self.network = button(t("Network"), lambda: window._go_tab(window.network_tab))
        self.console = button(t("Console"), lambda: window._go_tab(window.console_tab))
        for b in (self.start, self.invite, self.stop, self.restart, self.network, self.console):
            b.setMinimumHeight(38)
            actions.addWidget(b)
        actions.addStretch()
        head.addLayout(actions)
        layout.addWidget(self.banner)

        self.game = QFrame()
        self.game.setObjectName("EasyCard")
        wrap = QVBoxLayout(self.game)
        wrap.setContentsMargins(22, 12, 22, 18)
        heading = QHBoxLayout()
        heading.addWidget(label(t("Game settings"), "PageTitle"))
        heading.addStretch()
        self.saved = label("", "EasyHint")
        heading.addWidget(self.saved)
        heading.addStretch()
        self.all_props = button(t("Search all settings"), self.edit_all, "link")
        heading.addWidget(self.all_props)
        wrap.addLayout(heading)
        self.mode = QComboBox()
        self.difficulty = QComboBox()
        for box, choices in ((self.mode, srv.GAMEMODES), (self.difficulty, srv.DIFFICULTIES)):
            for key, title in choices:
                box.addItem(t(title), key)
        self.maximum = QSpinBox(minimum=1, maximum=2147483647)
        self.maximum.setKeyboardTracking(False)
        self.version = button("", self.upgrade, "card")
        self.pvp = ToggleSwitch()
        self.sleep = QComboBox()
        self.mode.currentIndexChanged.connect(lambda: self.save_prop("gamemode", self.mode.currentData()))
        self.difficulty.currentIndexChanged.connect(lambda: self.save_prop("difficulty", self.difficulty.currentData()))
        self.maximum.valueChanged.connect(lambda value: self.save_prop("max-players", value))
        self.pvp.clicked.connect(lambda on: self.save_prop("pvp", on))
        self.sleep.currentIndexChanged.connect(self.save_sleep)
        self.controls = []
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(32)
        self.grid.setVerticalSpacing(14)
        wrap.addLayout(self.grid)
        for title, hint, control in (
            (t("Game mode"), t("Choose how to play."), self.mode),
            (t("Difficulty"), t("How strong are the monsters?"), self.difficulty),
            (t("Max players"), t("How many can join at once?"), self.maximum),
            (t("Game version"), t("Match your friends' version."), self.version),
            (t("Allow friendly fire"), t("Can players hurt each other?"), self.pvp),
            (t("Auto-stop"), t("After the last player leaves."), self.sleep),
        ):
            group = QWidget()
            fields = QHBoxLayout(group)
            fields.setContentsMargins(0, 0, 0, 0)
            texts = QVBoxLayout()
            texts.setSpacing(1)
            texts.addWidget(label(title, "ItemName"))
            desc = label(hint, "EasyHint")
            desc.setWordWrap(True)
            texts.addWidget(desc)
            fields.addLayout(texts, 1)
            control.setAccessibleName(title)
            if control is not self.pvp:
                control.setFixedWidth(145)
            fields.addWidget(control)
            self.controls.append(group)
        self.columns = 0
        self.reflow(2)
        layout.addWidget(self.game)

        extra = QFrame()
        extra.setObjectName("EasyCard")
        bottom = QVBoxLayout(extra)
        bottom.setContentsMargins(22, 12, 22, 18)
        heading = QHBoxLayout()
        heading.addWidget(label(t("Plugins and mods"), "PageTitle"))
        heading.addStretch()
        heading.addWidget(label(t("Software"), "EasyHint"))
        self.software = button("", self.upgrade, "card")
        heading.addWidget(self.software)
        bottom.addLayout(heading)
        search = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.returnPressed.connect(self.browse)
        search.addWidget(self.query, 1)
        self.search = button(t("Search"), self.browse, "primary")
        self.installed = button(t("Installed"), self.show_installed)
        search.addWidget(self.search)
        search.addWidget(self.installed)
        bottom.addLayout(search)
        layout.addWidget(extra)
        layout.addStretch()

    def reflow(self, columns):
        if columns == self.columns:
            return
        self.columns = columns
        for i, group in enumerate(self.controls):
            self.grid.removeWidget(group)
            self.grid.addWidget(group, i // columns, i % columns)
        self.grid.setColumnStretch(0, 1)
        self.grid.setColumnStretch(1, int(columns == 2))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow(2 if self.viewport().width() >= 735 else 1)

    def refresh(self):
        w = self.win
        m = w.meta
        if not m:
            return
        if self.loaded_key != w.key:
            self.query.clear()
            self.verticalScrollBar().setValue(0)
        self.loaded_key = w.key
        background = w.settings.backgrounds.get(w.key, "")
        self.banner.set_source(background if isinstance(background, str) else "")
        self.servers.clear()
        self.servers.addItems([server.name for server in w.servers])
        self.servers.setCurrentIndex(w.list.currentRow())
        self.servers.setVisible(len(w.servers) > 1)
        self.name.setText(self.name.fontMetrics().elidedText(m.name, Qt.ElideRight, 390))
        self.name.setToolTip(m.name)
        self.version.setText(m.mc_version + "  ▾")
        self.software.setText(m.software_name + "  ▾")
        kind = addons.kind_label(m)
        self.query.setPlaceholderText((t("Find plugins") if kind == "Plugins" else t("Find mods"))
                                      if kind else t("Vanilla does not support plugins or mods."))
        for widget in (self.query, self.search, self.installed):
            widget.setEnabled(bool(kind))
        try:
            props = m.properties()
        except OSError as exc:
            self.game.setEnabled(False)
            self.saved.setText(t("Could not read settings"))
            self.saved.setToolTip(str(exc))
            return
        self.game.setEnabled(True)
        with QSignalBlocker(self.mode), QSignalBlocker(self.difficulty), QSignalBlocker(self.maximum), QSignalBlocker(self.sleep):
            gm = srv.parse_choice(props.get("gamemode"), srv.GAMEMODES, "survival")
            diff = srv.parse_choice(props.get("difficulty"), srv.DIFFICULTIES, "easy")
            self.mode.setCurrentIndex(self.mode.findData(gm))
            self.difficulty.setCurrentIndex(self.difficulty.findData(diff))
            set_spin(self.maximum, props.get_int("max-players", 20))
            self.pvp.setChecked(props.get_bool("pvp", True))
            self.sleep.clear()
            self.sleep.addItem(t("Off"), 0)
            for n in sorted({1, 5, 10, 30, 60, m.sleep_minutes}):
                self.sleep.addItem(t("After {n} min", n=n), n)
            self.sleep.setCurrentIndex(self.sleep.findData(m.sleep_minutes if m.sleep_when_empty else 0))
        self.saved.setText(t("Changes save automatically."))

    def on_state(self, state_label):
        w = self.win
        if not w.meta:
            return
        r, key = w.runner, w.key
        state = r.state(key)
        running = r.is_running(key)
        sleeping = state == SLEEPING
        pending = key in r.pending and not sleeping
        started = state == RUNNING
        color = "#86f3c0" if started else "#ffd58a" if pending or state in (STARTING, STOPPING) else "#dce8fc"
        style = f"color: {color};"
        if self.status.styleSheet() != style:
            self.status.setStyleSheet(style)
        self.status.setText("●  " + (t("Checking connection...") if pending else state_label))
        self.start.setVisible(not running and not sleeping)
        self.start.setEnabled(not pending)
        self.stop.setVisible(running or sleeping)
        self.stop.setText(t("Stop waiting") if sleeping else t("Stop"))
        self.restart.setVisible(started)
        self.invite.setVisible(started)
        self.network.setVisible(started)
        self.console.setVisible(running or r.exits.get(key) == "crash")
        for b in (self.version, self.software):
            b.setEnabled(not running and not sleeping and not pending)
            b.setToolTip(t("Stop the server before changing versions.") if not b.isEnabled() else "")
        self.all_props.setEnabled(not sleeping and not pending and state not in (STARTING, STOPPING))
        for editor in (self.mode, self.difficulty, self.maximum, self.pvp, self.sleep):
            editor.setEnabled(not pending and state not in (STARTING, STOPPING))
        if sleeping:
            text = t("Keep Bartizan open. A Java login starts the server. Reconnect once it is ready. Stop cancels waiting.")
        elif started:
            text = t("Copy the invitation to share your address. Game changes apply after a restart.")
        elif state in (STARTING, STOPPING):
            text = t("Check the console for progress.")
        elif r.exits.get(key) == "crash":
            text = t("The server stopped unexpectedly. Check the console.")
        else:
            text = t("Start now or change the settings below.")
        self.message.setText(text)

    def writable(self):
        w = self.win
        if not w.meta or w.key != self.loaded_key:
            return False
        if w.key in w.runner.busy:
            self.refresh()
            QMessageBox.information(self, t("Save"), t("Wait until the current task on this server is finished."))
            return False
        return True

    def failed(self, exc):
        self.refresh()
        QMessageBox.warning(self, t("Save"), str(exc))

    def save_prop(self, key, value):
        if not self.writable():
            return
        m = self.win.meta
        if key == "gamemode":
            value = srv.gamemode_value(value, m.mc_version)
        elif key == "difficulty":
            value = srv.difficulty_value(value, m.mc_version)
        try:
            if not m.folder.is_dir():
                raise FileNotFoundError(t("Server folder not found."))
            props = m.properties()
            props.set(key, value)
            props.save()
        except OSError as exc:
            self.failed(exc)
            return
        self.saved.setText(t("Saved."))

    def save_sleep(self):
        if not self.writable():
            return
        w = self.win
        minutes = self.sleep.currentData()
        try:
            m = srv.ServerMeta.load(w.meta.folder)
            m.sleep_when_empty = bool(minutes)
            if minutes:
                m.sleep_minutes = minutes
            m.save()
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.failed(exc)
            return
        w.meta.sleep_minutes = m.sleep_minutes
        w.meta.sleep_when_empty = m.sleep_when_empty
        if w.key in w.runner.sleepers and not minutes:
            w.runner.stop(w.key)
        elif w.runner.is_running(w.key):
            w.runner.metas[w.key].sleep_minutes = m.sleep_minutes
            w.runner.set_sleep_enabled(w.key, bool(minutes))
        self.saved.setText(t("Saved."))

    def edit_all(self):
        if not self.writable():
            return
        try:
            dlg = PropertiesDialog(self, self.win.meta.properties_path)
        except OSError as exc:
            self.failed(exc)
            return
        if dlg.exec():
            self.win.reload()
        dlg.deleteLater()

    def upgrade(self):
        if not self.writable():
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(t("Server version"))
        layout = QVBoxLayout(dlg)
        area = QScrollArea()
        area.setWidgetResizable(True)
        section = UpgradeSection(self.win.runner, dlg.accept)
        section.set_server(self.win.meta)
        area.setWidget(section)
        layout.addWidget(area)
        buttons = QDialogButtonBox(QDialogButtonBox.Close)
        buttons.rejected.connect(dlg.reject)
        layout.addWidget(buttons)
        theme.fit_to_screen(dlg, 680, 600)
        if dlg.exec():
            self.win.reload()
        dlg.deleteLater()

    def browse(self):
        tab = self.win.addons_tab
        tab.browser.search_for(self.query.text().strip())
        tab.pages.button(1).click()
        self.win._go_tab(tab)

    def show_installed(self):
        self.win.addons_tab.pages.button(0).click()
        self.win._go_tab(self.win.addons_tab)

    def copy_invite(self):
        text = self.win.network_tab.invitation()
        if text:
            QApplication.clipboard().setText(text)
            self.message.setText(t("Copied") + " · " + " ".join(text.splitlines()[1:]))
        else:
            self.win._go_tab(self.win.network_tab)

    def stop_server(self):
        w = self.win
        if w.runner.state(w.key) != RUNNING or ask(
                self, t("Stop"), t("Save and stop? Connected players will be disconnected."),
                t("Stop"), t("Cancel")):
            w.runner.cancel_restart(w.key)
            w.runner.stop(w.key)
