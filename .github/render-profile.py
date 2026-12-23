"""Render the monochrome profile dashboard from GitHub and Last.fm history."""

import argparse
from base64 import b64encode
from collections import defaultdict
import json
import os
import re
from html import escape
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET


SVG = "http://www.w3.org/2000/svg"
ET.register_namespace("", SVG)
PALETTE = ("#18181b", "#3f3f46", "#71717a", "#a1a1aa", "#f4f4f5")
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


def panel(x, y, width, height, title, body, symbol=None, heading_class="heading"):
    heading = label(56 if symbol else 24, 40, title, heading_class)
    if symbol:
        heading = icon(24, 22, symbol, 21) + heading
    return f"""<g transform="translate({x} {y})">
    <rect class="surface" x=".75" y=".75" width="{width - 1.5}" height="{height - 1.5}" rx="20"/>
    {heading}
    {''.join(body)}
  </g>"""


def profile_card(x, y, width, user):
    globe = "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM2 12h20M12 2C6 8 6 16 12 22C18 16 18 8 12 2Z"
    phone = "M7 2h10q2 0 2 2v16q0 2-2 2H7q-2 0-2-2V4q0-2 2-2ZM11 18h2"
    parts = [
        label(width - 24, 40, f"@{user}", "muted", "end"),
        label(24, 65, "17 y/o · arch btw!", "body"),
        icon(width - 106, 51, globe, 15),
        label(width - 24, 65, "aki101.in", "muted", "end"),
        f'<path d="M24 82H{width - 24}" stroke="#a1a1aa" stroke-opacity=".18"/>',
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
        parts.append(label(150, line, value, "profile-value"))
    return panel(x, y, width, 180, "hotaro", parts, heading_class="profile-name")


def stat_card(x, y, width, rows):
    parts = []
    for index, ((name, value), path) in enumerate(zip(rows, ICONS)):
        line = 74 + index * 30
        parts.append(icon(24, line - 16, path))
        parts.append(label(56, line, name, "body"))
        parts.append(label(width - 24, line, value, "metric", "end"))
    return panel(x, y, width, 220, "GitHub activity", parts, ACTIVITY)


def language_card(x, y, width, rows):
    colors = ("#f4f4f5", "#b4b4bd", "#82828c", "#5a5a64", "#d4d4d8", "#3f3f46")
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
    return panel(x, y, width, 220, "Top languages", parts, CODE)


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


def listen_card(x, y, width, rows, artwork):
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
    if cover:
        parts.append(f'<clipPath id="cover"><circle cx="{cx}" cy="{cy}" r="50"/></clipPath>'
                     f'<image x="{cx - 50}" y="{cy - 50}" width="100" height="100" href="{cover}" clip-path="url(#cover)"/>')
    else:
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="50" fill="#18181b"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="36" fill="none" stroke="#3f3f46"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="16" fill="#71717a"/>'
                     f'<circle cx="{cx}" cy="{cy}" r="4" fill="#09090b"/>')
    parts.append(f'<circle cx="{cx}" cy="{cy}" r="50" fill="none" stroke="#fff" stroke-opacity=".22"/>')
    if len(rows) > 1:
        previous, singer, _, _ = rows[1]
        text = fit_lines(f"{previous} · {singer}", width - 132, 14, 1)[0]
        parts.append(f'<path d="M24 176H{width - 24}" stroke="#a1a1aa" stroke-opacity=".18"/>')
        parts.append(label(24, 201, "Previous", "previous"))
        parts.append(label(101, 201, text, "previous-track"))
    return panel(x, y, width, 220, "Last played", parts, HEADPHONES, heading_class="music-label")


def snake_card(x, y, width, height, source, still):
    snake = ET.parse(source).getroot()
    style = snake.find(f"{{{SVG}}}style")
    if style is None or not style.text:
        raise ValueError("Snake artwork missing its animation")
    colors = {"cb": "transparent", "cs": "#ffffff", "ce": PALETTE[0]}
    colors.update({f"c{index}": color for index, color in enumerate(PALETTE)})
    theme = ";".join(f"--{name}:{color}" for name, color in colors.items())
    style.text = re.sub(r":root\{[^}]*\}", "", style.text, count=1)
    if still:
        style.text += ".c,.s,.u{animation:none!important}"
    snake.attrib.update(x="24", y="58", width=str(width - 48), height=str(height - 74),
                        viewBox="0 -16 848 176", preserveAspectRatio="none",
                        overflow="visible", style=theme)
    return panel(x, y, width, height, "Contribution snake",
                 [ET.tostring(snake, encoding="unicode")], CALENDAR)


