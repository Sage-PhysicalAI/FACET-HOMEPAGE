import os, sys, urllib.parse
from playwright.sync_api import sync_playwright
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy)
    for w in (1400, 390):
        pg = b.new_page(viewport={"width":w,"height":900})
        errs=[]; pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8777/index.html", wait_until="networkidle")
        h = pg.evaluate("document.body.scrollHeight")
        for y in range(0,h,700): pg.evaluate(f"scrollTo(0,{y})"); pg.wait_for_timeout(150)
        pg.wait_for_timeout(1500)
        print(w, "scrollW", pg.evaluate("document.documentElement.scrollWidth"), "height", h, "errors", errs)
        print(pg.evaluate("""[...document.querySelectorAll('main *')].filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.right>innerWidth+1&&!e.closest('pre,.ds-wrap,.tab-pane,svg,.js-plotly-plot')}).slice(0,8).map(e=>e.tagName+'.'+e.className+' '+Math.round(e.getBoundingClientRect().right))"""))
        pg.close()
    b.close()
