"""Build a static, self-contained preview of the page from the running server's current data.

    python3 tools/make_sample.py [output.html]

The preview makes no network calls; its buttons explain what they would do. It contains the
text of your real sessions, so keep it out of anything you publish (it's in .gitignore).
"""

import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "redesign-sample.html"

with urllib.request.urlopen("http://127.0.0.1:47411/api/sessions", timeout=10) as r:
    data = json.load(r)
data["notify"] = {"mac": True, "tool": "terminal-notifier", "clickOpens": True}
stamp = time.strftime("%d %b %Y, %H:%M")
page = (ROOT / "index.html").read_text()

strip = f"""<div style="background:var(--card);border-bottom:1px solid var(--line);font-size:13px;color:var(--ink-2)">
  <div class="wrap" style="display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding-top:10px;padding-bottom:10px">
    <span style="flex:1 1 320px"><b style="color:var(--ink)">Static preview</b> using sessions from {stamp}. Buttons explain what they would do; nothing touches your terminals. Try the theme menu, top right.</span>
  </div>
</div>
"""
payload = json.dumps(data).replace("</", "<\\/")
page = page.replace("<title>Claude Board</title>", "<title>Claude Board · preview</title>", 1)
page = page.replace("<body>\n", "<body>\n" + strip, 1)
page = page.replace('<script>\n"use strict";',
                    f'<script id="preview-data" type="application/json">{payload}</script>\n<script>\n"use strict";', 1)
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(page)
print(f"Wrote {OUT}")
