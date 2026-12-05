#!/usr/bin/env python3
"""Generate profile README stats without any third-party service.

Outputs:
  assets/stats.svg      - GitHub stats card
  assets/languages.svg  - language breakdown across all your own repos

Uses only the Python standard library and the GitHub GraphQL API.

Environment variables:
  GH_TOKEN           token for the GitHub API (required)
  GH_USER            GitHub username (required)
  INCLUDE_PRIVATE    "true" to count private repos (needs a personal token)
  EXCLUDE_LANGUAGES  comma-separated languages to leave out, e.g. "Jupyter Notebook,HTML"
  EXCLUDE_REPOS      comma-separated repo names to leave out of the language card
  MAX_LANGUAGES      how many languages to show before grouping into "Other" (default 9)
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from collections import defaultdict
from html import escape
from pathlib import Path

API = "https://api.github.com/graphql"
ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"

# Colours (GitHub dark)
BG = "#0D1117"
TITLE = "#58A6FF"
TEXT = "#C9D1D9"
MUTED = "#8B949E"
ICON = "#79C0FF"
TRACK = "#21262D"
FONT = "'Segoe UI', Ubuntu, 'Helvetica Neue', Sans-Serif"

FALLBACK_COLORS = ["#58A6FF", "#3FB950", "#D29922", "#F778BA", "#A371F7",
                   "#FF7B72", "#79C0FF", "#56D364", "#E3B341", "#8B949E"]


def env_flag(name: str, default: bool = False) -> bool:
    val = os.environ.get(name, "").strip().lower()
    if not val:
        return default
    return val in {"1", "true", "yes", "on"}


def env_list(name: str) -> set[str]:
    return {x.strip().lower() for x in os.environ.get(name, "").split(",") if x.strip()}


# --------------------------------------------------------------------------- API

def gql(query: str, variables: dict, token: str) -> dict:
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-stats-script"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise RuntimeError(json.dumps(payload["errors"], indent=2))
    return payload["data"]


USER_Q = """
query($login: String!) {
  user(login: $login) {
    name login
    followers { totalCount }
    pullRequests { totalCount }
    mergedPRs: pullRequests(states: MERGED) { totalCount }
    issues { totalCount }
    repositoriesContributedTo(first: 1, contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]) { totalCount }
    contributionsCollection { contributionYears }
  }
}"""

YEAR_Q = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) { totalCommitContributions }
  }
}"""

REPOS_Q = """
query($login: String!, $after: String, $privacy: RepositoryPrivacy) {
  user(login: $login) {
    repositories(first: 100, after: $after, ownerAffiliations: OWNER, isFork: false, privacy: $privacy) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name stargazerCount isPrivate
        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}"""

def fetch_all(login: str, token: str, include_private: bool):
    user = gql(USER_Q, {"login": login}, token)["user"]
    if not user:
        raise SystemExit(f"User {login!r} not found")

    commits = 0
    for year in user["contributionsCollection"]["contributionYears"]:
        data = gql(YEAR_Q, {"login": login, "from": f"{year}-01-01T00:00:00Z",
                            "to": f"{year}-12-31T23:59:59Z"}, token)
        commits += data["user"]["contributionsCollection"]["totalCommitContributions"]

    repos, after = [], None
    privacy = None if include_private else "PUBLIC"
    while True:
        data = gql(REPOS_Q, {"login": login, "after": after, "privacy": privacy}, token)
        page = data["user"]["repositories"]
        repos.extend(page["nodes"])
        if not page["pageInfo"]["hasNextPage"]:
            break
        after = page["pageInfo"]["endCursor"]

    return user, commits, repos


# --------------------------------------------------------------------- crunching

def compute_languages(repos, exclude_langs, exclude_repos, max_langs):
    sizes, colors = defaultdict(int), {}
    for repo in repos:
        if repo["name"].lower() in exclude_repos:
            continue
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            if name.lower() in exclude_langs:
                continue
            sizes[name] += edge["size"]
            colors[name] = edge["node"]["color"]
    total = sum(sizes.values())
    if not total:
        return []
    ranked = sorted(sizes.items(), key=lambda kv: kv[1], reverse=True)
    top, rest = ranked[:max_langs], ranked[max_langs:]
    out = []
    for i, (name, size) in enumerate(top):
        out.append((name, size / total * 100, colors.get(name) or FALLBACK_COLORS[i % len(FALLBACK_COLORS)]))
    if rest:
        out.append(("Other", sum(s for _, s in rest) / total * 100, MUTED))
    return out


