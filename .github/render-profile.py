"""Render the monochrome profile dashboard from GitHub and Last.fm history."""

import argparse
from base64 import b64encode
from collections import defaultdict
import json
import math
import os
import random
import re
from html import escape
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
THEMES = {
    "dark": {
        "bg": "#0d1017",
        "scrim": "#0d1017",
        "scrim_opacity": ".18",
        "surface": "#121720",
        "surface_opacity": ".88",
        "cookie": "#222936",
        "cookie_opacity": ".95",
        "border": "#3d444d",
        "border_opacity": ".55",
        "divider": "#3d444d",
        "divider_opacity": ".45",
        "icon": "#c9d1d9",
        "text": "#f0f6fc",
        "body": "#d0d7de",
        "muted": "#8b949e",
        "language": "#c9d1d9",
        "metric": "#f0f6fc",
        "previous": "#8b949e",
        "previous_track": "#d0d7de",
        "disc_ring": "#f0f6fc",
        "disc_bg": "#161b22",
        "disc_groove": "#30363d",
        "disc_label": "#6e7681",
        "disc_hole": "#0d1017",
        "snake_head": "#f0f6fc",
        "palette": ("#161b22", "#30363d", "#586069", "#8b949e", "#f0f6fc"),
        "lang_colors": ("#f0f6fc", "#adbac7", "#768390", "#545d68", "#cdd9e5", "#373e47"),
        "backdrop_prefix": "ascii-water",
        "cover_filter": (
            '<filter id="cover-tint" color-interpolation-filters="sRGB">'
            '<feColorMatrix type="saturate" values="0.18"/>'
            '<feColorMatrix type="matrix" values="0.85 0 0 0 0.04  0 0.92 0 0 0.06  0 0 1.12 0 0.11  0 0 0 1 0"/>'
            '</filter>'
        ),
    },
    "light": {
        "bg": "#f4f4f5",
        "scrim": "#ffffff",
        "scrim_opacity": ".20",
        "surface": "#ffffff",
        "surface_opacity": ".88",
        "cookie": "#e4e4e7",
        "cookie_opacity": ".95",
        "border": "#a1a1aa",
        "border_opacity": ".45",
        "divider": "#71717a",
        "divider_opacity": ".22",
        "icon": "#3f3f46",
        "text": "#18181b",
        "body": "#27272a",
        "muted": "#71717a",
        "language": "#27272a",
        "metric": "#18181b",
        "previous": "#71717a",
        "previous_track": "#27272a",
        "disc_ring": "#18181b",
        "disc_bg": "#e4e4e7",
        "disc_groove": "#a1a1aa",
        "disc_label": "#71717a",
        "disc_hole": "#f4f4f5",
        "snake_head": "#09090b",
        "palette": ("#e4e4e7", "#a1a1aa", "#71717a", "#3f3f46", "#18181b"),
        "lang_colors": ("#18181b", "#52525b", "#71717a", "#a1a1aa", "#3f3f46", "#d4d4d8"),
        "backdrop_prefix": "ascii-water-light",
        "cover_filter": (
            '<filter id="cover-tint" color-interpolation-filters="sRGB">'
            '<feColorMatrix type="saturate" values="0"/>'
            '<feComponentTransfer>'
            '<feFuncR type="linear" slope="1.08" intercept="-0.03"/>'
            '<feFuncG type="linear" slope="1.08" intercept="-0.03"/>'
            '<feFuncB type="linear" slope="1.08" intercept="-0.03"/>'
            '</feComponentTransfer>'
            '</filter>'
        ),
    },
}
CALENDAR = "M5 5h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM8 3v4m8-4v4M3 10h18M8 14h1m3 0h1m3 0h1M8 17h1m3 0h1"
CODE = "m7 6-6 6 6 6m10-12 6 6-6 6M14 3l-4 18"
ACTIVITY = "M2 12h5l3-9 4 18 3-9h5"
HEADPHONES = "M3 15v-3a9 9 0 0 1 18 0v3M3 15q0-2 2-2h3v8H5q-2 0-2-2zm18 0q0-2-2-2h-3v8h3q2 0 2-2z"
ICONS = (
    "M12 2 15 8.5 22 9.5 17 14.5 18 21 12 18 6 21 7 14.5 2 9.5 9 8.5Z",
    "M2 12h5m10 0h5m-5 0a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z",
    "M5 8v8M8 5a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM8 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z"
    "M22 19a3 3 0 1 1-6 0 3 3 0 1 1 6 0ZM19 16V9a4 4 0 0 0-4-4h-3m3-3-3 3 3 3",
    "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM12 8v5m0 3v.1",
    "M4 19V5q0-2 2-2h14v14H6a2 2 0 0 0 0 4h14M8 7h7M8 11h4",
)


