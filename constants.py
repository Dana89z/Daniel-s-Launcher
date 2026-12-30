import os
import subprocess


def get_data_root():
    appdata = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(appdata, "Daniel's Launcher")


user = os.path.expanduser("~")
minecraft_folder = os.path.join(user, "AppData", "Roaming", ".minecraft")
tlauncher_versions_folder = os.path.join(minecraft_folder, "versions")
LauncherFolder = get_data_root()
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

DEFAULT_SETTINGS = {
    "theme": "modrinth-dark",
    "liquid_glass": False,
    "accent": "#1bd96a",
    "username": "Player",
    "auto_memory": True,
    "memory_mb": 6144,
    "java_paths": {"25": "", "21": "", "17": "", "8": ""},
    "java_args": "",
    "env_vars": "",
    "fullscreen": False,
    "window_width": 854,
    "window_height": 480,
    "discord_rpc": True,
    "discord_show_menu": True,
    "discord_show_instance": True,
    "discord_show_server": True,
    "discord_show_elapsed": True,
    "discord_custom_menu_text": "",
    "telemetry": False,
    "sandbox_isolate": True,
    "max_downloads": 0,
    "max_writes": 10,
    "keep_unused_gb": 5,
    "app_dir": "",
    "getting_started_collapsed": False,
    "tried_appearance": False,
    "getting_started_done": False,
    "debug_logging": False,
}

RUNTIME_MAP = {
    "8": "jre-legacy",
    "17": "java-runtime-gamma",
    "21": "java-runtime-delta",
    "25": "java-runtime-epsilon",
}

CONTENT_FOLDER_MAP = {
    "mod": "mods",
    "resourcepack": "resourcepacks",
    "shader": "shaderpacks",
    "datapack": "datapacks",
    "config": "config",
}

CONTENT_DIR_NAMES = {
    "mods": "mod",
    "resourcepacks": "resourcepack",
    "shaderpacks": "shader",
    "datapacks": "datapack",
    "config": "config",
}

JUNK_NAMES = {"__macosx", ".ds_store", "thumbs.db", "desktop.ini"}
_SRV_AUTH_SALT = "DL_SRV_AUTH_9f4a2e71:"
_SRV_AUTH_HASHES = set()
