"""App preferences (theme, language) saved in settings.json."""

import json
import os
from dataclasses import asdict, dataclass, field

from mc_server_maker.core import paths


def system_language() -> str:
    """'ko' on a Korean system, else 'en'."""
    try:
        if os.name == "nt":
            import ctypes

            return "ko" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x12 else "en"
        import locale

        lang = locale.getlocale()[0] or os.environ.get("LANG", "")
        return "ko" if lang.lower().startswith("ko") else "en"
    except (AttributeError, OSError, ValueError):
        return "en"


@dataclass
class AppSettings:
    theme: str = "dark"  # dark | light
    language: str = "en"  # en | ko
    low_resource: bool = True  # lower server priority, smaller memory footprint, quiet UI
    tunnel_address: str = ""  # last known playit.gg address
    tunnel_address_manual: bool = False  # typed by the user: the API's address doesn't replace it
    last_update_check: str = ""  # YYYY-MM-DD of the last automatic check
    notified_version: str = ""  # newest version we already told the user about
    last_run_version: str = ""  # to show "What's new" once after an update
    install_offered: bool = False  # the portable EXE asked once to move to the installed app
    notes_seen_version: str = ""  # newest version whose "What's new" was shown (never again, never older)
    autostart_server: str = ""  # server folder to start when Windows starts the app
    old_exes_checked: bool = False  # the installed app looked once for old downloaded Bartizan EXEs
    shared_offered: bool = False  # asked once to move existing servers' jars to the shared folder
    notify_app_updates: bool = True  # look for a new Bartizan when the app starts
    notify_addon_updates: bool = False  # look for plugin/mod updates when the app starts
    my_repos: list = field(default_factory=lambda: ["nkxwert/fh-mc"])  # your plugins on GitHub

    interface: str = "advanced"
    backgrounds: dict = field(default_factory=dict)  # server folder -> local image; never exported with a world

    @property
    def path(self):
        return paths.BASE_DIR / "settings.json"

    @classmethod
    def load(cls) -> "AppSettings":
        s = cls()
        if not s.path.exists():  # first run: speak the system's language
            s.language = system_language()
            s.interface = "easy"
            return s
        try:
            data = json.loads(s.path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return s
            s._extra = {k: v for k, v in data.items() if k not in cls.__dataclass_fields__}
            for k, default in asdict(cls()).items():
                v = data.get(k)
                if isinstance(v, type(default)):
                    if isinstance(v, list):  # a hand-edited file: keep only text entries
                        v = [x for x in v if isinstance(x, str)]
                    setattr(s, k, v)
            if s.interface not in ("easy", "advanced"):
                s.interface = "advanced"
        except (OSError, ValueError):
            pass
        return s

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")  # a crash mid-write keeps the old settings
        data = {**getattr(self, "_extra", {}), **asdict(self)}
        try:
            tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        finally:
            tmp.unlink(missing_ok=True)
