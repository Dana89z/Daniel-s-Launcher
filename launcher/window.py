import os
from urllib.parse import urlparse
import webbrowser

import webview #type: ignore

import app_log
from app_log import swallowed as log_swallowed


class WindowMixin:
    def install_webview_recovery(self):
        window = self._window
        if not window:
            return
        self._webview_hooks_done = False
        window.events.loaded += self._attach_webview_hooks
        window.events.restored += lambda: self._revive_webview("restored")
        window.events.maximized += lambda: self._revive_webview("maximized")

    def _native_parts(self):
        form = getattr(self._window, "native", None) if self._window else None
        view = getattr(form, "webview", None) if form is not None else None
        return form, view

    def _attach_webview_hooks(self):
        if getattr(self, "_webview_hooks_done", False):
            return
        form, view = self._native_parts()
        if form is None or view is None:
            return
        self._webview_hooks_done = True
        try:
            from Microsoft.Win32 import SystemEvents, SessionSwitchReason, PowerModes #type: ignore

            def on_session(sender, args):
                if args.Reason in (SessionSwitchReason.SessionUnlock, SessionSwitchReason.ConsoleConnect, SessionSwitchReason.RemoteConnect):
                    self._revive_webview("session unlock")

            def on_power(sender, args):
                if args.Mode == PowerModes.Resume:
                    self._revive_webview("resume from sleep")

            def on_display(sender, args):
                self._revive_webview("display change")

            SystemEvents.SessionSwitch += on_session
            SystemEvents.PowerModeChanged += on_power
            SystemEvents.DisplaySettingsChanged += on_display
            self._system_event_handlers = (on_session, on_power, on_display)
        except Exception:
            log_swallowed("Could not subscribe to Windows session events", expected=False)

        def hook_core():
            try:
                core = view.CoreWebView2
                if core is None:
                    return None

                def on_failed(sender, args):
                    kind = str(args.ProcessFailedKind)
                    app_log.event("WARNING", f"WebView2 process failed: {kind}")
                    if kind.startswith(("RenderProcess", "GpuProcess")):
                        self._run_on_ui(lambda: view.Reload())

                core.ProcessFailed += on_failed
                self._webview_failed_handler = on_failed
            except Exception:
                log_swallowed("Could not hook WebView2 ProcessFailed", expected=False)
            return None

        self._run_on_ui(hook_core)

    def _run_on_ui(self, fn):
        form, _ = self._native_parts()
        if form is None:
            return
        try:
            from System import Func, Type #type: ignore

            def wrapped():
                try:
                    fn()
                except Exception:
                    log_swallowed("UI thread callback failed", expected=False)
                return None

            if form.InvokeRequired:
                form.BeginInvoke(Func[Type](wrapped))
            else:
                wrapped()
        except Exception:
            log_swallowed("Could not dispatch to UI thread", expected=False)

    def _revive_webview(self, reason):
        form, view = self._native_parts()
        if form is None or view is None:
            return
        app_log.event("DEBUG", f"Reviving WebView2 after {reason}")

        def revive():
            from System.Windows.Forms import FormWindowState #type: ignore
            if form.WindowState == FormWindowState.Minimized:
                return
            view.Visible = False
            view.Visible = True
            view.Invalidate()
            if form.ContainsFocus:
                view.Focus()

        self._run_on_ui(revive)

    def win_minimize(self):
        if self._window:
            self._window.minimize()

    def win_toggle_maximize(self):
        if self._window:
            if self._maximized:
                self._window.restore()
                self._maximized = False
            else:
                self._window.maximize()
                self._maximized = True
        return self._maximized

    def win_running_servers(self):
        names = list(self._server_mgr.get_running_hosted_servers())
        sess = self.shared_session()
        if sess:
            names.append(sess["name"])
        return names

    def win_hide_to_tray(self):
        import pystray
        from PIL import Image

        if getattr(self, "_tray", None) or not self._window:
            return

        def show(icon, _item=None):
            icon.stop()
            self._tray = None
            self._window.show()
            self._window.restore()

        def quit_all(icon, _item=None):
            icon.stop()
            self._tray = None
            self.win_close()

        ico = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.ico")
        image = Image.open(ico) if os.path.isfile(ico) else Image.new("RGB", (64, 64), (27, 217, 106))
        menu = pystray.Menu(pystray.MenuItem("Open launcher", show, default=True),
                            pystray.MenuItem("Quit (stops servers)", quit_all))
        self._tray = pystray.Icon("DanielsLauncher", image, "Daniel's Launcher", menu)
        self._tray.run_detached()
        self._window.hide()

    def win_close(self):
        self.shutdown()
        if self._window:
            self._window.destroy()

    def pick_file(self, title="Select file", file_types=None):
        if not self._window:
            return None
        ft = tuple(file_types) if file_types else ("All files (*.*)",)
        res = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=os.path.expanduser("~"),
            allow_multiple=False,
            file_types=ft,
        )
        if res and len(res) > 0:
            return res[0]
        return None

    def pick_files(self, title="Select files", file_types=None):
        if not self._window:
            return []
        ft = tuple(file_types) if file_types else ("All files (*.*)",)
        res = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=ft)
        return list(res) if res else []

    def pick_folder(self, title="Select folder"):
        if not self._window:
            return None
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER, allow_multiple=False)
        if res and len(res) > 0:
            return res[0]
        return None

    def pick_save_file(self, default_name="modpack.zip", file_types=None):
        if not self._window:
            return None
        ft = tuple(file_types) if file_types else ("Modpack Archive (*.zip)", "All files (*.*)")
        clean_name = self._safe_name(default_name) or "modpack.zip"
        res = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            directory=self._backups_dir,
            save_filename=clean_name,
            file_types=ft,
        )
        if isinstance(res, str):
            return res
        if res and len(res) > 0:
            return res[0]
        return None

    def open_in_explorer(self, path):
        if path and os.path.exists(path):
            os.startfile(path)
            return True
        return False

    def open_external_url(self, url):
        u = str(url or "").strip()
        try:
            parsed = urlparse(u)
        except ValueError:
            return False
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return False
        webbrowser.open(u)
        return True
