import os, urllib.parse
from playwright.sync_api import sync_playwright
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy); pg = b.new_page(viewport={"width":1400,"height":900})
    pg.on("console", lambda m: print("console:", m.type, m.text))
    pg.goto("http://127.0.0.1:8777/index.html", wait_until="networkidle"); pg.wait_for_timeout(1500)
    f = pg.query_selector("#fig-gallery"); f.scroll_into_view_if_needed()
    for k in (1,2,3):
        pg.query_selector_all(".gallery-tabs button")[k].click(); pg.wait_for_timeout(1500)
        f.screenshot(path=f"/liuyu2/project/annotation_release/work/homepage/shots/tab{k}.png")
    print(pg.evaluate("document.documentElement.scrollWidth"), pg.evaluate("[...document.querySelectorAll('.gallery-labels span')].length"))
    b.close()
