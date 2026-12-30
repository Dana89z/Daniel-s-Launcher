import os
import threading

from discord_rpc import DiscordRPCManager
from server_manager import ServerManager

from launcher.constants import CREATE_NO_WINDOW, LauncherFolder, RUNTIME_MAP
from launcher.backups import BackupsMixin
from launcher.content import ContentMixin
from launcher.core import CoreMixin
from launcher.crashes import CrashesMixin
from launcher.file_utils import FileUtilsMixin
from launcher.hosting import HostingMixin
from launcher.instance_files import InstanceFilesMixin
from launcher.instances import InstancesMixin
from launcher.java import JavaMixin
from launcher.launch import LaunchMixin
from launcher.modpack_export import ModpackExportMixin
from launcher.modpack_import import ModpackImportMixin
from launcher.modrinth import ModrinthMixin
from launcher.pack_sync import PackSyncMixin
from launcher.preflight import PreflightMixin
from launcher.servers import ServersMixin
from launcher.shared import SharedMixin
from launcher.sharing import SharingMixin
from launcher.system import SystemMixin
from launcher.updates import UpdatesMixin
from launcher.versions import VersionsMixin
from launcher.window import WindowMixin


class LauncherAPI(
    CoreMixin,
    WindowMixin,
    FileUtilsMixin,
    SystemMixin,
    JavaMixin,
    VersionsMixin,
    InstancesMixin,
    ModpackImportMixin,
    ModpackExportMixin,
    BackupsMixin,
    LaunchMixin,
    CrashesMixin,
    ContentMixin,
    InstanceFilesMixin,
    ServersMixin,
    ModrinthMixin,
    PackSyncMixin,
    HostingMixin,
    SharingMixin,
    UpdatesMixin,
    PreflightMixin,
    SharedMixin,
):
    def __init__(self):
        self._window = None
        self._maximized = False
        self._lock = threading.Lock()
        self._tasks = {}
        self._running_procs = {}
        self._running_started = {}
        self._launching = set()
        self._logs = {}
        self._manually_stopped = set()
        self._pending_crashes = []
        self._crash_history = {}
        self._cache = {}
        self._srv_allowed = None
        self._runtime_map = RUNTIME_MAP
        self._create_no_window = CREATE_NO_WINDOW
        self._app_dir = LauncherFolder
        self._ensure_dirs()
        saved = self.get_settings()
        custom_dir = saved.get("app_dir")
        if custom_dir and isinstance(custom_dir, str) and custom_dir.strip() and os.path.isdir(custom_dir.strip()):
            self._app_dir = custom_dir.strip()
            self._ensure_dirs()
        self._configure_logging()
        self._server_mgr = ServerManager(self)
        self._rpc = DiscordRPCManager(self)
        self._initialize_first_launch(saved)
        self._init_shared()