def github_headers():
    headers = {
        "User-Agent": "HotaroProfile/1.0 (https://github.com/Hotaro26/Hotaro26)",
        "Accept": "application/vnd.github+json",
    }
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def github_json(url, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = github_headers()
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=data, headers=headers)
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def github_graphql(user):
    query = """
    query($login: String!) {
      user(login: $login) {
        repositories(ownerAffiliations: OWNER, isFork: false, first: 100) {
          nodes {
            stargazerCount
            languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
              edges {
                size
                node { name }
              }
            }
          }
        }
        contributionsCollection {
          totalCommitContributions
          restrictedContributionsCount
          totalPullRequestContributions
          totalIssueContributions
        }
        pullRequests { totalCount }
        issues { totalCount }
        repositoriesContributedTo(contributionTypes: [COMMIT, ISSUE, PULL_REQUEST, REPOSITORY]) {
          totalCount
        }
      }
    }
    """
    result = github_json("https://api.github.com/graphql", {"query": query, "variables": {"login": user}})
    if "errors" in result or not result.get("data", {}).get("user"):
        raise ValueError(f"GitHub GraphQL error: {result.get('errors')}")
    return result["data"]["user"]


def github_rest_fallback(user):
    repos = github_json(f"https://api.github.com/users/{user}/repos?per_page=100&type=owner")
    stars = sum(repo.get("stargazers_count", 0) for repo in repos)
    prs = github_json(f"https://api.github.com/search/issues?q=author:{user}+type:pr")["total_count"]
    issues = github_json(f"https://api.github.com/search/issues?q=author:{user}+type:issue")["total_count"]

    lang_bytes = defaultdict(int)
    for repo in repos:
        if repo.get("fork"):
            continue
        langs = github_json(repo["languages_url"])
        for name, size in langs.items():
            lang_bytes[name] += size

    stats = [
        ("Stars", str(stars)),
        ("Public repos", str(len(repos))),
        ("Pull requests", str(prs)),
        ("Issues", str(issues)),
        ("Followers", str(github_json(f"https://api.github.com/users/{user}").get("followers", 0))),
    ]
    return stats, top_languages_from_bytes(lang_bytes)


def top_languages_from_bytes(lang_bytes):
    total = sum(lang_bytes.values())
    if total <= 0:
        raise ValueError("Language data missing")
    top = sorted(lang_bytes.items(), key=lambda item: item[1], reverse=True)[:6]
    top_total = sum(size for _, size in top)
    return [(name, f"{size / top_total * 100:.1f}%") for name, size in top]


def fetch_github_data(user):
    if os.environ.get("GITHUB_TOKEN"):
        data = github_graphql(user)
        contrib = data["contributionsCollection"]
        repos = data["repositories"]["nodes"]
        stars = sum(repo["stargazerCount"] for repo in repos)
        commits = contrib["totalCommitContributions"] + contrib["restrictedContributionsCount"]
        stats = [
            ("Stars", f"{stars:,}"),
            ("Commits (1y)", f"{commits:,}"),
            ("Pull requests", f"{data['pullRequests']['totalCount']:,}"),
            ("Issues", f"{data['issues']['totalCount']:,}"),
            ("Contributed to", f"{data['repositoriesContributedTo']['totalCount']:,}"),
        ]
        lang_bytes = defaultdict(int)
        for repo in repos:
            for edge in repo["languages"]["edges"]:
                lang_bytes[edge["node"]["name"]] += edge["size"]
        return stats, top_languages_from_bytes(lang_bytes)
    return github_rest_fallback(user)


def parse_lastfm_tracks(raw_tracks):
    if isinstance(raw_tracks, dict):
        raw_tracks = [raw_tracks]
    tracks = []
    for item in raw_tracks[:2]:
        title = item.get("name", "Unknown")
        artist = item.get("artist", {}).get("#text", "Unknown")
        album = item.get("album", {}).get("#text", "")
        images = item.get("image", [])
        cover_url = next((img.get("#text", "") for img in reversed(images) if img.get("#text")), "")
        tracks.append((title, artist, album, cover_url))
    return tracks


