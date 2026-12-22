#!/usr/bin/env python3
"""Generate MAGI Amber SVG project cards and GitHub language stats."""

from __future__ import annotations

import argparse
import html
import json
import os
import subprocess
import sys
import textwrap
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
CONFIG_PATH = ROOT / "projects.json"

FONT_SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
FONT_MONO = "'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      nodes {
        name
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def render_project_card(project: dict, theme: dict) -> str:
    width = 410
    height = 152

    bg = theme["bg"]
    badge_bg = theme["badgeBg"]
    accent = theme["accent"]
    text_color = theme["text"]
    text_hi = theme["textHighlight"]
    border = theme["border"]
    border_opacity = theme.get("borderOpacity", 0.32)

    title = esc(project["title"])
    lines = textwrap.wrap(project["description"], width=48)[:3]

    # Center description vertically in the middle band
    if len(lines) == 1:
        desc_start_y = 74
    elif len(lines) == 2:
        desc_start_y = 66
    else:
        desc_start_y = 59

    desc_svg = []
    for idx, line in enumerate(lines):
        y = desc_start_y + idx * 18
        desc_svg.append(
            f'  <text x="{width / 2:.1f}" y="{y}" text-anchor="middle" '
            f'fill="{text_color}" font-family="{FONT_SANS}" font-size="12.5" '
            f'font-weight="400">{esc(line)}</text>'
        )

    # Calculate centered badge row geometry
    badges = project.get("badges", [])
    badge_specs = []
    gap = 7
    badge_h = 22
    char_w = 6.9
    for b in badges:
        label = b["label"].upper()
        bw = round(26 + len(label) * char_w)
        badge_specs.append((label, b.get("color", accent), bw))

    total_w = sum(bw for _, _, bw in badge_specs) + gap * max(0, len(badge_specs) - 1)
    cur_x = (width - total_w) / 2.0
    badge_y = 113

    badges_svg = []
    for label, dot_color, bw in badge_specs:
        badges_svg.append(
            f'  <g transform="translate({cur_x:.1f}, {badge_y})">\n'
            f'    <rect width="{bw}" height="{badge_h}" rx="1.5" fill="{badge_bg}" '
            f'stroke="{border}" stroke-opacity="0.28" stroke-width="1"/>\n'
            f'    <rect x="8" y="8" width="6" height="6" rx="1" fill="{esc(dot_color)}"/>\n'
            f'    <text x="19" y="14.5" fill="{text_hi}" font-family="{FONT_MONO}" '
            f'font-size="10" font-weight="600" letter-spacing="0.4">{esc(label)}</text>\n'
            f'  </g>'
        )
        cur_x += bw + gap

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="{title}">\n'
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="2" '
        f'fill="{bg}" stroke="{border}" stroke-opacity="{border_opacity}" stroke-width="1"/>\n'
        f'  <rect x="1" y="1" width="{width - 2}" height="2.5" fill="{accent}" fill-opacity="0.9"/>\n'
        f'  <text x="{width / 2:.1f}" y="38" text-anchor="middle" fill="{accent}" '
        f'font-family="{FONT_MONO}" font-size="16.5" font-weight="700" '
        f'letter-spacing="0.4">{title}</text>\n'
        + "\n".join(desc_svg)
        + "\n"
        + "\n".join(badges_svg)
        + "\n</svg>\n"
    )


def fetch_languages(username: str) -> list[tuple[str, float, str]]:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")

    data = None
    if token:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=payload,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": f"{username}-profile-generator",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    else:
        out = subprocess.check_output(
            ["gh", "api", "graphql", "-f", f"query={GRAPHQL_QUERY}", "-f", f"login={username}"],
            text=True,
        )
        data = json.loads(out)

    if not data or "data" not in data or not data["data"].get("user"):
        raise RuntimeError(f"Unexpected GraphQL response: {data}")

    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in data["data"]["user"]["repositories"]["nodes"]:
        for edge in repo["languages"]["edges"]:
            name = edge["node"]["name"]
            totals[name] = totals.get(name, 0) + edge["size"]
            colors[name] = edge["node"]["color"] or "#94A3B8"

    grand_total = sum(totals.values()) or 1
    ranked = sorted(totals.items(), key=lambda kv: -kv[1])[:6]
    return [(name, (size / grand_total) * 100.0, colors[name]) for name, size in ranked]


