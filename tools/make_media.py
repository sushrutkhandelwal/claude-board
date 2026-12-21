"""Render the README images and the demo animation from fictional data (tools/demo.py).

    uv run --with playwright --with pillow python tools/make_media.py

Needs a Chromium-based browser (Chrome, Brave, Edge or Playwright's own) and ffmpeg for
the animation. Writes to media/. Nothing here reads your real sessions.
"""

from __future__ import annotations

import asyncio
import base64
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
import demo  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "media"
BROWSERS = [os.environ.get("CHROME", ""),
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Chromium.app/Contents/MacOS/Chromium"]


def page_with(data: dict) -> str:
    html = (ROOT / "index.html").read_text()
    payload = json.dumps(data).replace("</", "<\\/")
    return html.replace('<script>\n"use strict";',
                        f'<script id="preview-data" type="application/json">{payload}</script>\n<script>\n"use strict";', 1)


# ---------- a macOS Terminal window, drawn in HTML ----------

TABS = ["checkout-api", "ios-app", "data-pipeline", "marketing-site", "infra", "design-system",
        "docs", "mobile-onboarding", "billing-dashboard", "support-bot", "analytics", "auth-service"]

TERM_CSS = """
.win { position: absolute; border-radius: 12px; overflow: hidden; background: #1c1c1e;
       box-shadow: 0 30px 80px rgb(40 30 10 / .28), 0 0 0 1px rgb(0 0 0 / .25); font-family: -apple-system, sans-serif; }
.tb { height: 30px; background: #2b2b2d; display: flex; align-items: center; padding: 0 12px; gap: 8px; color: #b9b9bd;
      font-size: 12.5px; border-bottom: 1px solid #111; }
.tb i { width: 12px; height: 12px; border-radius: 50%; display: inline-block; }
.tb .t { flex: 1; text-align: center; margin-right: 60px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.tabs { display: flex; background: #232325; border-bottom: 1px solid #111; }
.tab { flex: 1; min-width: 0; height: 28px; display: flex; align-items: center; justify-content: center; color: #8e8e93;
       font-size: 11.5px; border-right: 1px solid #151517; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; padding: 0 6px; }
.tab.on { background: #1c1c1e; color: #e5e5ea; }
.term { padding: 16px 18px; font: 13.5px/1.55 ui-monospace, "SF Mono", Menlo, monospace; color: #d6d6da; white-space: pre-wrap; }
.term .dim { color: #7c7c82; } .term .acc { color: #e8a26b; } .term .ok { color: #7fc79a; } .term .b { color: #fff; font-weight: 600; }
.term .box { border: 1px solid #3a3a3e; border-radius: 8px; padding: 8px 12px; margin-top: 12px; color: #9a9aa0; }
"""


def terminal(active: str, body: str, title: str, style: str) -> str:
    tabs = "".join(f'<div class="tab{" on" if t == active else ""}">✳ {t}</div>' for t in TABS)
    return (f'<div class="win" style="{style}"><div class="tb"><i style="background:#ff5f57"></i><i style="background:#febc2e">'
            f'</i><i style="background:#28c840"></i><span class="t">{title}</span></div><div class="tabs">{tabs}</div>'
            f'<div class="term">{body}</div></div>')


BUSY_BODY = """<span class="b">&gt; Upgrade the Postgres cluster to version 16</span>

<span class="acc">⏺</span> Bash(pg_upgradecluster 15 main --check)
  <span class="dim">⎿  Checking cluster compatibility… ok</span>
<span class="acc">⏺</span> Update(infra/postgres/values.yaml)
  <span class="dim">⎿  Updated 4 lines</span>
<span class="acc">⏺</span> Bash(kubectl rollout status statefulset/postgres-replica)
  <span class="dim">⎿  Waiting for 2 of 3 replicas…</span>

<span class="acc">✻ Migrating replicas…</span> <span class="dim">(2m 14s · esc to interrupt)</span>
<div class="box"><span style="color:#e5e5ea">&gt;</span> <span class="dim">Try "how do I roll this back?"</span></div><span class="dim">  ? for shortcuts</span>"""

QUESTION_BODY = """<span class="b">&gt; Fix EU card refunds and get it ready to ship</span>

<span class="acc">⏺</span> Update(src/refunds/convert.ts)
  <span class="dim">⎿  Updated 2 lines: convert currency before rounding</span>
<span class="acc">⏺</span> Write(src/refunds/convert.test.ts)
  <span class="dim">⎿  Added tests for all 14 currencies</span>
<span class="acc">⏺</span> Bash(npm test -- refunds &amp;&amp; npm run deploy:staging)
  <span class="dim">⎿  </span><span class="ok">42 passed</span><span class="dim"> · staging deployed · refund smoke test ok</span>

<span class="b">⚠️ NEED YOUR CALL: Ship the refund fix tonight?</span>

<span class="b">Your options:</span>
  • <span class="b">Ship it now:</span> refunds work again within the hour.
  • <span class="b">Wait until Monday:</span> roughly 40 more refunds fail.

<span class="b">What I'd do:</span> ship it now. The change is small and fully tested.

<div class="box"><span style="color:#e5e5ea">&gt;</span> <span style="background:#d6d6da;color:#1c1c1e"> </span></div>"""


PROBLEM = f"""<!doctype html><html><head><meta charset="utf-8"><style>
body {{ margin: 0; width: 1280px; height: 720px; overflow: hidden; background: #f1ebdf; font-family: -apple-system, "SF Pro Text", sans-serif; color: #2a241b; position: relative; }}
h1 {{ position: absolute; left: 72px; top: 58px; margin: 0; font-size: 40px; letter-spacing: -0.02em; font-weight: 700; }}
p {{ position: absolute; left: 72px; top: 116px; margin: 0; font-size: 19px; line-height: 1.5; color: #51483c; width: 860px; }}
{TERM_CSS}
</style></head><body>
<h1>Twelve sessions. Twelve tabs.</h1>
<p>Some are still working. Some finished an hour ago and have been waiting for a one-word answer ever since.
The only way to find out is to click through every tab.</p>
{terminal("infra", BUSY_BODY, "infra — ✳ Upgrade Postgres to 16 — claude", "left: 72px; top: 196px; width: 1136px; height: 452px;")}
</body></html>"""


# ---------- the animation: a session asks, a notification arrives, one click to the right tab ----------

SCENE_JS = """
(() => {
  const css = document.createElement("style");
  css.textContent = `
    .demo-banner { position: fixed; top: 14px; right: 14px; width: 352px; z-index: 100; display: flex; gap: 11px; align-items: flex-start;
      padding: 12px 14px; border-radius: 16px; background: rgb(246 246 248 / .97); color: #1d1d1f;
      box-shadow: 0 10px 30px rgb(0 0 0 / .18), 0 0 0 .5px rgb(0 0 0 / .12); font-family: -apple-system, sans-serif; }
    .demo-banner .ico { width: 34px; height: 34px; border-radius: 8px; background: linear-gradient(#3a3a3c, #1c1c1e); color: #e5e5ea;
      display: grid; place-items: center; font: 600 13px ui-monospace, Menlo, monospace; flex: none; }
    .demo-banner b { display: block; font-size: 13px; font-weight: 600; }
    .demo-banner span { display: block; font-size: 13px; color: #3c3c43; margin-top: 1px; }
    .demo-banner em { position: absolute; top: 12px; right: 14px; font-style: normal; font-size: 11.5px; color: #8e8e93; }
    .demo-cursor { position: fixed; z-index: 200; width: 22px; height: 30px; left: 0; top: 0; pointer-events: none; transform-origin: 3px 3px; }
    .demo-term { position: fixed; inset: 0; z-index: 150; background: #f1ebdf; }
    .demo-cap { position: fixed; z-index: 160; left: 50%; bottom: 24px; transform: translateX(-50%); padding: 9px 16px; border-radius: 10px;
      background: #2a241b; color: #fffcf5; font: 500 14px -apple-system, sans-serif; white-space: nowrap; }
  ` + TERM_CSS;
  document.head.append(css);
  const b = document.createElement("div");
  b.className = "demo-banner";
  b.innerHTML = `<div class="ico">&gt;_</div><div><b>💳 checkout-api: decision needed</b><span>Ship the refund fix tonight?</span></div><em>now</em>`;
  const c = document.createElement("div");
  c.className = "demo-cursor";
  c.innerHTML = `<svg viewBox="0 0 22 30" width="22" height="30"><path d="M2 2 L2 24 L8 18.5 L12 27.5 L15.5 26 L11.6 17.2 L19 17.2 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>`;
  const t = document.createElement("div");
  t.className = "demo-term";
  t.innerHTML = TERMINAL_HTML;
  const cap = document.createElement("div");
  cap.className = "demo-cap";
  cap.textContent = "One click: the right tab, with the question waiting.";
  document.body.append(b, c, t, cap);
  const W = innerWidth, H = innerHeight;
  const ease = x => x < 0 ? 0 : x > 1 ? 1 : 1 - Math.pow(1 - x, 3);
  const span = (t, a, z) => ease((t - a) / (z - a));
  window.scene = t => {
    const slide = span(t, 1.9, 2.35);
    b.style.transform = `translateX(${(1 - slide) * 390}px)`;
    b.style.opacity = t < 1.9 ? 0 : t > 4.25 ? Math.max(0, 1 - (t - 4.25) / 0.2) : 1;
    const m = span(t, 3.1, 4.0);
    const x = W * 0.42 + (W - 200 - W * 0.42) * m, y = H * 0.78 + (40 - H * 0.78) * m;
    c.style.transform = `translate(${x}px, ${y}px) scale(${t > 4.05 && t < 4.2 ? 0.8 : 1})`;
    c.style.opacity = t < 2.9 ? 0 : t > 4.4 ? 0 : Math.min(1, (t - 2.9) / 0.2);
    const show = t < 4.3 ? 0 : t < 4.75 ? span(t, 4.3, 4.75) : t < 7.5 ? 1 : 1 - span(t, 7.5, 7.95);
    document.querySelector(".demo-term").style.opacity = show;
    cap.style.opacity = t > 4.9 && t < 7.4 ? Math.min(1, (t - 4.9) / 0.3, (7.4 - t) / 0.3) : 0;
  };
  window.scene(0);
})();
"""


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    exe = next((b for b in BROWSERS if b and Path(b).exists()), None)
    tmp = Path(tempfile.mkdtemp(prefix="claude-board-media-"))
    base = demo.snapshot()
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=exe, headless=True) if exe else await p.chromium.launch(headless=True)

        async def board(data, theme, w, h, scale=2, collapse_older=False):
            path = tmp / f"page-{theme}-{w}.html"
            path.write_text(page_with(data))
            ctx = await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)
            init = f"localStorage.setItem('theme', JSON.stringify('{theme}'));"
            if collapse_older:
                init += "localStorage.setItem('openGroups', JSON.stringify({older: false}));"
            await ctx.add_init_script(init)
            page = await ctx.new_page()
            await page.goto(path.as_uri())
            await page.wait_for_function("document.querySelectorAll('.row').length > 0")
            await page.wait_for_timeout(300)
            return ctx, page

        # 1. Hero, light and dark
        for theme, name in (("paper", "board-light.png"), ("graphite", "board-dark.png")):
            ctx, page = await board(base, theme, 1440, 1000)
            await page.screenshot(path=str(OUT / name))
            await ctx.close()

        # 2. A decision, opened up
        data = copy.deepcopy(base)
        data["expand"] = [demo.sid("checkout-api")]
        ctx, page = await board(data, "paper", 880, 1400)
        card = page.locator(".row", has_text="checkout-api").first
        await card.screenshot(path=str(tmp / "decision-full.png"))
        await ctx.close()

        # 3. Four themes
        shots = []
        for theme in ("paper", "mist", "graphite", "midnight"):
            ctx, page = await board(base, theme, 1200, 760, scale=1, collapse_older=True)
            f = tmp / f"theme-{theme}.png"
            await page.screenshot(path=str(f))
            shots.append((theme, f))
            await ctx.close()
        grid = "".join(f'<figure><img src="data:image/png;base64,{base64.b64encode(f.read_bytes()).decode()}">'
                       f'<figcaption>{t.title()}</figcaption></figure>' for t, f in shots)
        ctx = await browser.new_context(viewport={"width": 1240, "height": 820}, device_scale_factor=1)
        page = await ctx.new_page()
        await page.set_content(f"""<style>body{{margin:0;background:#ece8df;font:600 15px -apple-system,sans-serif;color:#51483c}}
          .g{{display:grid;grid-template-columns:1fr 1fr;gap:20px;padding:20px}} figure{{margin:0}}
          img{{width:100%;border-radius:10px;box-shadow:0 0 0 1px rgb(0 0 0 / .1),0 6px 18px rgb(0 0 0 / .12);display:block}}
          figcaption{{margin-top:8px;text-align:center}}</style><div class="g">{grid}</div>""")
        await page.wait_for_timeout(200)
        await page.locator(".g").screenshot(path=str(OUT / "themes.png"))
        await ctx.close()

        # 4. The problem
        ctx = await browser.new_context(viewport={"width": 1280, "height": 720}, device_scale_factor=2)
        page = await ctx.new_page()
        await page.set_content(PROBLEM)
        await page.wait_for_timeout(200)
        await page.screenshot(path=str(OUT / "problem.png"))
        await ctx.close()

        # 5. The animation
        working = copy.deepcopy(base)
        working["isNew"] = []
        for s in working["sessions"]:
            if s["project"] == "checkout-api":
                s.update(state="working", decision="", lastText="", summary="", updatedAt=base["now"] - 20)
        asked = copy.deepcopy(base)["sessions"]
        ctx, page = await board(working, "paper", 1120, 720, scale=2, collapse_older=True)
        term_html = terminal("checkout-api", QUESTION_BODY, "checkout-api — ✳ Fix EU card refunds — claude",
                             "left: 40px; top: 36px; right: 40px; bottom: 40px;")
        await page.evaluate(SCENE_JS.replace("TERM_CSS", json.dumps(TERM_CSS)).replace("TERMINAL_HTML", json.dumps(term_html)))
        frames = tmp / "frames"
        frames.mkdir()
        fps, length = 12, 8.0
        swapped = reset = False
        for i in range(int(fps * length)):
            t = i / fps
            if t >= 1.6 and not swapped:
                swapped = True
                await page.evaluate("s => window.demoUpdate({sessions: s})", [dict(s, updatedAt=base["now"] + 1) if s["project"] == "checkout-api" else s for s in asked])
                await page.wait_for_timeout(120)
            if t >= 7.6 and not reset:
                reset = True
                await page.evaluate("s => window.demoUpdate({sessions: s})", working["sessions"])
                await page.wait_for_timeout(120)
            await page.evaluate(f"window.scene({t})")
            await page.screenshot(path=str(frames / f"f{i:03d}.png"))
        await ctx.close()
        await browser.close()

    # Crop the opened decision card to a sensible height, and encode the animation.
    from PIL import Image
    img = Image.open(tmp / "decision-full.png")
    img.crop((0, 0, img.width, min(img.height, 1300))).save(OUT / "decision.png", optimize=True)
    if shutil.which("ffmpeg"):
        pattern = str(frames / "f%03d.png")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", pattern, "-vf",
                        "scale=1120:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];"
                        "[b][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle", str(OUT / "demo.gif")], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", pattern, "-vf",
                        "scale=1120:-2:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-crf", "20", "-movflags", "+faststart",
                        str(OUT / "demo.mp4")], check=True)
    else:
        print("ffmpeg not found: skipped demo.gif and demo.mp4")
    for f in sorted(OUT.iterdir()):
        print(f"{f.name:18} {f.stat().st_size / 1024:8.0f} KB")


if __name__ == "__main__":
    asyncio.run(main())