def listens_panel(user):
    api_key = os.environ.get("LASTFM_API_KEY", "").strip()
    if api_key:
        params = urlencode({
            "method": "user.getrecenttracks",
            "user": user,
            "api_key": api_key,
            "format": "json",
            "limit": 2,
        })
        url = f"https://ws.audioscrobbler.com/2.0/?{params}"
        request = Request(url, headers={"User-Agent": "HotaroProfile/1.0"})
        with urlopen(request, timeout=15) as response:
            payload = json.load(response)
        tracks = parse_lastfm_tracks(payload.get("recenttracks", {}).get("track", []))
    else:
        url = f"https://lastfm-last-played.biancarosa.com.br/{user}/latest-song"
        request = Request(url, headers={"User-Agent": "HotaroProfile/1.0"})
        with urlopen(request, timeout=15) as response:
            payload = json.load(response)
        track = payload.get("track")
        tracks = parse_lastfm_tracks(track) if track else []

    if not tracks:
        return [("No recent track", f"last.fm/user/{user}", "", "")]
    return tracks


def track_artwork(title, artist, album, lastfm_cover=""):
    def normalized(value):
        return " ".join(re.findall(r"\w+", value.casefold()))

    # Try iTunes artwork first for crisp square covers, then fall back to Last.fm image URL.
    search = urlencode({"term": f"{title} {artist}", "entity": "song", "limit": 15})
    try:
        with urlopen(f"https://itunes.apple.com/search?{search}", timeout=8) as response:
            results = json.load(response)["results"]
        title_key = normalized(title)
        artist_key = normalized(artist)
        matches = []
        for item in results:
            name = normalized(item.get("trackName", ""))
            performers = normalized(item.get("artistName", ""))
            cover = item.get("artworkUrl100", "")
            url = urlsplit(cover)
            if (name == title_key or name.startswith(title_key + " from ")) and artist_key in performers:
                if url.scheme == "https" and url.hostname and url.hostname.endswith(".mzstatic.com"):
                    matches.append(item)
        if matches:
            match = next((item for item in matches if album and normalized(item.get("collectionName", "")).startswith(normalized(album))), matches[0])
            with urlopen(match["artworkUrl100"], timeout=8) as response:
                cover = response.read(150_001)
            if cover.startswith(b"\xff\xd8\xff") and len(cover) <= 150_000:
                return "data:image/jpeg;base64," + b64encode(cover).decode("ascii"), artist
    except (OSError, ValueError, KeyError):
        pass

    if lastfm_cover and lastfm_cover.startswith("https://"):
        try:
            with urlopen(lastfm_cover, timeout=8) as response:
                cover = response.read(150_001)
            if len(cover) <= 150_000:
                mime = "image/png" if cover.startswith(b"\x89PNG") else "image/jpeg"
                return f"data:{mime};base64," + b64encode(cover).decode("ascii"), artist
        except OSError:
            pass

    return "", artist


def label(x, y, value, kind="", align="start"):
    return f'<text x="{x}" y="{y}" class="{kind}" text-anchor="{align}">{escape(value)}</text>'


def icon(x, y, path, size=20):
    return (f'<path class="icon" d="{path}" '
            f'transform="translate({x} {y}) scale({size / 24:.4f})"/>')


def wavy_divider(x1, x2, y, amp=2.2, wavelength=18.0):
    pts = []
    span = int(x2 - x1 + wavelength)
    for dx in range(0, span + 1, 2):
        wy = y + amp * math.sin((dx / wavelength) * 2 * math.pi)
        pts.append(f"{x1 + dx},{wy:.2f}")
    return "M" + "L".join(pts)


def wavy_divider_svg(clip_id, x1, x2, y, divider_color, divider_opacity, still):
    d = wavy_divider(x1, x2, y)
    anim_cls = "" if still else ' class="wave-anim"'
    return (
        f'<clipPath id="{clip_id}"><rect x="{x1}" y="{y - 6}" width="{x2 - x1}" height="12"/></clipPath>'
        f'<g clip-path="url(#{clip_id})">'
        f'<path{anim_cls} d="{d}" fill="none" stroke="{divider_color}" stroke-opacity="{divider_opacity}" stroke-width="1.3" stroke-linecap="round"/>'
        f'</g>'
    )


