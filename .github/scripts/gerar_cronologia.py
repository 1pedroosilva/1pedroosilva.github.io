#!/usr/bin/env python3
"""Coleta commits públicos e gera a cronologia do portfólio."""

from __future__ import annotations

import html
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "timeline" / "config.json"
DATA_PATH = ROOT / "timeline" / "data.json"
LIGHT_SVG_PATH = ROOT / "assets" / "linha-do-tempo-light.svg"
DARK_SVG_PATH = ROOT / "assets" / "linha-do-tempo-dark.svg"
PANORAMA_LIGHT_SVG_PATH = ROOT / "assets" / "linha-do-tempo-panorama-light.svg"
PANORAMA_DARK_SVG_PATH = ROOT / "assets" / "linha-do-tempo-panorama-dark.svg"
API = "https://api.github.com"
MONTHS = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")


def api_get(url: str) -> object:
    request = urllib.request.Request(url)
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("User-Agent", "portfolio-timeline-generator")
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        request.add_header("Authorization", f"Bearer {token}")

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API returned HTTP {error.code} for {url}: {detail}") from error
    except urllib.error.URLError as error:
        raise RuntimeError(f"Could not reach the GitHub API for {url}: {error.reason}") from error


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def fetch_commits(repo: str) -> list[dict[str, str]]:
    commits: list[dict[str, str]] = []
    seen: set[str] = set()
    page = 1

    while True:
        query = urllib.parse.urlencode({"per_page": 100, "page": page})
        response = api_get(f"{API}/repos/{repo}/commits?{query}")
        if not isinstance(response, list):
            raise RuntimeError(f"Unexpected commits response for {repo}")
        if not response:
            break

        for item in response:
            sha = item["sha"]
            if sha in seen:
                continue
            seen.add(sha)
            commit = item["commit"]
            committed_at = commit.get("author", {}).get("date") or commit["committer"]["date"]
            commits.append(
                {
                    "sha": sha,
                    "date": committed_at,
                    "message": commit["message"].splitlines()[0],
                    "url": item["html_url"],
                }
            )

        if len(response) < 100:
            break
        page += 1

    commits.sort(key=lambda commit: (parse_datetime(commit["date"]), commit["sha"]))
    return commits


def build_data(config: dict[str, object]) -> dict[str, object]:
    repositories = []
    commits_by_repo: dict[str, list[dict[str, str]]] = {}

    for repo_config in config["repositories"]:
        repo = repo_config["repo"]
        commits = fetch_commits(repo)
        if not commits:
            raise RuntimeError(f"No public commits found for {repo}")
        commits_by_repo[repo] = commits
        repositories.append(
            {
                "repo": repo,
                "label": repo_config["label"],
                "commits": commits,
            }
        )

    milestones = []
    for milestone in config["milestones"]:
        repo = milestone["repo"]
        if repo not in commits_by_repo:
            raise RuntimeError(f"Milestone references a repository not in config: {repo}")

        commit = None
        if "sha" in milestone:
            matches = [
                candidate
                for candidate in commits_by_repo[repo]
                if candidate["sha"].startswith(milestone["sha"])
            ]
            if len(matches) != 1:
                raise RuntimeError(
                    f"Expected one commit matching {milestone['sha']} in {repo}; found {len(matches)}"
                )
            commit = matches[0]
            milestone_date = parse_datetime(commit["date"]).date().isoformat()
        else:
            milestone_date = milestone["date"]

        if commit:
            url = commit["url"]
            sha = commit["sha"]
        else:
            day = date.fromisoformat(milestone_date)
            next_day = day + timedelta(days=1)
            url = (
                f"https://github.com/{repo}/commits?"
                f"since={day.isoformat()}T00%3A00%3A00Z"
                f"&until={next_day.isoformat()}T00%3A00%3A00Z"
            )
            sha = ""

        milestones.append(
            {
                "repo": repo,
                "date": milestone_date,
                "label": milestone["label"],
                "side": milestone.get("side", "above"),
                "sha": sha,
                "url": url,
            }
        )

    latest_commit = max(
        (
            commit["date"]
            for repository in repositories
            for commit in repository["commits"]
        ),
        key=parse_datetime,
    )
    return {
        "updated_at": latest_commit,
        "window_days": int(config["window_days"]),
        "repositories": repositories,
        "milestones": milestones,
    }


def date_label(day: date, include_year: bool = False) -> str:
    if day.day == 1:
        label = f"1 {MONTHS[day.month - 1]}"
    else:
        label = f"{day.day} {MONTHS[day.month - 1]}"
    return f"{label} {day.year}" if include_year else label


