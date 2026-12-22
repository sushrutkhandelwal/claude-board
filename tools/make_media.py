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
.tab { flex: 1; min-width: 0; height: 28px; line-height: 28px; display: block; text-align: center; color: #8e8e93;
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
body {{ margin: 0; width: 1280px; height: 720px; overflow: hidden; background: #f6f3ee; font-family: -apple-system, "SF Pro Text", sans-serif; color: #2a241b; position: relative; }}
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

CAPTIONS = ["A session needs you: its card joins the Needs you lane, and a notification arrives.",
            "One click opens the right tab, with the question waiting."]
SWAP, BANNER, CURSOR, CUT, BACK, LENGTH = 0.6, 0.9, 1.7, 3.1, 7.2, 8.0  # seconds

SCENE_JS = """
(() => {
  const css = document.createElement("style");
  css.textContent = `
    .demo-banner { position: fixed; top: 14px; right: 14px; width: min(352px, calc(100vw - 28px)); z-index: 2000; display: flex; gap: 11px;
      align-items: flex-start; padding: 12px 14px; border-radius: 16px; background: rgb(246 246 248 / .97); color: #1d1d1f;
      box-shadow: 0 10px 30px rgb(0 0 0 / .18), 0 0 0 .5px rgb(0 0 0 / .12); font-family: -apple-system, sans-serif; }
    .demo-banner .ico { width: 34px; height: 34px; border-radius: 8px; background: linear-gradient(#3a3a3c, #1c1c1e); color: #e5e5ea;
      display: grid; place-items: center; font: 600 13px ui-monospace, Menlo, monospace; flex: none; }
    .demo-banner b { display: block; font-size: 13px; font-weight: 600; }
    .demo-banner span { display: block; font-size: 13px; color: #3c3c43; margin-top: 1px; }
    .demo-banner em { position: absolute; top: 12px; right: 14px; font-style: normal; font-size: 11.5px; color: #8e8e93; }
    .demo-cursor { position: fixed; z-index: 3000; width: 22px; height: 30px; left: 0; top: 0; pointer-events: none; transform-origin: 3px 3px; }
    .demo-term { position: fixed; inset: 0; z-index: 1000; background: #f6f3ee; }
    .demo-cap { position: fixed; z-index: 2500; left: 50%; bottom: 22px; transform: translateX(-50%); padding: 10px 16px; border-radius: 10px;
      background: #2a241b; color: #fffcf5; font: 500 14.5px/1.35 -apple-system, sans-serif; text-align: center;
      width: max-content; max-width: calc(100vw - 40px); box-shadow: 0 6px 20px rgb(40 30 10 / .25); }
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
  document.body.append(b, c, t, cap);
  const W = innerWidth, H = innerHeight;
  const ease = x => x < 0 ? 0 : x > 1 ? 1 : 1 - Math.pow(1 - x, 3);
  const span = (t, a, z) => ease((t - a) / (z - a));
  const [cap1, cap2] = CAPTIONS, [BANNER, CURSOR, CUT, BACK] = TIMES;
  window.scene = t => {
    b.style.transform = `translateX(${(1 - span(t, BANNER, BANNER + 0.4)) * 390}px)`;
    b.style.opacity = t >= BANNER && t < CUT ? 1 : 0;
    const m = span(t, CURSOR + 0.1, CURSOR + 1.0);
    const x = W * 0.42 + (W - 200 - W * 0.42) * m, y = H * 0.7 + (40 - H * 0.7) * m;
    c.style.transform = `translate(${x}px, ${y}px) scale(${t > CUT - 0.3 && t < CUT - 0.12 ? 0.8 : 1})`;
    c.style.opacity = t >= CURSOR && t < CUT ? 1 : 0;
    document.querySelector(".demo-term").style.opacity = t >= CUT && t < BACK ? 1 : 0;  // a hard cut, no cross-fade
    cap.textContent = t >= CUT && t < BACK ? cap2 : cap1;
  };
  window.scene(0);
})();
"""


async def render_icons(browser) -> None:
    """icons/icon.svg as the PNGs a phone's home screen uses."""
    svg = (ROOT / "icons" / "icon.svg").read_text()
    for size in (192, 512):
        page = await browser.new_page(viewport={"width": size, "height": size})
        await page.set_content(f"<style>html,body{{margin:0}}svg{{display:block;width:{size}px;height:{size}px}}</style>{svg}")
        await page.screenshot(path=str(ROOT / "icons" / f"icon-{size}.png"))
        await page.close()


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    exe = next((b for b in BROWSERS if b and Path(b).exists()), None)
    tmp = Path(tempfile.mkdtemp(prefix="claude-board-media-"))
    base = demo.snapshot()
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=exe, headless=True) if exe else await p.chromium.launch(headless=True)
        await render_icons(browser)

        async def board(data, theme, w, h, scale=2, collapse_older=False, layout="columns"):
            path = tmp / f"page-{theme}-{w}.html"
            path.write_text(page_with(data))
            ctx = await browser.new_context(viewport={"width": w, "height": h}, device_scale_factor=scale)
            init = f"localStorage.setItem('theme', JSON.stringify('{theme}')); localStorage.setItem('layout', JSON.stringify('{layout}'));"
            if collapse_older:
                init += "localStorage.setItem('openGroups', JSON.stringify({older: false}));"
            await ctx.add_init_script(init)
            page = await ctx.new_page()
            await page.goto(path.as_uri())
            await page.wait_for_function("document.querySelectorAll('.row').length > 0")
            await page.wait_for_timeout(300)
            return ctx, page

        async def to_end_of(page, group, path):
            """Screenshot from the top of the page down to the end of one group, so nothing is cut mid-card."""
            bottom = await page.evaluate(f"document.querySelector('.g-{group}').getBoundingClientRect().bottom + scrollY")
            width = await page.evaluate("innerWidth")
            await page.screenshot(path=str(path), full_page=True, clip={"x": 0, "y": 0, "width": width, "height": bottom + 28})

        # 1. The board, light and dark, in its default lanes at a desktop size
        for theme, name in (("paper", "board-light.png"), ("graphite", "board-dark.png")):
            ctx, page = await board(base, theme, 1440, 900)
            await page.screenshot(path=str(OUT / name))
            await ctx.close()

        # 2. A decision, opened up
        data = copy.deepcopy(base)
        data["expand"] = [demo.sid("checkout-api")]
        ctx, page = await board(data, "paper", 600, 1400)
        await page.locator(".row", has_text="checkout-api").first.screenshot(path=str(OUT / "decision.png"))
        await ctx.close()

        # 2b. On a phone, through Tailscale: cards open the session in the Claude app
        path = tmp / "page-phone.html"
        path.write_text(page_with(dict(copy.deepcopy(base), remote=True)))
        ctx = await browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, has_touch=True, is_mobile=True)
        await ctx.add_init_script("localStorage.setItem('theme', JSON.stringify('paper'));")
        page = await ctx.new_page()
        await page.goto(path.as_uri())
        await page.wait_for_function("document.querySelectorAll('.row').length > 0")
        await page.wait_for_timeout(300)
        await page.screenshot(path=str(OUT / "phone.png"))
        await ctx.close()

        # 3. Four themes
        shots = []
        for theme in ("paper", "mist", "graphite", "midnight"):
            ctx, page = await board(base, theme, 1000, 640, scale=2, collapse_older=True, layout="grid")  # stacked reads at this size
            f = tmp / f"theme-{theme}.png"
            await page.screenshot(path=str(f))
            shots.append((theme, f))
            await ctx.close()
        grid = "".join(f'<figure><img src="data:image/png;base64,{base64.b64encode(f.read_bytes()).decode()}">'
                       f'<figcaption>{t.title()}</figcaption></figure>' for t, f in shots)
        ctx = await browser.new_context(viewport={"width": 1240, "height": 900}, device_scale_factor=2)
        page = await ctx.new_page()
        await page.set_content(f"""<style>body{{margin:0;background:#efebe4;font:600 15px -apple-system,sans-serif;color:#51483c}}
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

        # 5. The animation, wide for the README and 4:5 for phones (Reddit)
        working = copy.deepcopy(base)
        working["isNew"] = []
        for s in working["sessions"]:
            if s["project"] == "checkout-api":
                s.update(state="working", decision="", lastText="", summary="", updatedAt=base["now"] - 20,
                         activity={"verb": "run", "detail": "npm test -- refunds", "code": True, "now": True}, turnStartedAt=base["now"] - 300)
        asked = copy.deepcopy(base)["sessions"]
        fps = 12
        videos = {}
        for name, (w, h, inset) in {"wide": (1440, 810, "left: 48px; top: 40px; right: 48px; bottom: 48px;"),
                                    "tall": (600, 750, "left: 16px; top: 24px; right: 16px; bottom: 96px;")}.items():
            ctx, page = await board(working, "paper", w, h, scale=2, collapse_older=True)
            term_html = terminal("checkout-api", QUESTION_BODY, "checkout-api — ✳ Fix EU card refunds — claude", inset)
            await page.evaluate(SCENE_JS.replace("TERM_CSS", json.dumps(TERM_CSS)).replace("TERMINAL_HTML", json.dumps(term_html))
                                .replace("CAPTIONS", json.dumps(CAPTIONS)).replace("TIMES", json.dumps([BANNER, CURSOR, CUT, BACK])))
            frames = tmp / f"frames-{name}"
            frames.mkdir()
            swapped = reset = False
            for i in range(int(fps * LENGTH)):
                t = i / fps
                if t >= SWAP and not swapped:
                    swapped = True
                    await page.evaluate("s => window.demoUpdate({sessions: s})",
                                        [dict(s, updatedAt=base["now"] + 1) if s["project"] == "checkout-api" else s for s in asked])
                    await page.wait_for_timeout(120)
                if t >= BACK and not reset:
                    reset = True
                    await page.evaluate("s => window.demoUpdate({sessions: s})", working["sessions"])
                    await page.wait_for_timeout(120)
                await page.evaluate(f"window.scene({t})")
                await page.screenshot(path=str(frames / f"f{i:03d}.png"))
            videos[name] = frames
            await ctx.close()
        await browser.close()

    if shutil.which("ffmpeg"):
        wide, tall = str(videos["wide"] / "f%03d.png"), str(videos["tall"] / "f%03d.png")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", wide, "-vf",
                        "scale=1280:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];"
                        "[b][p]paletteuse=dither=sierra2_4a:diff_mode=rectangle", str(OUT / "demo.gif")], check=True)
        for src, out, size in ((wide, "demo.mp4", "1920:-2"), (tall, "demo-4x5.mp4", "1080:1350")):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", src, "-vf",
                            f"scale={size}:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-crf", "20",
                            "-movflags", "+faststart", str(OUT / out)], check=True)
    else:
        print("ffmpeg not found: skipped demo.gif and the videos")
    for f in sorted(OUT.iterdir()):
        print(f"{f.name:18} {f.stat().st_size / 1024:8.0f} KB")


if __name__ == "__main__":
    asyncio.run(main())