def cookie_path(sides, radius=16.5, amp=0.12, phase=0.0, cx=0.0, cy=0.0):
    steps = 72
    pts = []
    for i in range(steps):
        theta = (i / steps) * 2 * math.pi
        r = radius * (1.0 + amp * math.cos(sides * (theta + phase)))
        pts.append(f"{cx + r * math.cos(theta):.2f},{cy + r * math.sin(theta):.2f}")
    return "M" + "L".join(pts) + "Z"


COOKIE_SPECS = (
    (8, 16.5, 0.16, 0.0),           # Sunny
    (4, 16.2, 0.14, math.pi / 4),   # 4-sided cookie
    (6, 16.2, 0.11, 0.0),           # 6-sided cookie
    (7, 16.2, 0.10, -math.pi / 14), # 7-sided cookie
    (9, 16.2, 0.09, 0.0),           # 9-sided cookie
)
COVER_SPECS = (
    (8, 46.0, 0.14, 0.0),           # Sunny
    (4, 46.0, 0.12, math.pi / 4),   # 4-sided cookie
    (6, 46.0, 0.10, 0.0),           # 6-sided cookie
    (7, 46.0, 0.09, -math.pi / 14), # 7-sided cookie
    (9, 46.0, 0.08, 0.0),           # 9-sided cookie
)
COOKIES = tuple(cookie_path(*s) for s in COOKIE_SPECS)
COVER_COOKIES = tuple(cookie_path(*s) for s in COVER_SPECS)


HEADER_COOKIES = tuple(cookie_path(*s, cx=35.0, cy=32.5) for s in COOKIE_SPECS)


def panel(x, y, width, height, title, body, symbol=None, heading_class="heading", theme="dark", cookie_idx=None, still=False):
    heading = label(60 if symbol else 24, 40, title, heading_class)
    if symbol:
        t = THEMES[theme]
        idx = cookie_idx % len(HEADER_COOKIES) if cookie_idx is not None else random.randrange(len(HEADER_COOKIES))
        shape = HEADER_COOKIES[idx]
        anim = "" if still else '<animateTransform attributeName="transform" type="rotate" from="0 35 32.5" to="360 35 32.5" dur="24s" repeatCount="indefinite"/>'
        badge = f'<path d="{shape}" fill="{t["cookie"]}" fill-opacity="{t["cookie_opacity"]}">{anim}</path>'
        heading = badge + icon(26.5, 24, symbol, 17) + heading
    return f"""<g transform="translate({x} {y})">
    <rect class="surface" x=".75" y=".75" width="{width - 1.5}" height="{height - 1.5}" rx="20"/>
    {heading}
    {''.join(body)}
  </g>"""


def profile_card(x, y, width, user, theme, still=False):
    t = THEMES[theme]
    link = "M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"
    globe = "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM2 12h20M12 2C6 8 6 16 12 22C18 16 18 8 12 2Z"
    phone = "M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2ZM11 18h2"
    parts = [
        label(width - 24, 40, f"@{user}", "muted", "end"),
        label(24, 65, "17 y/o · arch btw!", "body"),
        icon(width - 106, 51, link, 15),
        label(width - 24, 65, "aki101.in", "muted", "end"),
        wavy_divider_svg("wave-profile", 24, width - 24, 82, t["divider"], t["divider_opacity"], still),
    ]
    rows = (
        (CODE, "Languages", "Kotlin · Python · TypeScript"),
        (globe, "Web", "React · Next.js · Tailwind"),
        (phone, "Mobile & OS", "Android · Flutter · Arch"),
    )
    for index, (symbol, key, value) in enumerate(rows):
        line = 107 + index * 25
        parts.append(icon(24, line - 14, symbol, 17))
        parts.append(label(50, line, key, "muted"))
        parts.append(label(160, line, value, "profile-value"))
    return panel(x, y, width, 180, "hotaro", parts, heading_class="profile-name", theme=theme, still=still)


def stat_card(x, y, width, rows, theme="dark", cookie_idx=None, still=False):
    parts = []
    for index, ((name, value), path) in enumerate(zip(rows, ICONS)):
        line = 74 + index * 30
        parts.append(icon(24, line - 16, path))
        parts.append(label(56, line, name, "body"))
        parts.append(label(width - 24, line, value, "metric", "end"))
    return panel(x, y, width, 220, "GitHub activity", parts, ACTIVITY, theme=theme, cookie_idx=cookie_idx, still=still)


