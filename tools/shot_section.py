"""Screenshot the page region from one heading id to the next heading.

Entry: source tools/shotenv.sh && $PY tools/shot_section.py URL HEADING_ID OUT.png [WIDTH]
"""
import os, sys, urllib.parse
from playwright.sync_api import sync_playwright
url, hid, out = sys.argv[1:4]; w = int(sys.argv[4]) if len(sys.argv) > 4 else 1400
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy); pg = b.new_page(viewport={"width": w, "height": 900})
    pg.goto(url, wait_until="networkidle"); pg.wait_for_timeout(1200)
    box = pg.evaluate("""(id) => { const h = document.getElementById(id); let e = h.nextElementSibling, last = h;
      while (e && e.tagName !== 'H2') { last = e; e = e.nextElementSibling; }
      const a = h.getBoundingClientRect(), z = last.getBoundingClientRect();
      return {x: a.left + scrollX - 8, y: a.top + scrollY - 8, width: Math.max(a.width, z.width) + 16, height: z.bottom - a.top + 16}; }""", hid)
    pg.screenshot(path=out, full_page=True, clip=box); b.close()
