"""In-window "Install now / Later" update prompt for the pywebview desktop app.

The prompt is injected into the running page as a plain-DOM overlay, so it
works without rebuilding the React frontend. JavaScript talks back to Python
through pywebview's js_api bridge (window.pywebview.api.*).
"""

from __future__ import annotations

import json
import threading
from typing import Optional

from src import updater
from src.version import __version__

_OVERLAY_JS = r"""
(function (info) {
  if (document.getElementById('tf-update-overlay')) return;
  var o = document.createElement('div');
  o.id = 'tf-update-overlay';
  o.style.cssText = 'position:fixed;inset:0;z-index:2147483647;background:rgba(15,23,42,.55);' +
    'display:flex;align-items:center;justify-content:center;font-family:Segoe UI,system-ui,sans-serif';
  var card = document.createElement('div');
  card.style.cssText = 'background:#fff;color:#0f172a;border-radius:12px;padding:24px 28px;width:min(460px,92vw);' +
    'box-shadow:0 20px 50px rgba(0,0,0,.3)';
  var h = document.createElement('div');
  h.style.cssText = 'font-size:18px;font-weight:600;margin-bottom:6px';
  h.textContent = info.mandatory ? 'Required update available' : 'Update available';
  var sub = document.createElement('div');
  sub.style.cssText = 'font-size:14px;color:#475569;margin-bottom:12px';
  sub.textContent = 'TallyFlow v' + info.version + ' is ready to install (you have v' + info.current + ').' +
    (info.mandatory ? ' This update is required to continue.' : '');
  var notes = document.createElement('pre');
  notes.style.cssText = 'white-space:pre-wrap;font:13px Segoe UI,system-ui,sans-serif;background:#f1f5f9;' +
    'border-radius:8px;padding:10px 12px;max-height:180px;overflow:auto;margin:0 0 14px';
  notes.textContent = info.notes || 'Bug fixes and improvements.';
  var status = document.createElement('div');
  status.id = 'tf-update-status';
  status.style.cssText = 'font-size:13px;color:#475569;min-height:18px;margin-bottom:12px';
  var row = document.createElement('div');
  row.style.cssText = 'display:flex;gap:10px;justify-content:flex-end';
  function btn(label, primary) {
    var b = document.createElement('button');
    b.textContent = label;
    b.style.cssText = 'font:600 14px Segoe UI,system-ui,sans-serif;padding:9px 18px;border-radius:8px;cursor:pointer;' +
      (primary ? 'background:#2563eb;color:#fff;border:1px solid #2563eb' : 'background:#fff;color:#0f172a;border:1px solid #cbd5e1');
    return b;
  }
  var install = btn('Install now', true);
  install.id = 'tf-update-install';
  install.onclick = function () {
    install.disabled = true; if (later) later.disabled = true;
    install.textContent = 'Installing...';
    status.textContent = 'Downloading update...';
    window.pywebview.api.install_update();
  };
  var later = null;
  if (!info.mandatory) {
    later = btn('Later', false);
    later.onclick = function () { o.remove(); window.pywebview.api.dismiss_update(); };
    row.appendChild(later);
  }
  row.appendChild(install);
  card.append(h, sub, notes, status, row);
  o.appendChild(card);
  document.body.appendChild(o);
  install.focus();
  window.tfUpdateStatus = function (text, failed) {
    status.textContent = text;
    status.style.color = failed ? '#b91c1c' : '#475569';
    if (failed) {
      install.disabled = false; install.textContent = 'Retry';
      if (later) later.disabled = false;
    }
  };
})(%s);
"""


class UpdateController:
    """Checks for updates in the background and drives the overlay."""

    def __init__(self) -> None:
        self._window = None
        self._info: Optional[updater.UpdateInfo] = None
        self._page_loaded = False
        self._lock = threading.Lock()
        self._installing = False
        self._dismissed = False
        # Exposed to JavaScript as window.pywebview.api
        self.js_api = _JsApi(self)

    def attach(self, window) -> None:
        self._window = window
        window.events.loaded += self._on_loaded

    def start_background_check(self) -> None:
        threading.Thread(target=self._check, daemon=True, name="update-check").start()

    def _check(self) -> None:
        info = updater.check_for_update()
        if not info:
            return
        with self._lock:
            self._info = info
        # Pre-download so "Install now" is instant; ignore failures here.
        threading.Thread(target=self._predownload, daemon=True, name="update-predownload").start()
        if self._page_loaded:
            self._show()

    def _predownload(self) -> None:
        try:
            if self._info:
                updater.download_update(self._info)
        except Exception as e:
            updater.logger.info("Background download failed (will retry on install): %s", e)

    def _on_loaded(self) -> None:
        self._page_loaded = True
        if self._info:  # re-show after every page (re)load until installed or dismissed
            self._show()

    def _show(self) -> None:
        info = self._info
        if not info or not self._window or self._installing or self._dismissed:
            return
        payload = json.dumps({"version": info.version, "current": __version__,
                              "mandatory": info.mandatory, "notes": info.notes})
        try:
            self._window.evaluate_js(_OVERLAY_JS % payload)
        except Exception as e:
            updater.logger.warning("Could not show update prompt: %s", e)

    def dismiss(self) -> None:
        """'Later' clicked: stop showing the prompt until the next app start."""
        if self._info and not self._info.mandatory:
            self._dismissed = True

    def _status(self, text: str, failed: bool = False) -> None:
        try:
            self._window.evaluate_js(f"window.tfUpdateStatus && window.tfUpdateStatus({json.dumps(text)}, {str(failed).lower()})")
        except Exception:
            pass

    def install(self) -> None:
        info = self._info
        if not info or self._installing:
            return
        self._installing = True
        last = {"pct": -1}

        def progress(done: int, total: int) -> None:
            pct = int(done * 100 / total) if total else 0
            if pct != last["pct"]:
                last["pct"] = pct
                self._status(f"Downloading update... {pct}%")

        try:
            path = updater.download_update(info, progress)
            self._status("Installing - TallyFlow will restart automatically...")
            updater.apply_update(path)  # exits the process in the packaged app
        except Exception as e:
            updater.logger.error("Update failed: %s", e)
            self._installing = False
            self._status(f"Update failed: {e}. Check your internet connection and try again.", failed=True)


class _JsApi:
    """Only public methods here are callable from JavaScript."""

    def __init__(self, controller: UpdateController) -> None:
        self._controller = controller

    def install_update(self) -> None:
        self._controller.install()

    def dismiss_update(self) -> None:
        self._controller.dismiss()
