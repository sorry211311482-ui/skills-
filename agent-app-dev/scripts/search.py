"""Search Markdown entries inside the current project and the shared experience library."""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path


HEADING = re.compile(r"^ {0,3}#{1,6}\s+(.+?)(?:\s+#+)?\s*$")
STATUS = re.compile(r"^\s*(?:[-*+]\s+)?(?:\*\*)?状态(?:\*\*)?\s*[：:]\s*(?:\*\*)?(.+?)\s*$")


def _matching_files(directory: Path, terms: tuple[str, ...]) -> set[Path] | None:
    command = [
        "rg", "--no-config", "--hidden", "--no-ignore", "--iglob", "*.md",
        "--glob", "!.git", "--files-with-matches", "--null", "--fixed-strings", "--ignore-case",
    ]
    for term in terms:
        command.extend(("-e", term))
    try:
        result = subprocess.run([*command, "--", "."], cwd=directory, capture_output=True)
    except FileNotFoundError:
        return None
    if result.returncode not in (0, 1):
        message = result.stderr.decode(errors="replace").strip()
        raise OSError(f"搜索 {directory} 时 ripgrep 返回 {result.returncode}：{message}")
    return {Path(os.fsdecode(path)) for path in result.stdout.split(b"\0") if path}


def _candidate_paths(directory: Path, terms: tuple[str, ...]):
    content_matches = _matching_files(directory, terms)
    for folder, subfolders, names in os.walk(directory):
        if ".git" in subfolders:
            subfolders.remove(".git")
        for name in names:
            path = Path(folder) / name
            if path.suffix.lower() != ".md" or path.is_symlink() or not path.is_file():
                continue
            if (
                content_matches is None
                or path.relative_to(directory) in content_matches
                or any(term in path.stem.casefold() for term in terms)
            ):
                yield path


def _file_hits(path: Path, scope: str, query: str, terms: tuple[str, ...]):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return

    headings = [(index, match[1]) for index, line in enumerate(lines) if (match := HEADING.match(line))]
    if not headings or headings[0][0] != 0:
        headings.insert(0, (0, path.stem))
    ends = [index for index, _ in headings[1:]] + [len(lines)]
    for section, ((start, title), end) in enumerate(zip(headings, ends)):
        block = lines[start:end]
        folded_lines = [line.casefold() for line in block]
        filename = path.stem.casefold() if section == 0 else ""
        content = "\n".join([filename, *folded_lines])
        exact = query in content
        if not exact and not all(term in content for term in terms):
            continue

        needles = (query,) if exact else terms
        offset = next(
            (index for index, line in enumerate(folded_lines) if any(needle in line for needle in needles)),
            0,
        )
        excerpt = block[offset].strip() or title
        status = next((match[1].strip().strip("*`") for line in block if (match := STATUS.match(line))), None)
        title_match = query in title.casefold() or query in filename
        yield (not exact, not title_match), {
            "scope": scope,
            "path": str(path),
            "line": start + offset + 1,
            "title": title,
            "excerpt": excerpt if len(excerpt) <= 240 else excerpt[:239] + "…",
            "status": status,
        }


def search(query: str, project_dir: Path | None, shared_dir: Path | None, limit: int) -> list[dict]:
    """Return up to limit hits per scope, with project hits before shared hits."""
    query = query.strip().casefold()
    if not query or limit < 1:
        raise ValueError("请输入搜索词，并将每个范围的结果上限设为正整数。")
    terms = tuple(dict.fromkeys(query.split()))

    hits = []
    for scope, directory in (("project", project_dir), ("shared", shared_dir)):
        if directory is None or directory.is_symlink() or not directory.is_dir():
            continue
        matches = [
            result
            for path in _candidate_paths(directory.absolute(), terms)
            for result in _file_hits(path, scope, query, terms)
        ]
        matches.sort(key=lambda item: (item[0], item[1]["path"], item[1]["line"]))
        hits.extend(hit for _, hit in matches[:limit])
    return hits