# ---------------------------------------------------------------------- render

ICONS = {
    # GitHub Octicons (16px)
    "star": "M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z",
    "commit": "M11.93 8.5a4.002 4.002 0 0 1-7.86 0H.75a.75.75 0 0 1 0-1.5h3.32a4.002 4.002 0 0 1 7.86 0h3.32a.75.75 0 0 1 0 1.5Zm-1.43-.75a2.5 2.5 0 1 0-5 0 2.5 2.5 0 0 0 5 0Z",
    "pr": "M1.5 3.25a2.25 2.25 0 1 1 3 2.122v5.256a2.251 2.251 0 1 1-1.5 0V5.372A2.25 2.25 0 0 1 1.5 3.25Zm5.677-.177L9.573.677A.25.25 0 0 1 10 .854V2.5h1A2.5 2.5 0 0 1 13.5 5v5.628a2.251 2.251 0 1 1-1.5 0V5a1 1 0 0 0-1-1h-1v1.646a.25.25 0 0 1-.427.177L7.177 3.427a.25.25 0 0 1 0-.354ZM3.75 2.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm0 9.5a.75.75 0 1 0 0 1.5.75.75 0 0 0 0-1.5Zm8.25.75a.75.75 0 1 0 1.5 0 .75.75 0 0 0-1.5 0Z",
    "merged": "M5.45 5.154A4.25 4.25 0 0 0 9.25 7.5h1.378a2.251 2.251 0 1 1 0 1.5H9.25A5.734 5.734 0 0 1 5 7.123v3.505a2.25 2.25 0 1 1-1.5 0V5.372a2.25 2.25 0 1 1 1.95-.218ZM4.25 13.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5Zm8.5-4.5a.75.75 0 1 0 0-1.5.75.75 0 0 0 0 1.5ZM5 3.25a.75.75 0 1 0 0 .005V3.25Z",
    "issue": "M8 9.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3Z M8 0a8 8 0 1 1 0 16A8 8 0 0 1 8 0ZM1.5 8a6.5 6.5 0 1 0 13 0 6.5 6.5 0 0 0-13 0Z",
    "repo": "M2 2.5A2.5 2.5 0 0 1 4.5 0h8.75a.75.75 0 0 1 .75.75v12.5a.75.75 0 0 1-.75.75h-2.5a.75.75 0 0 1 0-1.5h1.75v-2h-8a1 1 0 0 0-.714 1.7.75.75 0 1 1-1.072 1.05A2.495 2.495 0 0 1 2 11.5Zm10.5-1h-8a1 1 0 0 0-1 1v6.708A2.486 2.486 0 0 1 4.5 9h8ZM5 12.25a.25.25 0 0 1 .25-.25h3.5a.25.25 0 0 1 .25.25v3.25a.25.25 0 0 1-.4.2l-1.45-1.087a.249.249 0 0 0-.3 0L5.4 15.7a.25.25 0 0 1-.4-.2Z",
}

BASE_STYLE = f"""
  .title {{ font: 600 18px {FONT}; fill: {TITLE}; }}
  .label {{ font: 400 14px {FONT}; fill: {TEXT}; }}
  .value {{ font: 700 14px {FONT}; fill: {TEXT}; }}
  .muted {{ font: 400 12px {FONT}; fill: {MUTED}; }}
  .fade {{ opacity: 0; animation: fadeIn .5s ease-out forwards; }}
  @keyframes fadeIn {{ to {{ opacity: 1; }} }}
  @keyframes grow {{ from {{ transform: scaleX(0); }} to {{ transform: scaleX(1); }} }}
"""


def fmt(n: int) -> str:
    if n >= 10_000:
        return f"{n / 1000:.1f}k".replace(".0k", "k")
    return f"{n:,}"