def build_svg(data: dict[str, object], dark: bool) -> str:
    return _build_svg(data, dark, full_history=False)


def build_panorama_svg(data: dict[str, object], dark: bool) -> str:
    return _build_svg(data, dark, full_history=True)


def _build_svg(data: dict[str, object], dark: bool, full_history: bool) -> str:
    repositories = data["repositories"]
    milestones = data["milestones"]
    window_days = data["window_days"]
    all_dates = [
        parse_datetime(commit["date"]).date()
        for repository in repositories
        for commit in repository["commits"]
    ]
    latest = max(all_dates)
    earliest = min(all_dates) if full_history else max(
        min(all_dates), latest - timedelta(days=window_days)
    )
    end = latest + timedelta(days=2)
    span_days = max((end - earliest).days, 1)

    label_width = 0 if full_history else 148
    right_pad = 28
    axis_y = 40
    track_height = 102
    center_offset = 53
    height = axis_y + len(repositories) * track_height + 24
    chart_width = max(924, span_days * 12) if full_history else 1100 - label_width - right_pad
    width = label_width + chart_width + right_pad
    range_description = (
        "em todo o histórico disponível"
        if full_history
        else f"nos últimos {window_days} dias"
    )
    include_year = full_history and span_days > 365

    def x_for(day: date) -> float:
        return label_width + (day - earliest).days / span_days * chart_width

    if dark:
        colors = {
            "background": "#151B19",
            "text": "#DCE3DE",
            "muted": "#8B9891",
            "rule": "#2C3633",
            "accent": "#79C4B0",
        }
    else:
        colors = {
            "background": "#E4E7E3",
            "text": "#16201C",
            "muted": "#5A6560",
            "rule": "#BFC6C0",
            "accent": "#0F4C42",
        }

    visible_commits: list[list[dict[str, str]]] = []
    for repository in repositories:
        visible_commits.append(
            [
                commit
                for commit in repository["commits"]
                if earliest <= parse_datetime(commit["date"]).date() <= latest
            ]
        )

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-labelledby="title description">',
        "<title id=\"title\">Atividade e marcos dos três projetos</title>",
        (
            f'<desc id="description">Commits agrupados por dia {range_description}, '
            "com marcos selecionados. O histórico completo e os commits individuais estão na "
            "cronologia interativa do portfólio.</desc>"
        ),
        "<style>"
        f".m{{font-family:JetBrains Mono,ui-monospace,monospace;font-size:11px;fill:{colors['muted']}}}"
        f".r{{font-family:JetBrains Mono,ui-monospace,monospace;font-size:11px;fill:{colors['text']}}}"
        f".g{{stroke:{colors['rule']};stroke-width:1}}"
        f".a{{stroke:{colors['accent']};fill:{colors['accent']}}}"
        "</style>",
        f'<rect width="{width}" height="{height}" fill="{colors["background"]}"/>',
        f'<line class="g" x1="{label_width}" y1="{axis_y}" x2="{width-right_pad}" y2="{axis_y}"/>',
    ]

    monthly_ticks = full_history and span_days > 180
    tick = earliest.replace(day=1) if monthly_ticks else earliest
    if monthly_ticks and tick < earliest:
        tick = (tick.replace(day=28) + timedelta(days=4)).replace(day=1)
    while not monthly_ticks and tick.weekday() != 0:
        tick += timedelta(days=1)
    while tick <= end:
        x = x_for(tick)
        svg.append(
            f'<line class="g" x1="{x:.1f}" y1="{axis_y}" x2="{x:.1f}" y2="{height-12}" '
            'stroke-dasharray="3 4"/>'
        )
        svg.append(
            f'<text class="m" x="{x:.1f}" y="{axis_y-8}" text-anchor="middle">'
            f"{html.escape(date_label(tick, include_year))}</text>"
        )
        if monthly_ticks:
            tick = (tick.replace(day=28) + timedelta(days=4)).replace(day=1)
        else:
            tick += timedelta(days=14)

    for index, (repository, commits) in enumerate(zip(repositories, visible_commits)):
        top = axis_y + index * track_height
        center = top + center_offset
        if index:
            svg.append(
                f'<line class="g" x1="0" y1="{top}" x2="{width}" y2="{top}"/>'
            )

        if not full_history:
            svg.append(
                f'<text class="r" x="{label_width-10}" y="{center+4}" text-anchor="end">'
                f'{html.escape(repository["label"])}</text>'
            )
        if not commits:
            continue

        counts = Counter(parse_datetime(commit["date"]).date() for commit in commits)
        first_day = min(counts)
        last_day = max(counts)
        x_start = x_for(first_day)
        x_end = x_for(last_day)
        svg.append(
            f'<line class="a" x1="{x_start:.1f}" y1="{center}" x2="{x_end:.1f}" '
            f'y2="{center}" stroke-width="8" stroke-linecap="round" opacity=".08"/>'
        )
        svg.append(
            f'<line class="a" x1="{x_start:.1f}" y1="{center}" x2="{x_end:.1f}" '
            f'y2="{center}" stroke-width="3" stroke-linecap="round"/>'
        )

        for day, count in sorted(counts.items()):
            radius = min(5.5, 2.5 + (count - 1) * 0.45)
            label = f"{day.isoformat()}: {count} commit{'s' if count != 1 else ''}"
            svg.append(
                f'<circle class="a" cx="{x_for(day):.1f}" cy="{center}" r="{radius:.1f}" '
                f'aria-label="{html.escape(label, quote=True)}"/>'
            )

        count_label = f"{len(commits)} commits"
        count_width = len(count_label) * 6.5
        count_before = x_end + 10 + count_width > width - right_pad
        count_x = x_end - 10 if count_before else x_end + 10
        svg.append(
            f'<text class="m" x="{count_x:.1f}" y="{center+4}" '
            f'text-anchor="{"end" if count_before else "start"}">'
            f'{html.escape(count_label)}</text>'
        )

    repo_indexes = {repository["repo"]: i for i, repository in enumerate(repositories)}
    for milestone in milestones:
        day = date.fromisoformat(milestone["date"])
        if day < earliest or day > latest:
            continue
        track = repo_indexes[milestone["repo"]]
        center = axis_y + track * track_height + center_offset
        x = x_for(day)
        above = milestone["side"] == "above"
        call_y = center - 20 if above else center + 25
        lines = milestone["label"].splitlines()
        svg.append(
            f'<line x1="{x:.1f}" y1="{center-4 if above else center+4}" '
            f'x2="{x:.1f}" y2="{call_y:.1f}" stroke="{colors["accent"]}" '
            'stroke-width="1" stroke-dasharray="3 3"/>'
        )
        svg.append(
            f'<circle cx="{x:.1f}" cy="{center}" r="5" fill="{colors["background"]}" '
            f'stroke="{colors["accent"]}" stroke-width="1.5"/>'
        )
        for line_index, line in enumerate(lines):
            baseline = call_y - (len(lines) - line_index - 1) * 13 if above else call_y + 12 + line_index * 13
            svg.append(
                f'<text class="m" x="{x:.1f}" y="{baseline:.1f}" text-anchor="middle" '
                f'style="fill:{colors["accent"]}">{html.escape(line)}</text>'
            )

    axis_y_bottom = height - 12
    svg.append(
        f'<line class="g" x1="{label_width}" y1="{axis_y_bottom}" '
        f'x2="{width-right_pad}" y2="{axis_y_bottom}"/>'
    )
    for tick in (earliest, latest):
        x = x_for(tick)
        svg.append(
            f'<text class="m" x="{x:.1f}" y="{height-1}" text-anchor="middle">'
            f"{html.escape(date_label(tick, include_year))}</text>"
        )
    svg.append("</svg>")
    return "\n".join(svg) + "\n"


def write_outputs(data: dict[str, object]) -> None:
    DATA_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    LIGHT_SVG_PATH.write_text(build_svg(data, dark=False), encoding="utf-8")
    DARK_SVG_PATH.write_text(build_svg(data, dark=True), encoding="utf-8")
    PANORAMA_LIGHT_SVG_PATH.write_text(build_panorama_svg(data, dark=False), encoding="utf-8")
    PANORAMA_DARK_SVG_PATH.write_text(build_panorama_svg(data, dark=True), encoding="utf-8")


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    data = build_data(config)
    write_outputs(data)
    print(
        "Cronologia gerada: "
        f"{sum(len(repo['commits']) for repo in data['repositories'])} commits, "
        f"{len(data['milestones'])} marcos, último commit em {data['updated_at']}."
    )


if __name__ == "__main__":
    try:
        main()
    except (KeyError, TypeError, ValueError, RuntimeError) as error:
        print(f"Erro ao gerar cronologia: {error}", file=sys.stderr)
        raise SystemExit(1) from error