def language_card(x, y, width, rows, theme, cookie_idx=None, still=False):
    colors = THEMES[theme]["lang_colors"]
    total = sum(float(percent[:-1]) for _, percent in rows)
    if total <= 0 or len(rows) > len(colors):
        raise ValueError("Invalid language breakdown")
    bar_width = width - 48
    parts = [
        f'<clipPath id="bar"><rect x="24" y="62" width="{bar_width}" height="12" rx="6"/></clipPath>',
        '<g clip-path="url(#bar)">',
    ]
    left = 24
    for (_, percent), color in zip(rows, colors):
        segment = float(percent[:-1]) / total * bar_width
        parts.append(f'<rect x="{left:.2f}" y="62" width="{segment:.2f}" height="12" fill="{color}"/>')
        left += segment
    parts.append('</g>')
    gap = 24
    column = (bar_width - gap) / 2
    for index, (name, percent) in enumerate(rows):
        left = 24 + index // 3 * (column + gap)
        line = 112 + index % 3 * 37
        parts.append(f'<circle cx="{left + 5}" cy="{line - 6}" r="5" fill="{colors[index]}"/>')
        parts.append(label(left + 17, line, fit_lines(name, column - 78, 15, 1)[0], "language"))
        parts.append(label(left + column, line, percent, "share", "end"))
    return panel(x, y, width, 220, "Top languages", parts, CODE, theme=theme, cookie_idx=cookie_idx, still=still)


def fit_lines(value, width, size, limit=2):
    """Wrap by estimated glyph width so wide letters and non-Latin titles fit the card."""
    def measure(text):
        units = 0
        for char in text:
            if char in "ilItf jr.,:!'|":
                units += .31
            elif char in "saceopuvnxz":
                units += .54
            elif char in "WMwm@%&" or ord(char) > 0x2ff:
                units += 1
            else:
                units += .71 if char.isupper() else .58
        return units * size

    lines = []
    pending = " ".join(value.split())
    while pending and len(lines) < limit:
        if measure(pending) <= width:
            lines.append(pending)
            break
        last = len(lines) == limit - 1
        end = 1
        while end < len(pending) and measure(pending[:end + 1] + ("…" if last else "")) <= width:
            end += 1
        if not last:
            end = max(pending.rfind(" ", 0, end + 1), 0) or end
        lines.append(pending[:end].rstrip() + ("…" if last else ""))
        pending = pending[end:].lstrip()
    return lines or [""]


def listen_card(x, y, width, rows, artwork, theme, cookie_idx=None, cover_idx=None, still=False):
    t = THEMES[theme]
    title, _, _, _ = rows[0]
    cover, artist = artwork
    cx, cy = width - 74, 110
    text_width = width - 160
    title_lines = fit_lines(title, text_width, 25)
    artist_lines = fit_lines(artist, text_width, 15)
    top = cy - (len(title_lines) * 28 + len(artist_lines) * 19 + 7) / 2
    parts = [label(24, top + 22 + index * 28, line, "track")
             for index, line in enumerate(title_lines)]
    top += len(title_lines) * 28 + 7
    parts.extend(label(24, top + 15 + index * 19, line, "artist")
                 for index, line in enumerate(artist_lines))
    idx = cover_idx % len(COVER_SPECS) if cover_idx is not None else random.randrange(len(COVER_SPECS))
    abs_shape = cookie_path(*COVER_SPECS[idx], cx=cx, cy=cy)
    anim = "" if still else f'<animateTransform attributeName="transform" type="rotate" from="0 {cx} {cy}" to="360 {cx} {cy}" dur="24s" repeatCount="indefinite"/>'
    if cover:
        parts.append(f'<defs>{t["cover_filter"]}</defs>'
                     f'<clipPath id="cover"><path d="{abs_shape}">{anim}</path></clipPath>'
                     f'<image x="{cx - 58}" y="{cy - 58}" width="116" height="116" preserveAspectRatio="xMidYMid slice" href="{cover}" clip-path="url(#cover)" filter="url(#cover-tint)"/>')
    else:
        parts.append(f'<path d="{abs_shape}" fill="{t["disc_bg"]}">{anim}</path>'
                     f'<circle cx="{cx}" cy="{cy}" r="34" fill="none" stroke="{t["disc_groove"]}"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="15" fill="{t["disc_label"]}"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="4" fill="{t["disc_hole"]}"/>')
    parts.append(f'<path d="{abs_shape}" fill="none" stroke="{t["disc_ring"]}" stroke-opacity=".22">{anim}</path>')
    if len(rows) > 1:
        previous, singer, _, _ = rows[1]
        text = fit_lines(f"{previous} · {singer}", width - 132, 14, 1)[0]
        parts.append(wavy_divider_svg("wave-music", 24, width - 24, 177, t["divider"], t["divider_opacity"], still))
        parts.append(label(24, 201, "Previous", "previous"))
        parts.append(label(101, 201, text, "previous-track"))
    return panel(x, y, width, 220, "Last played", parts, HEADPHONES, heading_class="music-label", theme=theme, cookie_idx=cookie_idx, still=still)


