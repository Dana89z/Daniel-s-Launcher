import os
import sys
import webview #type: ignore
import app_log
from launcher.constants import LauncherFolder
from update_screen import run_with_screen
from updater import check_and_apply_update
from backend import LauncherAPI

try:
    import bottle
    import ui_bundle
except ImportError:
    bottle = None
    ui_bundle = None

app_log.configure(os.path.join(LauncherFolder, "logs"))
check_and_apply_update(run_with_screen)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
APP_ICON = os.path.join(APP_DIR, "app.ico")

if sys.platform == "win32":
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("DanielsLauncher.Launcher")
    except Exception:
        pass

THEME_BG = {
    "modrinth-dark": "#16181c",
    "amoled": "#000000",
    "midnight": "#060b18",
    "emerald": "#08120e",
    "obsidian": "#0b0714",
    "crimson": "#12070a",
    "cyber": "#051116",
    "sunset": "#140d07",
    "nord": "#161b24",
    "sakura": "#150b14",
    "light": "#f3f5f8"
}

api = LauncherAPI()
settings = api.get_settings()
bg_color = THEME_BG.get(settings.get("theme", "modrinth-dark"), "#16181c")

if ui_bundle is not None and bottle is not None:
    wsgi_app = bottle.Bottle()

    @wsgi_app.route("/")
    @wsgi_app.route("/<filename:path>")
    def serve_embedded(filename="index.html"):
        res = ui_bundle.get_asset(filename or "index.html")
        if not res:
            bottle.abort(404)
        data, ctype = res
        bottle.response.content_type = ctype
        bottle.response.set_header("Cache-Control", "no-store")
        return data

    app_target = wsgi_app
    use_http_server = False
else:
    app_target = os.path.join(APP_DIR, "ui", "index.html")
    use_http_server = True

window = webview.create_window(
    "Daniel's Launcher",
    url=app_target,
    js_api=api,
    width=1240,
    height=780,
    min_size=(960, 620),
    frameless=True,
    easy_drag=False,
    resizable=True,
    background_color=bg_color,
    hidden="--tray" in sys.argv
)
api.set_window(window)
api.install_webview_recovery()
window.events.closed += lambda: api.shutdown()
webview.start(
    debug=False,
    http_server=use_http_server,
    private_mode=True,
    storage_path=api.get_webview_cache_dir(),
    icon=APP_ICON if os.path.isfile(APP_ICON) else None,
    func=api.win_hide_to_tray if "--tray" in sys.argv else None,
)
