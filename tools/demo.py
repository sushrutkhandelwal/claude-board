"""Fictional sessions for README screenshots and the demo animation. Nothing here is real data."""

from __future__ import annotations

import time
import uuid

HOME = "/Users/alex"


def _sid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"claude-board-demo/{name}"))


def _call(lead: str, title: str, about: str, options: list[tuple[str, str]], suggest: str, default: str) -> str:
    opts = "\n".join(f"- **{label}:** {rest}" for label, rest in options)
    return (f"⚠️ **Waiting on you: 1 decision, at the bottom of this message.**\n\n{lead}\n\n---\n"
            f"**⚠️ NEED YOUR CALL: {title}**\n\n**What's going on:** {about}\n\n**Your options:**\n{opts}\n\n"
            f"**What I'd do:** {suggest}\n\n**If you do nothing:** {default}\n\n---")


CHECKOUT_DECISION = _call(
    "The refund fix is done. EU card refunds have failed since Tuesday's release because the currency was rounded "
    "before conversion. I fixed the order, added tests for all 14 currencies, and staging passes every refund test.",
    "Ship the refund fix tonight?",
    "The fix is two lines plus tests. Shipping is a 3-minute deploy with an instant rollback.",
    [("Ship it now", "refunds work again within the hour."),
     ("Wait until Monday", "no weekend deploys; roughly 40 more refunds fail before then.")],
    "ship it now. The change is small, fully tested, and every failed refund is a support ticket.",
    "nothing ships, and EU refunds keep failing until Monday.")

BILLING_DECISION = _call(
    "I compared three chart libraries on the usage page.",
    "Which chart library for the dashboard?",
    "We need line and bar charts, dark mode, and exports to PNG.",
    [("Recharts", "what the rest of the app uses; no new dependency."),
     ("ECharts", "richer, but 300 KB more JavaScript.")],
    "Recharts. It covers everything on the list and nobody has to learn something new.",
    "the usage page keeps its placeholder charts.")


def snapshot(now: float | None = None) -> dict:
    now = now or time.time()
    m = 60

    def s(name, project, state, *, ago, host="Terminal", kind="terminal", label=None, summary="", decision="",
          waiting="", prompt="", text="", note="", session_kind="interactive", question=None, wants=None,
          activity=None, running=0):
        cwd = f"{HOME}/code/{project}"
        return {
            "id": _sid(name), "sessionId": _sid(name), "name": name, "kind": session_kind, "pid": 1000 + len(name),
            "tty": "/dev/ttys001", "host": {"kind": kind, "app": host, "path": ""},
            "cwd": cwd, "project": project, "where": cwd.replace(HOME, "~"),
            "label": {"color": (label or ("", ""))[0], "emoji": (label or ("", ""))[1]},
            "state": state, "note": note, "summary": summary or (text.split("\n")[0] if text else ""),
            "decision": decision, "waitingFor": waiting, "lastPrompt": prompt, "lastText": text or summary,
            "updatedAt": now - ago, "startedAt": now - ago - 3600, "question": question, "wants": wants,
            "activity": activity, "turnStartedAt": now - running if running else None, "muted": False,
            # Remote Control on for every session except background ones, so the phone view shows both cases.
            "remoteUrl": "" if session_kind == "background" else f"https://claude.ai/code/session_01{_sid(name).replace('-', '')[:22]}",
        }

    sessions = [
        s("checkout-api", "checkout-api", "decision", ago=2 * m, label=("orange", "💳"),
          decision="Ship the refund fix tonight?", text=CHECKOUT_DECISION, prompt="Fix EU card refunds and get it ready to ship"),
        s("ios-app", "ios-app", "approval", ago=4 * m, label=("blue", "📱"), host="iTerm2", kind="iterm",
          waiting="Wants to run xcodebuild -scheme App -destination 'platform=iOS Simulator,name=iPhone 16' test",
          wants={"verb": "run", "detail": "xcodebuild -scheme App -destination 'platform=iOS Simulator,name=iPhone 16' test", "code": True},
          summary="Running the full test suite before the release build.", prompt="Run the tests and cut the 3.2 release build"),
        # Claude's own question tool: what everyone gets, no CLAUDE.md needed.
        s("data-pipeline", "data-pipeline", "decision", ago=9 * m, label=("teal", "📊"),
          decision="Backfill 90 days, or just last week?", text="The new events table is live and today's data looks right.",
          question={"kind": "ask", "items": [{"q": "Backfill 90 days, or just last week?", "header": "Backfill", "multi": False,
                    "options": [{"label": "Backfill 90 days", "description": "About 40 minutes of warehouse time; every dashboard switches over."},
                                {"label": "Last week only", "description": "5 minutes; older charts keep using the old table for now."}]}]}),
        s("docs", "docs", "question", ago=6 * m,
          decision="Should I also update the API reference?",
          text="Rewrote the quick start. Every command now runs on a fresh machine.\n\nShould I also update the API reference?"),
        s("marketing-site", "marketing-site", "working", ago=0.2 * m, running=4 * m,
          prompt="Rebuild the pricing page with the three new plans",
          activity={"verb": "edit", "detail": "PricingTable.tsx", "code": True, "now": True}),
        s("infra", "infra", "working", ago=0.5 * m, running=12 * m, prompt="Upgrade the Postgres cluster to version 16",
          activity={"verb": "run", "detail": "kubectl rollout status statefulset/postgres-replica", "code": True, "now": True}),
        s("design-system", "design-system", "working", ago=1 * m, running=2 * m, host="VS Code", kind="editor",
          prompt="Add the new button sizes and update every screen that uses them",
          activity={"verb": "run a subagent", "detail": "Find every screen that uses Button", "code": False, "now": True}),
        s("mobile-onboarding", "mobile-onboarding", "done", ago=14 * m,
          summary="The 3-screen onboarding is in. Screenshots of each screen are in the pull request."),
        s("billing-dashboard", "billing-dashboard", "decision", ago=26 * 3600,
          decision="Which chart library for the dashboard?", text=BILLING_DECISION),
        s("support-bot", "support-bot", "quiet", ago=3 * 3600, summary="Replies now link to the right help article."),
        s("analytics", "analytics", "quiet", ago=5 * 3600, summary="Weekly report job moved to Mondays at 9:00."),
        s("auth-service", "auth-service", "quiet", ago=26 * 3600, summary="Passkeys are enabled for all accounts."),
    ]
    return {"sessions": sessions, "scannedAt": now, "now": now, "problem": "", "demo": True,
            "notify": {"mac": True, "tool": "terminal-notifier", "state": "ok", "clickOpens": True},
            "isNew": [_sid("checkout-api"), _sid("ios-app")], "expand": []}


def sid(name: str) -> str:
    return _sid(name)