def snake_card(x, y, width, height, source, still, theme, cookie_idx=None):
    t = THEMES[theme]
    palette = t["palette"]
    snake = ET.parse(source).getroot()
    style = snake.find(f"{{{SVG}}}style")
    if style is None or not style.text:
        raise ValueError("Snake artwork missing its animation")
    colors = {"cb": "transparent", "cs": t["snake_head"], "ce": palette[0]}
    colors.update({f"c{index}": color for index, color in enumerate(palette)})
    theme_vars = ";".join(f"--{name}:{color}" for name, color in colors.items())
    style.text = re.sub(r":root\{[^}]*\}", "", style.text, count=1)
    if still:
        style.text += ".c,.s,.u{animation:none!important}"
    snake.attrib.update(x="24", y="58", width=str(width - 48), height=str(height - 74),
                        viewBox="0 -16 848 176", preserveAspectRatio="none",
                        overflow="visible", style=theme_vars)
    return panel(x, y, width, height, "Contribution snake",
                 [ET.tostring(snake, encoding="unicode")], CALENDAR, theme=theme, cookie_idx=cookie_idx, still=still)


def theme_styles(theme):
    t = THEMES[theme]
    return f"""
    text {{font-family:Aspekta,system-ui,sans-serif;font-weight:450;fill:{t["text"]}}}
    .surface {{fill:{t["surface"]};fill-opacity:{t["surface_opacity"]};stroke:{t["border"]};stroke-opacity:{t["border_opacity"]};stroke-width:1.5}}
    .icon {{fill:none;stroke:{t["icon"]};stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}}
    .profile-name {{font-size:22px;font-weight:600;letter-spacing:-.4px}}
    .heading {{font-size:20px;font-weight:600;letter-spacing:-.3px}}
    .music-label {{font-size:17px;font-weight:500;opacity:.76}}
    .body {{font-size:16px;fill:{t["body"]}}}
    .profile-value {{font-size:15px;fill:{t["body"]}}}
    .muted,.artist {{font-size:15px;fill:{t["muted"]}}}
    .language {{font-size:15px;fill:{t["language"]}}}
    .metric,.share {{font-weight:600;font-variant-numeric:tabular-nums}}
    .metric {{font-size:17px;fill:{t["metric"]}}}
    .share {{font-size:15px}}
    .track {{font-size:25px;font-weight:550;letter-spacing:-.5px}}
    .previous,.previous-track {{font-size:14px;fill:{t["previous"]}}}
    .previous-track {{fill:{t["previous_track"]}}}
    @keyframes wave-slide {{from {{transform:translateX(0)}} to {{transform:translateX(-18px)}}}}
    .wave-anim {{animation:wave-slide 1.8s linear infinite}}
"""


def music_panel(tracks, artwork, compact, theme, cookie_idx=None, cover_idx=None, still=False):
    layout = (16, 836, 432) if compact else (828, 448, 340)
    return MUSIC_START + listen_card(*layout, tracks, artwork, theme, cookie_idx, cover_idx, still) + MUSIC_END


MUSIC_START = "<!-- Last.fm -->"
MUSIC_END = "<!-- /Last.fm -->"


def existing_music_state(output):
    target = output / "dashboard.svg"
    if not target.exists():
        return None, None, None
    _, start, rest = target.read_text(encoding="utf-8").partition(MUSIC_START)
    current, end, _ = rest.partition(MUSIC_END)
    if not start or not end:
        return None, None, None
    group = ET.fromstring(current)
    texts = [n for n in group.iter() if n.tag.endswith("text") and n.text]
    title_parts = [n.text for n in texts if n.get("class") == "track"]
    artist_parts = [n.text for n in texts if n.get("class") == "artist"]
    prev_node = next((n for n in texts if n.get("class") == "previous-track"), None)
    title = " ".join(title_parts).rstrip("…") if title_parts else None
    artist = " ".join(artist_parts).rstrip("…") if artist_parts else None
    return title, artist, (prev_node.text if prev_node is not None else None)


