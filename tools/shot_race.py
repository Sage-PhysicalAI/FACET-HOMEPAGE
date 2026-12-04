"""Screenshot Figure 7 while its race and bar growth play, then after a bar click.

Entry: source tools/shotenv.sh && $PY tools/shot_race.py URL OUTDIR [WIDTH]
Writes race_0.6s.png, race_1.6s.png, race_5s.png and race_click.png (clicked the
ABC-130K Optical Flow bar) to OUTDIR, and prints console errors.
"""
import os, sys, urllib.parse
from playwright.sync_api import sync_playwright
url, out = sys.argv[1:3]; w = int(sys.argv[3]) if len(sys.argv) > 3 else 1400
pu = urllib.parse.urlparse(os.environ["https_proxy"])
proxy = {"server": f"http://{pu.hostname}:{pu.port}", "username": urllib.parse.unquote(pu.username or ""), "password": urllib.parse.unquote(pu.password or ""), "bypass": "127.0.0.1,localhost"}
errors = []
with sync_playwright() as p:
    b = p.chromium.launch(proxy=proxy); pg = b.new_page(viewport={"width": w, "height": 1100}, device_scale_factor=1.5)
    pg.on("console", lambda m: m.type == "error" and errors.append(m.text)); pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(url, wait_until="networkidle"); pg.wait_for_timeout(1200)
    el = pg.query_selector("#fig-exec-perf")
    pg.evaluate("document.querySelector('#fig-exec-perf').scrollIntoView({block: 'start'})")
    t0 = 0
    for t in (600, 1600, 5000):
        pg.wait_for_timeout(t - t0); t0 = t
        el.screenshot(path=f"{out}/race_{t / 1000:g}s.png")
    bar = pg.query_selector("#plot-speedup .trace.bars:nth-of-type(1) .point:nth-of-type(2) path")
    if bar:
        bar.click(force=True); pg.wait_for_timeout(5000); el.screenshot(path=f"{out}/race_click.png")
    b.close()
print("errors:", errors)
