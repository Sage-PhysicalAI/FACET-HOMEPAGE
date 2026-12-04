"""Screenshot one element at 2x device scale.

Entry: source tools/shotenv.sh && $PY tools/shot_el2x.py URL SELECTOR OUT.png [WIDTH]
"""
import os, sys, urllib.parse
from playwright.sync_api import sync_playwright
url, sel, out = sys.argv[1:4]; w = int(sys.argv[4]) if len(sys.argv) > 4 else 1400
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy); pg = b.new_page(viewport={"width": w, "height": 900}, device_scale_factor=2)
    pg.goto(url, wait_until="networkidle"); pg.wait_for_timeout(1500)
    el = pg.query_selector(sel); el.scroll_into_view_if_needed(); pg.wait_for_timeout(1500)
    el.screenshot(path=out); b.close()
