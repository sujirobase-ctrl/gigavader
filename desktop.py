"""BUIDL 2.0 desktop entry point (Edge WebView2 + Python)."""
import ctypes
import os
import sys
import threading
import time
from pathlib import Path

import webview
from src.desktop import DesktopAPI, DesktopController, VERSION


def main():
    base = Path(getattr(sys, '_MEIPASS', Path(__file__).parent)) / 'desktop_ui'
    html = (base / 'template.html').read_text(encoding='utf-8')
    script = (base / 'app.js').read_text(encoding='utf-8')
    state = Path(os.environ.get('LOCALAPPDATA', Path.home())) / 'BUIDL' / 'desktop-1.4'
    controller = DesktopController(state, default_destination=Path.home() / 'Downloads' / 'BUIDL')
    window = webview.create_window(f'BUIDL {VERSION} — Dark Purple', html=html + '<script>' + script + '</script></body></html>',
        js_api=DesktopAPI(controller), width=1440, height=900, min_size=(850, 620), background_color='#16151f')
    def style_titlebar(theme=None):
        try:
            if theme is None:
                theme = controller.settings.get('theme', 'dark')
            enabled = ctypes.c_int(0 if theme == 'light' else 1)
            handle = int(window.native.Handle.ToInt64())
            ctypes.windll.dwmapi.DwmSetWindowAttribute(handle, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))
        except (AttributeError, OSError):
            pass
    def watch_titlebar():
        last = None
        while True:
            theme = controller.settings.get('theme', 'dark')
            if theme != last:
                style_titlebar(theme)
                last = theme
            time.sleep(0.4)
    window.events.shown += style_titlebar
    controller.window = window
    window.events.closing += controller.close
    threading.Thread(target=watch_titlebar, daemon=True).start()
    webview.start(gui='edgechromium', private_mode=True, icon=str(base / 'buidl.ico'))


if __name__ == '__main__':
    main()
