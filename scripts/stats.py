"""Draw assets/stats-dark.svg from public GitHub data.

Run by .github/workflows/stats.yml. Needs only the standard library and GITHUB_TOKEN.
"""
import json
import os
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from html import escape

LOGIN = "nasarali03"

COLORS = dict(bg="#0d1117", line="#3d444d", ink="#f0f6fc", mut="#9198a1", acc="#3fb950", low="#21262d")


def graphql(query, **variables):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": LOGIN},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = json.load(response)
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body["data"]["user"]


def fetch():
    user = graphql(
        """query($login: String!) { user(login: $login) {
          createdAt
          followers { totalCount }
          pullRequests { totalCount }
          contributionsCollection { contributionCalendar {
            totalContributions weeks { contributionDays { contributionCount } } } }
        } }""",
        login=LOGIN,
    )

    repos, cursor = [], None
    while True:
        page = graphql(
            """query($login: String!, $cursor: String) { user(login: $login) {
              repositories(first: 100, after: $cursor, ownerAffiliations: OWNER, privacy: PUBLIC) {
                pageInfo { hasNextPage endCursor }
                nodes { isFork stargazerCount primaryLanguage { name color } } } } }""",
            login=LOGIN, cursor=cursor,
        )["repositories"]
        repos += page["nodes"]
        if not page["pageInfo"]["hasNextPage"]:
            break
        cursor = page["pageInfo"]["endCursor"]

    # The API returns at most one year of commits at a time.
    commits = 0
    now = datetime.now(timezone.utc)
    for year in range(int(user["createdAt"][:4]), now.year + 1):
        commits += graphql(
            """query($login: String!, $start: DateTime!, $end: DateTime!) { user(login: $login) {
              contributionsCollection(from: $start, to: $end) { totalCommitContributions } } }""",
            login=LOGIN, start=f"{year}-01-01T00:00:00Z", end=f"{year}-12-31T23:59:59Z",
        )["contributionsCollection"]["totalCommitContributions"]

    calendar = user["contributionsCollection"]["contributionCalendar"]
    own = [r for r in repos if not r["isFork"]]
    languages = Counter(
        (r["primaryLanguage"]["name"], r["primaryLanguage"]["color"] or "#8b949e")
        for r in own if r["primaryLanguage"]
    )
    return dict(
        figures=[
            ("Total commits", commits),
            ("Stars earned", sum(r["stargazerCount"] for r in own)),
            ("Pull requests", user["pullRequests"]["totalCount"]),
            ("Public repos", len(repos)),
            ("Followers", user["followers"]["totalCount"]),
        ],
        year_total=calendar["totalContributions"],
        weeks=[sum(d["contributionCount"] for d in w["contributionDays"]) for w in calendar["weeks"]],
        languages=languages.most_common(),
    )


def draw(data, t):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 330" role="img" '
        'aria-label="GitHub activity: '
        + escape(", ".join(f"{label} {value:,}" for label, value in data["figures"])) + '">',
        '<style>text{font-family:-apple-system,"Segoe UI",Helvetica,Arial,sans-serif}</style>',
        f'<rect x=".5" y=".5" width="839" height="329" rx="12" fill="{t["bg"]}" stroke="{t["line"]}"/>',
    ]

    def text(x, y, value, size, fill, extra=""):
        out.append(f'<text x="{x:.1f}" y="{y}" font-size="{size}" fill="{fill}" {extra}>{escape(str(value))}</text>')

    for i, (label, value) in enumerate(data["figures"]):
        x = 36 + i * 157
        text(x, 66, f"{value:,}", 34, t["ink"], 'font-weight="700"')
        text(x, 91, label, 15, t["mut"])

    # One bar per week, scaled to the busiest week.
    text(36, 138, f'{data["year_total"]:,} contributions in the last year', 15, t["ink"])
    weeks, base, tall = data["weeks"], 226, 70
    peak, step = max(weeks + [1]), 768 / max(len(weeks), 1)
    for i, count in enumerate(weeks):
        height = max(3, tall * count / peak)
        out.append(
            f'<rect x="{36 + i * step:.1f}" y="{base - height:.1f}" width="{step - 4:.1f}" '
            f'height="{height:.1f}" rx="2" fill="{t["acc"] if count else t["low"]}"/>'
        )

    # Main language of each repo; anything past the top five is grouped.
    languages = [(name, color, n) for (name, color), n in data["languages"][:5]]
    rest = sum(n for _, n in data["languages"][5:])
    if rest:
        languages.append(("Other", "#8b949e", rest))
    total = sum(n for *_, n in languages) or 1
    x = 36
    for name, color, n in languages:
        width = 768 * n / total
        out.append(f'<rect x="{x:.1f}" y="256" width="{max(width - 3, 1):.1f}" height="10" rx="3" fill="{color}"/>')
        x += width
    x = 36
    for name, color, n in languages:
        label = f"{name} {100 * n / total:.0f}%"
        out.append(f'<circle cx="{x + 5}" cy="292" r="5" fill="{color}"/>')
        text(x + 16, 297, label, 14, t["mut"])
        x += 34 + len(label) * 7.4
    out.append("</svg>")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    svg = draw(fetch(), COLORS)
    with open("assets/stats-dark.svg", "w", encoding="utf-8") as f:
        f.write(svg)
