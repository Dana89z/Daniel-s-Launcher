import threading

import webview #type: ignore

from app_log import log

HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
body { margin: 0; height: 100vh; display: flex; flex-direction: column; justify-content: center; padding: 0 32px;
  box-sizing: border-box; background: #16181c; color: #e8eaed; font: 14px "Segoe UI", sans-serif; user-select: none; }
h1 { font-size: 17px; font-weight: 600; margin: 0 0 6px; }
p { margin: 0 0 16px; color: #a0a6ad; }
.track { height: 6px; border-radius: 3px; background: #2c3036; overflow: hidden; }
#bar { height: 100%; width: 0; background: #1bd96a; }
</style></head><body>
<h1>Updating Daniel's Launcher</h1>
<p>Version VERSION. It will open by itself when it's done. <span id="pct"></span></p>
<div class="track"><div id="bar"></div></div>
<script>function setPct(n) { document.getElementById("bar").style.width = n + "%"; document.getElementById("pct").textContent = n + "%"; }</script>
</body></html>"""


def run_with_screen(version, job):
    result = []
    started = threading.Event()
    finished = threading.Event()
    window = webview.create_window(
        "Daniel's Launcher", html=HTML.replace("VERSION", version), width=440, height=170,
        frameless=True, resizable=False, background_color="#16181c",
    )

    def work():
        started.set()
        shown = [-1]

        def on_progress(pct):
            if pct == shown[0] or shown[0] is None:
                return
            shown[0] = pct
            try:
                window.evaluate_js(f"setPct({pct})")
            except Exception:
                shown[0] = None
                log.warning("Could not show the update progress", exc_info=True)

        try:
            result.append(job(on_progress))
        finally:
            finished.set()
            try:
                window.destroy()
            except Exception:
                log.warning("Could not close the update screen", exc_info=True)

    try:
        webview.start(func=work)
    except Exception:
        log.exception("Could not open the update screen")
        if not started.is_set():
            return False
    finished.wait()
    return bool(result and result[0])