STYLES = """
    text {font-family:Aspekta,system-ui,sans-serif;font-weight:450;fill:#f4f4f5}
    .surface {fill:#0d0e11;fill-opacity:.90;stroke:#a1a1aa;stroke-opacity:.20;stroke-width:1.5}
    .icon {fill:none;stroke:#d4d4d8;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
    .profile-name {font-size:22px;font-weight:600;letter-spacing:-.4px}
    .heading {font-size:20px;font-weight:600;letter-spacing:-.3px}
    .music-label {font-size:17px;font-weight:500;opacity:.76}
    .body {font-size:16px;fill:#e4e4e7}
    .profile-value {font-size:15px;fill:#e4e4e7}
    .muted,.artist {font-size:15px;fill:#a1a1aa}
    .language {font-size:15px;fill:#d4d4d8}
    .metric,.share {font-weight:600;font-variant-numeric:tabular-nums}
    .metric {font-size:17px;fill:#f4f4f5}
    .share {font-size:15px}
    .track {font-size:25px;font-weight:550;letter-spacing:-.5px}
    .previous,.previous-track {font-size:14px;fill:#71717a}
    .previous-track {fill:#d4d4d8}
"""


def music_panel(tracks, artwork, compact):
    layout = (16, 836, 432) if compact else (828, 448, 340)
    return MUSIC_START + listen_card(*layout, tracks, artwork) + MUSIC_END


MUSIC_START = "<!-- Last.fm -->"
MUSIC_END = "<!-- /Last.fm -->"


def refresh_music(output, tracks):
    scenes = {}
    for size in ("", "-compact"):
        for motion in ("", "-still"):
            target = output / f"dashboard{size}{motion}.svg"
            before, start, rest = target.read_text(encoding="utf-8").partition(MUSIC_START)
            current, end, after = rest.partition(MUSIC_END)
            if not start or not end:
                raise ValueError(f"Missing music panel in {target}. Run a full refresh first.")
            scenes[target] = (before, current, after, bool(size))

    artist = tracks[0][1]
    for _, current, _, compact in scenes.values():
        image = ET.fromstring(current).find("image")
        cover = image.get("href", "") if image is not None else ""
        if music_panel(tracks, (cover, artist), compact) != MUSIC_START + current + MUSIC_END:
            break
    else:
        return

    artwork = track_artwork(*tracks[0])
    for target, (before, _, after, compact) in scenes.items():
        save_scene(target, before + music_panel(tracks, artwork, compact) + after)


def save_scene(target, scene):
    staged = target.with_suffix(".svg.tmp")
    staged.write_text(scene, encoding="utf-8", newline="\n")
    staged.replace(target)


def dashboard(stats, languages, tracks, artwork, snake, user, backdrop, font, compact, still):
    if compact:
        width, height = 464, 1072
        panels = (
            profile_card(16, 16, 432, user),
            snake_card(16, 208, 432, 152, snake, still),
            language_card(16, 372, 432, languages),
            stat_card(16, 604, 432, stats),
            music_panel(tracks, artwork, compact),
        )
    else:
        width, height = 1200, 700
        panels = (
            profile_card(32, 32, 412, user),
            snake_card(32, 228, 780, 204, snake, still),
            language_card(32, 448, 412, languages),
            stat_card(460, 448, 352, stats),
            music_panel(tracks, artwork, compact),
        )

    return f"""<svg xmlns="{SVG}" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">
  <title id="title">hotaro’s profile, GitHub activity, top languages and recent listens over monochrome ASCII.</title>
  <style>{font}{STYLES}</style>
  <rect width="{width}" height="{height}" fill="#09090b"/>
  <image width="{width}" height="{height}" preserveAspectRatio="xMidYMid slice" href="{backdrop}"/>
  <rect width="{width}" height="{height}" fill="#000000" fill-opacity=".22"/>
  {''.join(panels)}
</svg>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--github", default="Hotaro26")
    parser.add_argument("--lastfm", default="hotaro344")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--snake", type=Path)
    mode.add_argument("--music-only", action="store_true")
    parser.add_argument("--output", type=Path, default=Path("assets"))
    parser.add_argument("--art", type=Path, default=Path("assets"))
    args = parser.parse_args()

    tracks = listens_panel(args.lastfm)
    if args.music_only:
        refresh_music(args.output, tracks)
        return

    stats, languages = fetch_github_data(args.github)
    artwork = track_artwork(*tracks[0])
    font_dir = args.art / "fonts"
    font_data = b64encode((font_dir / "AspektaVF.woff2").read_bytes()).decode("ascii")
    font = (font_dir / "font.css").read_text(encoding="utf-8").replace(
        "AspektaVF.woff2", f"data:font/woff2;base64,{font_data}")
    args.output.mkdir(parents=True, exist_ok=True)
    for still in (False, True):
        motion_suffix = "-still" if still else ""
        water = args.art / f"ascii-water{motion_suffix}.webp"
        backdrop = "data:image/webp;base64," + b64encode(water.read_bytes()).decode("ascii")
        for compact in (False, True):
            size_suffix = "-compact" if compact else ""
            scene = dashboard(stats, languages, tracks, artwork, args.snake, args.github,
                              backdrop, font, compact, still)
            target = args.output / f"dashboard{size_suffix}{motion_suffix}.svg"
            save_scene(target, scene)


if __name__ == "__main__":
    main()
