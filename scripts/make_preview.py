"""Render site/preview.png: the map with only the title, a subtitle and the byline, for link previews.

    python scripts/make_og_image.py
"""
import http.server
import functools
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

SITE = Path(__file__).resolve().parent.parent / "site"
OUT = SITE / "preview.png"

SUBTITLE = "A Distribution of Australia's Honorific Stores"

HIDE = """
#search, #dist, .legend, .credit,
.maplibregl-ctrl-top-right, .maplibregl-ctrl-bottom-right,
.maplibregl-ctrl-bottom-left, .maplibregl-ctrl-top-left { display: none !important; }
#counts { color: #a3a7b1; margin-bottom: 18px; }
"""


def main():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    handler = functools.partial(Quiet, directory=str(SITE))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    try:
        with sync_playwright() as p:
            # Headed (window parked off-screen) so the WebGL2 glow layer gets a real GPU; headless drops it.
            browser = p.chromium.launch(channel="msedge", headless=False, args=["--window-position=-2400,0"])
            page = browser.new_page(viewport={"width": 1200, "height": 630})
            page.goto(url, wait_until="networkidle")
            page.wait_for_function("!document.getElementById('counts').textContent.includes('Loading')", timeout=60000)
            page.wait_for_function("window.glowSwapAt", timeout=60000)
            page.add_style_tag(content=HIDE)
            page.evaluate("t => { document.getElementById('counts').textContent = t; }", SUBTITLE)
            page.wait_for_timeout(4000)
            page.screenshot(path=str(OUT))
            browser.close()
    finally:
        server.shutdown()
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