def render_languages_card(langs: list[tuple[str, float, str]], theme: dict) -> str:
    width = 440
    height = 168

    bg = theme["bg"]
    accent = theme["accent"]
    text_hi = theme["textHighlight"]
    text_color = theme["text"]
    border = theme["border"]
    border_opacity = theme.get("borderOpacity", 0.32)

    pad_x = 22
    bar_y = 50
    bar_w = width - pad_x * 2
    bar_h = 9

    # Normalize top-6 sum for full stacked bar width
    shown_sum = sum(pct for _, pct, _ in langs) or 100.0
    bar_segments = []
    cur_x = float(pad_x)
    for idx, (name, pct, color) in enumerate(langs):
        seg_w = (pct / shown_sum) * bar_w
        if idx == len(langs) - 1:
            seg_w = (pad_x + bar_w) - cur_x
        bar_segments.append(
            f'    <rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 1.0):.2f}" '
            f'height="{bar_h}" fill="{esc(color)}"/>'
        )
        cur_x += seg_w

    # 2-column legend grid
    col_x = [pad_x, width / 2 + 10]
    col_right_x = [width / 2 - 14, width - pad_x]
    start_y = 84
    row_h = 26

    legend_svg = []
    for idx, (name, pct, color) in enumerate(langs):
        col = idx % 2
        row = idx // 2
        x = col_x[col]
        rx = col_right_x[col]
        y = start_y + row * row_h
        legend_svg.append(
            f'  <g>\n'
            f'    <rect x="{x:.1f}" y="{y - 8}" width="8" height="8" rx="1" fill="{esc(color)}"/>\n'
            f'    <text x="{x + 14:.1f}" y="{y}" fill="{text_color}" font-family="{FONT_SANS}" '
            f'font-size="12.5" font-weight="500">{esc(name)}</text>\n'
            f'    <text x="{rx:.1f}" y="{y}" text-anchor="end" fill="{text_hi}" '
            f'font-family="{FONT_MONO}" font-size="12" opacity="0.9">{pct:.1f}%</text>\n'
            f'  </g>'
        )

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Most Used Languages">\n'
        f'  <defs>\n'
        f'    <clipPath id="bar-clip">\n'
        f'      <rect x="{pad_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="1.5"/>\n'
        f'    </clipPath>\n'
        f'  </defs>\n'
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="2" '
        f'fill="{bg}" stroke="{border}" stroke-opacity="{border_opacity}" stroke-width="1"/>\n'
        f'  <rect x="1" y="1" width="{width - 2}" height="2.5" fill="{accent}" fill-opacity="0.9"/>\n'
        f'  <text x="{pad_x}" y="33" fill="{accent}" font-family="{FONT_MONO}" '
        f'font-size="14" font-weight="700" letter-spacing="0.3">Most Used Languages</text>\n'
        f'  <rect x="{pad_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="1.5" '
        f'fill="#FFFFFF" fill-opacity="0.08"/>\n'
        f'  <g clip-path="url(#bar-clip)">\n'
        + "\n".join(bar_segments)
        + "\n  </g>\n"
        + "\n".join(legend_svg)
        + "\n</svg>\n"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate MAGI Amber profile SVG assets.")
    parser.add_argument("--cards-only", action="store_true", help="Only regenerate project cards")
    args = parser.parse_args()

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    theme = config["theme"]
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    for project in config["projects"]:
        svg = render_project_card(project, theme)
        out_path = ASSETS_DIR / f"card-{project['slug']}.svg"
        out_path.write_text(svg, encoding="utf-8")
        print(f"Wrote {out_path.relative_to(ROOT)}")

    if not args.cards_only:
        langs = fetch_languages(config["username"])
        lang_svg = render_languages_card(langs, theme)
        lang_path = ASSETS_DIR / "languages.svg"
        lang_path.write_text(lang_svg, encoding="utf-8")
        print(f"Wrote {lang_path.relative_to(ROOT)}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
