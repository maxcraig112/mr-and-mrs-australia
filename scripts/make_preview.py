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

TITLE_RIGHT = """
#panel { left: auto !important; right: 48px; text-align: right; }
#byline { left: auto !important; right: 48px; margin: 0 -8px 0 0; }
"""

HIDE = """
#search, #dist, .legend, .credit, .maplibregl-popup,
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
            # South-east Australia (Brisbane to Tasmania, where nearly all the dots are) on the left,
            # zoomed in, no state outlines, dots with a soft glow; the title moves to the right.
            page.add_style_tag(content=TITLE_RIGHT)
            page.evaluate("""() => {
              for (const id of ['state-glow', 'state-line', 'suburb-glow', 'suburb-line'])
                if (map.getLayer(id)) map.setLayoutProperty(id, 'visibility', 'none');
              map.setPaintProperty('store-halo', 'circle-radius', 6);
              map.setPaintProperty('store-halo', 'circle-opacity', 0.4);
              map.setPaintProperty('stores', 'circle-radius', 2.2);
              map.fitBounds([[134.0, -43.8], [154.0, -25.3]],
                            { padding: { top: 12, bottom: 12, left: 16, right: 470 }, animate: false });
              const west = map.project([134.0, -34]).x;   // pin the map to the left edge
              map.panBy([west - 16, 0], { animate: false });
            }""")
            page.evaluate("t => { document.getElementById('counts').textContent = t; }", SUBTITLE)
            page.wait_for_timeout(4000)
            page.screenshot(path=str(OUT))
            browser.close()
    finally:
        server.shutdown()
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