def render_stats(user, commits, repos) -> str:
    name = (user["name"] or user["login"]).split()[0]
    stars = sum(r["stargazerCount"] for r in repos)
    items = [
        ("star", "Total Stars", stars),
        ("commit", "Total Commits", commits),
        ("pr", "Total PRs", user["pullRequests"]["totalCount"]),
        ("merged", "Merged PRs", user["mergedPRs"]["totalCount"]),
        ("issue", "Total Issues", user["issues"]["totalCount"]),
        ("repo", "Contributed to", user["repositoriesContributedTo"]["totalCount"]),
    ]
    w, h = 495, 195
    rows = []
    for i, (icon, label, value) in enumerate(items):
        col, row = i % 2, i // 2
        x, y = 25 + col * 235, 70 + row * 38
        rows.append(f"""
  <g class="fade" style="animation-delay:{150 + i * 120}ms" transform="translate({x},{y})">
    <path transform="translate(0,-13)" fill="{ICON}" d="{ICONS[icon]}"/>
    <text x="26" y="0" class="label">{label}</text>
    <text x="205" y="0" class="value" text-anchor="end">{fmt(value)}</text>
  </g>""")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="{escape(name)}'s GitHub stats">
<style>{BASE_STYLE}</style>
<rect width="{w}" height="{h}" rx="6" fill="{BG}"/>
<text x="25" y="35" class="title fade">{escape(name)}'s GitHub Stats</text>
{''.join(rows)}
</svg>
"""


def render_languages(langs) -> str:
    w, h = 495, 195
    bar_x, bar_y, bar_w, bar_h = 25, 55, w - 50, 10
    segs, legend = [], []
    x = bar_x
    for i, (name, pct, color) in enumerate(langs):
        seg_w = bar_w * pct / 100
        if i == len(langs) - 1:
            seg_w = bar_x + bar_w - x
        segs.append(f'<rect x="{x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{color}"/>')
        x += seg_w
        col, row = i % 2, i // 2
        lx, ly = 25 + col * 230, 92 + row * 22
        legend.append(f"""
  <g class="fade" style="animation-delay:{300 + i * 90}ms" transform="translate({lx},{ly})">
    <circle cx="5" cy="-4" r="5" fill="{color}"/>
    <text x="16" y="0" class="label">{escape(name)}</text>
    <text x="200" y="0" class="muted" text-anchor="end">{pct:.1f}%</text>
  </g>""")
    if not langs:
        legend.append(f'<text x="25" y="100" class="muted">No language data yet</text>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" aria-label="Most used languages">
<style>{BASE_STYLE}
  .bar {{ transform-origin: {bar_x}px 0; animation: grow .9s ease-out; }}
</style>
<defs><clipPath id="round"><rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5"/></clipPath></defs>
<rect width="{w}" height="{h}" rx="6" fill="{BG}"/>
<text x="25" y="35" class="title fade">Languages Across My Repos</text>
<rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="5" fill="{TRACK}"/>
<g clip-path="url(#round)"><g class="bar">{''.join(segs)}</g></g>
{''.join(legend)}
</svg>
"""


# ------------------------------------------------------------------------ main

def main() -> None:
    token = os.environ.get("GH_TOKEN")
    login = os.environ.get("GH_USER")
    if not token or not login:
        raise SystemExit("GH_TOKEN and GH_USER must be set")

    include_private = env_flag("INCLUDE_PRIVATE")
    user, commits, repos = fetch_all(login, token, include_private)

    langs = compute_languages(
        repos, env_list("EXCLUDE_LANGUAGES"), env_list("EXCLUDE_REPOS"),
        int(os.environ.get("MAX_LANGUAGES") or 9))

    ASSETS.mkdir(exist_ok=True)
    (ASSETS / "stats.svg").write_text(render_stats(user, commits, repos), encoding="utf-8")
    (ASSETS / "languages.svg").write_text(render_languages(langs), encoding="utf-8")
    print(f"stats: {commits} commits, {len(repos)} repos, {len(langs)} languages")


if __name__ == "__main__":
    main()