def with_previous_track(output, tracks):
    if len(tracks) > 1 or not tracks:
        return tracks
    cur_title, cur_artist = tracks[0][0], tracks[0][1]
    old_title, old_artist, old_prev = existing_music_state(output)
    if old_title and old_artist and old_title != "No recent track":
        if not cur_title.startswith(old_title) or not cur_artist.startswith(old_artist):
            return [tracks[0], (old_title, old_artist, "", "")]
        if old_prev and " · " in old_prev:
            prev_title, prev_artist = old_prev.rstrip("…").split(" · ", 1)
            return [tracks[0], (prev_title, prev_artist, "", "")]
    return tracks


def refresh_music(output, tracks):
    cur_title, cur_artist = tracks[0][0], tracks[0][1]
    old_title, old_artist, _ = existing_music_state(output)
    if old_title and old_artist and cur_title.startswith(old_title) and cur_artist.startswith(old_artist):
        return

    tracks = with_previous_track(output, tracks)
    scenes = {}
    for theme in ("dark", "light"):
        theme_suffix = "-light" if theme == "light" else ""
        for size in ("", "-compact"):
            for motion in ("", "-still"):
                target = output / f"dashboard{theme_suffix}{size}{motion}.svg"
                before, start, rest = target.read_text(encoding="utf-8").partition(MUSIC_START)
                current, end, after = rest.partition(MUSIC_END)
                if not start or not end:
                    raise ValueError(f"Missing music panel in {target}. Run a full refresh first.")
                scenes[target] = (before, current, after, bool(size), theme, bool(motion))

    desktop_covers = tuple(cookie_path(*s, cx=266, cy=110) for s in COVER_SPECS)
    compact_covers = tuple(cookie_path(*s, cx=358, cy=110) for s in COVER_SPECS)
    artist = tracks[0][1]
    for _, current, _, compact, theme, still in scenes.values():
        group = ET.fromstring(current)
        image = group.find("image")
        cover = image.get("href", "") if image is not None else ""
        clip_path = group.find("./clipPath/path")
        existing_shape = clip_path.get("d") if clip_path is not None else None
        if existing_shape is None:
            paths = [p for p in group.iter() if p.tag.endswith("path") and p.get("d", "").startswith("M")]
            existing_shape = paths[-1].get("d") if paths else None
        cover_pool = compact_covers if compact else desktop_covers
        cover_idx = cover_pool.index(existing_shape) if existing_shape in cover_pool else None
        header_path = group.find("path")
        header_d = header_path.get("d") if header_path is not None else None
        cookie_idx = HEADER_COOKIES.index(header_d) if header_d in HEADER_COOKIES else None
        if music_panel(tracks, (cover, artist), compact, theme, cookie_idx, cover_idx, still) != MUSIC_START + current + MUSIC_END:
            break
    else:
        return

    artwork = track_artwork(*tracks[0])
    new_cover_idx = random.randrange(len(COVER_SPECS))
    new_cookie_idx = random.randrange(len(HEADER_COOKIES))
    for target, (before, _, after, compact, theme, still) in scenes.items():
        save_scene(target, before + music_panel(tracks, artwork, compact, theme, new_cookie_idx, new_cover_idx, still) + after)


def save_scene(target, scene):
    staged = target.with_suffix(".svg.tmp")
    staged.write_text(scene, encoding="utf-8", newline="\n")
    staged.replace(target)


def waifu_panel(waifu_href):
    if not waifu_href:
        return ""
    return f'<image x="828" y="48" width="340" height="400" preserveAspectRatio="xMidYMax meet" href="{waifu_href}"/>'


