#!/usr/bin/env python3
"""Regenerate the contribution cards in assets/ from live GitHub data.

For every project in projects.json it counts the pull requests opened by the
author in the upstream repository (merged and still open) through the GitHub
search API, then writes assets/card-<slug>.svg (English) and assets/it/card-<slug>.svg
(Italian). Only the standard library is used. GITHUB_TOKEN is optional.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "projects.json"
ASSETS = ROOT / "assets"
API = "https://api.github.com/search/issues"

W, H = 440, 152
FONT = "ui-sans-serif, Segoe UI, Helvetica, Arial, sans-serif"

ICONS = {
    "monitor": '<rect x="3" y="4" width="18" height="14" rx="2" fill="none" stroke="{a}" stroke-width="1.7"/><path d="M8 20h8" fill="none" stroke="{a}" stroke-width="1.7" stroke-linecap="round"/><path d="M12 18v2" fill="none" stroke="{a}" stroke-width="1.7" stroke-linecap="round"/>',
    "cloud": '<path d="M7 17h10a3.5 3.5 0 0 0 .2-7 4.2 4.2 0 0 0-8.1-1.2A3.4 3.4 0 0 0 7 17z" fill="none" stroke="{a}" stroke-width="1.7" stroke-linejoin="round"/>',
    "bot": '<rect x="5" y="7" width="14" height="11" rx="3" fill="none" stroke="{a}" stroke-width="1.7"/><circle cx="10" cy="12" r="1.2" fill="{a}"/><circle cx="14" cy="12" r="1.2" fill="{a}"/><path d="M12 7V5" stroke="{a}" stroke-width="1.7" stroke-linecap="round"/><circle cx="12" cy="4" r="1" fill="{a}"/>',
    "grid": '<rect x="4" y="4" width="16" height="16" rx="2" fill="none" stroke="{a}" stroke-width="1.7"/><path d="M4 12h16M12 4v16" stroke="{a}" stroke-width="1.3" opacity=".7"/>',
    "chat": '<path d="M6 7h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H9l-3.5 2.5V18H6a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2z" fill="none" stroke="{a}" stroke-width="1.7" stroke-linejoin="round"/>',
    "cube": '<path d="M12 3.5l7 4v9l-7 4-7-4v-9z" fill="none" stroke="{a}" stroke-width="1.7" stroke-linejoin="round"/><path d="M12 12V3.5M12 12l7 4M12 12l-7 4" stroke="{a}" stroke-width="1.4"/>',
    "layers": '<path d="M12 4l8 4-8 4-8-4z" fill="none" stroke="{a}" stroke-width="1.7" stroke-linejoin="round"/><path d="M4 12l8 4 8-4M4 16l8 4 8-4" fill="none" stroke="{a}" stroke-width="1.7" stroke-linejoin="round"/>',
}

OPEN_COLOR = "#FBBF24"


def search_count(query, token):
    """Return total_count for a GitHub issue/PR search. Never logs credentials."""
    if token:
        url = API + "?" + urllib.parse.urlencode({"q": query, "per_page": 1})
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "profile-cards-updater",
            "X-GitHub-Api-Version": "2022-11-28",
            "Authorization": f"Bearer {token}",
        }
        for _ in range(5):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                    data = json.load(r)
                if data.get("incomplete_results"):
                    raise RuntimeError(f"incomplete results for {query}")
                return int(data["total_count"])
            except urllib.error.HTTPError as e:
                if e.code in (403, 429):
                    reset = e.headers.get("X-RateLimit-Reset")
                    wait = max(int(reset) - int(time.time()), 1) + 1 if reset else 30
                    wait = min(wait, 70)
                    print(f"  rate limited, waiting {wait}s", file=sys.stderr)
                    time.sleep(wait)
                    continue
                raise
        raise RuntimeError(f"giving up on {query}")

    if shutil.which("gh"):
        path = "search/issues?" + urllib.parse.urlencode({"q": query, "per_page": 1})
        proc = subprocess.run(
            ["gh", "api", "-H", "Accept: application/vnd.github+json", path],
            capture_output=True, text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"gh api failed for {query}: {proc.stderr.strip()[:200]}")
        data = json.loads(proc.stdout)
        if data.get("incomplete_results"):
            raise RuntimeError(f"incomplete results for {query}")
        return int(data["total_count"])

    raise RuntimeError("Set GITHUB_TOKEN or install the GitHub CLI (gh).")


def pill(x, y, text, color, dashed=False, fill="#1E1B4B"):
    w = 14 + 7.2 * len(text)
    dash = ' stroke-dasharray="4 3"' if dashed else ""
    return w, (
        f'  <rect x="{x - w:.1f}" y="{y}" width="{w:.1f}" height="26" rx="13" fill="{fill}"/>\n'
        f'  <rect x="{x - w:.1f}" y="{y}" width="{w:.1f}" height="26" rx="13" fill="none" stroke="{color}" stroke-width="1.2"{dash}/>\n'
        f'  <text x="{x - w / 2:.1f}" y="{y + 18}" text-anchor="middle" font-family="{FONT}" font-size="12.5" font-weight="600" fill="{color}">{escape(text)}</text>\n'
    )


def badge_labels(merged, open_, lang):
    if lang == "it":
        open_t = f"{open_} PR aperta" if open_ == 1 else f"{open_} PR aperte"
        mer_t = f"{merged} PR accettata" if merged == 1 else f"{merged} PR accettate"
    else:
        open_t = f"{open_} PR open" if open_ == 1 else f"{open_} PRs open"
        mer_t = f"{merged} PR merged" if merged == 1 else f"{merged} PRs merged"
    return mer_t, open_t


def render(p, merged, open_, lang="en"):
    accent = p["accent"]
    sid = p["slug"].replace("-", "") + lang
    title = escape(p["title"])
    sub_key = "subtitle_it" if lang == "it" else "subtitle"
    sub = escape(p.get(sub_key) or p["subtitle"])
    tsize = 20 if len(p["title"]) < 22 else 17
    icon = ICONS[p["icon"]].format(a=accent)

    labels = []
    pills = ""
    right = W - 24
    mer_t, open_t = badge_labels(merged, open_, lang)
    if open_:
        w, svg = pill(right, 108, open_t, OPEN_COLOR, dashed=True, fill="#2A1F05")
        pills = svg + pills
        right -= w + 8
        labels.append(open_t)
    if merged:
        w, svg = pill(right, 108, mer_t, accent)
        pills = svg + pills
        labels.insert(0, mer_t)
    empty = "nessuna pull request" if lang == "it" else "no pull requests"
    aria = f"{p['title']} — " + (", ".join(labels) if labels else empty)

    return f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{escape(aria)}">
  <defs>
    <linearGradient id="bg{sid}" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0B1220"/>
      <stop offset="100%" stop-color="#151A2D"/>
    </linearGradient>
    <linearGradient id="bd{sid}" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0%" stop-color="{accent}"/>
      <stop offset="100%" stop-color="#7C3AED"/>
    </linearGradient>
    <clipPath id="clip{sid}">
      <rect x="1.2" y="1.2" width="{W - 2.4}" height="{H - 2.4}" rx="16"/>
    </clipPath>
  </defs>
  <g clip-path="url(#clip{sid})">
    <rect x="1.2" y="1.2" width="{W - 2.4}" height="{H - 2.4}" fill="url(#bg{sid})"/>
    <rect x="1.2" y="1.2" width="6" height="{H - 2.4}" fill="{accent}"/>
  </g>
  <rect x="1.2" y="1.2" width="{W - 2.4}" height="{H - 2.4}" rx="16" fill="none" stroke="url(#bd{sid})" stroke-width="1.6"/>
  <g transform="translate(26,22) scale(1.15)">{icon}</g>
  <text x="62" y="44" font-family="{FONT}" font-size="{tsize}" font-weight="700" fill="#F8FAFC">{title}</text>
  <text x="24" y="86" font-family="{FONT}" font-size="14.5" fill="#94A3B8">{sub}</text>
{pills}</svg>
'''


def main():
    cfg = json.loads(CONFIG.read_text())
    author = cfg["author"]
    token = os.environ.get("GITHUB_TOKEN", "").strip()
    delay = 0.4
    ASSETS.mkdir(exist_ok=True)

    changed = 0
    for p in cfg["projects"]:
        base = f"is:pr author:{author} repo:{p['repo']}"
        merged = search_count(base + " is:merged", token)
        time.sleep(delay)
        open_ = search_count(base + " is:open", token)
        time.sleep(delay)
        for lang, folder in (("en", ASSETS), ("it", ASSETS / "it")):
            folder.mkdir(exist_ok=True)
            out = folder / f"card-{p['slug']}.svg"
            svg = render(p, merged, open_, lang)
            if not out.exists() or out.read_text() != svg:
                out.write_text(svg)
                changed += 1
        print(f"{p['repo']:40} merged={merged:3} open={open_:3}")

    print(f"{changed} card(s) changed")


if __name__ == "__main__":
    main()
