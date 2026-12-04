import sys, os, urllib.parse
from playwright.sync_api import sync_playwright
url = sys.argv[1]; out = sys.argv[2]; w = int(sys.argv[3]) if len(sys.argv)>3 else 1400
sel = sys.argv[4] if len(sys.argv)>4 else None
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy)
    pg = b.new_page(viewport={"width": w, "height": 900}, device_scale_factor=1)
    pg.on("console", lambda m: print("console:", m.text) if m.type in ("error","warning") else None)
    pg.goto(url, wait_until="networkidle"); pg.wait_for_timeout(3000)
    if sel:
        for i, el in enumerate(pg.query_selector_all(sel)):
            el.scroll_into_view_if_needed(); pg.wait_for_timeout(int(os.environ.get("WAIT","2500")))
            el.screenshot(path=out.replace(".png", f"_{i}.png"))
    else:
        h = pg.evaluate("document.body.scrollHeight")
        for y in range(0, h, 800):
            pg.evaluate(f"window.scrollTo(0,{y})"); pg.wait_for_timeout(300)
        pg.wait_for_timeout(2000)
        pg.screenshot(path=out, full_page=True)
    b.close()
