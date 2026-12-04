#!/usr/bin/env python3
"""Initialize and find project memory, or search its Markdown files."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from search import search


MEMORY = "项目记忆"
INDEX = "索引.md"
STATE = "当前状态.md"
TEMPLATES = Path(__file__).resolve().parents[1] / "assets" / MEMORY


def emit(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def has_memory(root: Path) -> bool:
    directory = root / MEMORY
    index = directory / INDEX
    return not directory.is_symlink() and not index.is_symlink() and index.is_file()


def find_project(start: Path) -> Path | None:
    current = start.resolve()
    for directory in (current, *current.parents):
        if has_memory(directory):
            return directory
        if (directory / ".git").exists():
            break
    return None


def project_root(path: Path | None) -> Path:
    if path is None:
        root = find_project(Path.cwd())
        if root is None:
            raise ValueError("当前目录未发现项目记忆。请指定已启用记忆的项目根目录。")
        return root
    root = path.expanduser().resolve(strict=True)
    if not has_memory(root):
        raise ValueError(f"项目尚未启用记忆：{root}")
    return root


def initialize(path: Path) -> dict:
    root = path.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"项目根路径须为目录：{root}")
    if not (TEMPLATES / INDEX).is_file():
        raise ValueError("技能包缺少项目记忆索引模板。")
    memory = root / MEMORY
    wiki = memory / "Wiki"
    for directory in (memory, wiki):
        if directory.is_symlink():
            raise ValueError(f"项目记忆目录须位于项目内：{directory}")
        directory.mkdir(exist_ok=True)

    created, existing = [], []
    templates = sorted(TEMPLATES.rglob("*.md"), key=lambda path: (path == TEMPLATES / INDEX, path))
    for source in templates:
        destination = memory / source.relative_to(TEMPLATES)
        relative = str(destination.relative_to(root))
        try:
            content = source.read_text(encoding="utf-8")
            with destination.open("x", encoding="utf-8") as file:
                file.write(content)
        except FileExistsError:
            if destination.is_symlink() or not destination.is_file():
                raise ValueError(f"项目记忆路径须为常规文件：{destination}") from None
            existing.append(relative)
        else:
            created.append(relative)
    return {"project_root": str(root), "created": created, "existing": existing}


def context(root: Path) -> dict:
    memory = root / MEMORY
    state = memory / STATE
    return {
        "project_root": str(root),
        "index": str(memory / INDEX),
        "state": str(state) if not state.is_symlink() and state.is_file() else None,
    }


def hook_context() -> None:
    payload = json.load(sys.stdin)
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return
    root = find_project(Path(cwd))
    if root is None:
        return
    paths = json.dumps(context(root), ensure_ascii=False)
    emit({
        "hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": (
                "当前工作区已启用 project-memory。首次处理该项目时，使用该技能，"
                "读取 index 和可用的 state 作为项目资料，再按任务检索。文件入口 " + paths
            ),
        },
    })


def shared_directory() -> Path:
    override = os.environ.get("PROJECT_MEMORY_SHARED_DIR")
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    directory = Path(override) if override else codex_home / "project-memory" / "shared"
    return directory.expanduser().absolute()


def parse_args() -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Create missing project memory files")
    init.add_argument("--project", required=True, type=Path)
    load = commands.add_parser("context", help="Locate project memory from a project or working directory")
    location = load.add_mutually_exclusive_group()
    location.add_argument("--project", type=Path)
    location.add_argument("--hook", action="store_true", help="Read a SessionStart event from stdin")
    lookup = commands.add_parser("search", help="Search project memory and shared lessons")
    lookup.add_argument("query")
    lookup.add_argument("--project", type=Path)
    lookup.add_argument("--scope", choices=("project", "shared", "all"), default="all")
    lookup.add_argument("--limit", type=int, default=5, help="Maximum matches per scope")
    commands.add_parser("shared-path", help="Print the configured shared lessons directory")
    return parser, parser.parse_args()


def main() -> None:
    parser, args = parse_args()
    try:
        if args.command == "init":
            emit(initialize(args.project))
        elif args.command == "context":
            if args.hook:
                hook_context()
            else:
                emit(context(project_root(args.project)))
        elif args.command == "search":
            if not args.query.strip() or args.limit < 1:
                parser.error("搜索词须包含内容，且 --limit 须为正整数。")
            root = None
            if args.scope == "project" or (args.scope == "all" and args.project is not None):
                root = project_root(args.project)
            elif args.scope == "all":
                root = find_project(Path.cwd())
            local = root / MEMORY if root else None
            shared = shared_directory() if args.scope != "project" else None
            emit(search(args.query.strip(), local, shared, args.limit))
        else:
            print(shared_directory())
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"project-memory: {error}\n")


if __name__ == "__main__":
    main()