def dashboard(stats, languages, tracks, artwork, snake, user, backdrop, font, compact, still, theme, waifu_href="", cookie_picks=(), cover_idx=None):
    t = THEMES[theme]
    c_snake, c_lang, c_stat, c_music = cookie_picks or (None, None, None, None)
    if compact:
        width, height = 464, 1072
        panels = (
            profile_card(16, 16, 432, user, theme, still),
            snake_card(16, 208, 432, 152, snake, still, theme, c_snake),
            language_card(16, 372, 432, languages, theme, c_lang, still),
            stat_card(16, 604, 432, stats, theme, c_stat, still),
            music_panel(tracks, artwork, compact, theme, c_music, cover_idx, still),
        )
    else:
        width, height = 1200, 700
        panels = (
            profile_card(32, 32, 412, user, theme, still),
            snake_card(32, 228, 780, 204, snake, still, theme, c_snake),
            waifu_panel(waifu_href),
            language_card(32, 448, 412, languages, theme, c_lang, still),
            stat_card(460, 448, 352, stats, theme, c_stat, still),
            music_panel(tracks, artwork, compact, theme, c_music, cover_idx, still),
        )

    return f"""<svg xmlns="{SVG}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">
  <title id="title">hotaro’s profile, GitHub activity, top languages and recent listens over monochrome ASCII.</title>
  <style>{font}{theme_styles(theme)}</style>
  <rect width="{width}" height="{height}" fill="{t["bg"]}"/>
  <image width="{width}" height="{height}" preserveAspectRatio="xMidYMid slice" href="{backdrop}"/>
  <rect width="{width}" height="{height}" fill="{t["scrim"]}" fill-opacity="{t["scrim_opacity"]}"/>
  {''.join(panels)}
</svg>
"""


FLAVOURS = ("water", "rain", "topo", "stars", "moire", "matrix", "snow", "sakura", "cats")
FLAVOUR_WEIGHTS = (1, 2, 1, 2, 1, 1, 5, 3, 3)
WAIFUS = ("waifu-1", "waifu-2", *(f"waifu-{i}" for i in range(4, 12)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", default="Hotaro26")
    parser.add_argument("--lastfm", default="hotaro344")
    parser.add_argument("--flavour", default="auto", choices=("auto", *FLAVOURS))
    parser.add_argument("--waifu", default="auto", choices=("auto", "none", *WAIFUS))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--snake", type=Path)
    mode.add_argument("--music-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("assets"))
    parser.add_argument("--art", type=Path, default=Path("assets"))
    args = parser.parse_args()

    tracks = with_previous_track(args.output, listens_panel(args.lastfm))
    if args.music_only:
        refresh_music(args.output, tracks)
        return

    flavour = random.choices(FLAVOURS, weights=FLAVOUR_WEIGHTS, k=1)[0] if args.flavour == "auto" else args.flavour
    waifu = random.choice(WAIFUS) if args.waifu == "auto" else args.waifu
    cookie_picks = tuple(random.randrange(len(HEADER_COOKIES)) for _ in range(4))
    cover_idx = random.randrange(len(COVER_SPECS))
    print(f"Rendering dashboard with ASCII flavour: {flavour}, waifu: {waifu}")

    stats, languages = fetch_github_data(args.github)
    artwork = track_artwork(*tracks[0])
    font_dir = args.art / "fonts"
    font_data = b64encode((font_dir / "AspektaVF.woff2").read_bytes()).decode("ascii")
    font = (font_dir / "font.css").read_text(encoding="utf-8").replace(
        "AspektaVF.woff2", f"data:font/woff2;base64,{font_data}")
    args.output.mkdir(parents=True, exist_ok=True)
    for theme in ("dark", "light"):
        theme_suffix = "-light" if theme == "light" else ""
        prefix = f"ascii-{flavour}{theme_suffix}"
        waifu_href = ""
        if waifu != "none":
            waifu_path = args.art / "waifu" / f"{waifu}{theme_suffix}.webp"
            waifu_href = "data:image/webp;base64," + b64encode(waifu_path.read_bytes()).decode("ascii")
        for still in (False, True):
            motion_suffix = "-still" if still else ""
            water = args.art / f"{prefix}{motion_suffix}.webp"
            backdrop = "data:image/webp;base64," + b64encode(water.read_bytes()).decode("ascii")
            for compact in (False, True):
                size_suffix = "-compact" if compact else ""
                scene = dashboard(stats, languages, tracks, artwork, args.snake, args.github,
                                  backdrop, font, compact, still, theme, waifu_href, cookie_picks, cover_idx)
                target = args.output / f"dashboard{theme_suffix}{size_suffix}{motion_suffix}.svg"
                save_scene(target, scene)


if __name__ == "__main__":
    main()
