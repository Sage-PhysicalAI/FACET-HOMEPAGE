import sys, os, urllib.parse
from playwright.sync_api import sync_playwright
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
w = int(sys.argv[1]); out = sys.argv[2]
hooks = [tuple(a.split(":",1)) for a in sys.argv[3:]]
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy)
    pg = b.new_page(viewport={"width": w, "height": 900})
    pg.goto("http://127.0.0.1:8777/", wait_until="networkidle"); pg.wait_for_timeout(2500)
    for i,(fid,t) in enumerate(hooks):
        pg.evaluate(f"window.__anims['{fid}']({t})")
        pg.wait_for_timeout(1600)
        el = pg.query_selector(f"#{fid}")
        el.scroll_into_view_if_needed(); pg.wait_for_timeout(400)
        el.screenshot(path=f"{out}_{i}.png")
    # overflow scan
    ov = pg.evaluate("""Array.from(document.querySelectorAll('body *')).filter(e=>{const r=e.getBoundingClientRect();return r.width>0 && r.right>document.documentElement.clientWidth+1 && getComputedStyle(e).position!=='fixed'}).slice(0,8).map(e=>e.tagName+'.'+e.className+' '+Math.round(e.getBoundingClientRect().right))""")
    print("overflow@%d:"%w, ov)
    b.close()
