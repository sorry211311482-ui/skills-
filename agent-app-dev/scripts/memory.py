#!/usr/bin/env python3
"""Initialize project skeleton and memory, check pending consolidations, or search memory files."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from search import search


MEMORY = "项目记忆"
STATE = "当前状态.md"
ERRORS = "错误图鉴.md"
LESSONS = "经验.md"
AGENTS = "AGENTS.md"
TEMPLATES = Path(__file__).resolve().parents[1] / "assets" / "project"
STATE_LIMIT = 60
DISTILL_BATCH = 5

AGENTS_START = "<!-- project-memory -->"
AGENTS_END = "<!-- /project-memory -->"
AGENTS_BLOCK = f"""{AGENTS_START}
## 项目开发与记忆

- 接手先读 [当前状态](项目记忆/当前状态.md) 和 [经验](项目记忆/经验.md) 的「必读规则」，再对照 [PRD](docs/PRD.md)、[技术规格](docs/spec.md) 与 `feature_list.json`。
- 行为变更先改 [spec.md](docs/spec.md)，先写评估再写实现；每次会话只做一个功能，验收通过后提交。
- 收尾整篇重写当前状态（≤60 行）；故障与评估失败记进 [错误图鉴](项目记忆/错误图鉴.md)，经验与回归用例由错误图鉴提炼。
{AGENTS_END}
"""

HEADING = re.compile(r"^##\s+(.+?)\s*$")
FIELD = re.compile(r"^\s*[-*]\s*(状态|提炼)\s*[:：]\s*(.*)$")
FENCE = re.compile(r"^\s*(```|~~~)")


def emit(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def regular_file(path: Path) -> bool:
    return not path.is_symlink() and path.is_file()


def has_memory(root: Path) -> bool:
    directory = root / MEMORY
    return not directory.is_symlink() and regular_file(directory / STATE)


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
            raise ValueError("当前目录未发现项目记忆。请指定已初始化的项目根目录。")
        return root
    root = path.expanduser().resolve(strict=True)
    if not has_memory(root):
        raise ValueError(f"项目尚未初始化记忆：{root}")
    return root


def ensure_agents_block(root: Path) -> str:
    """Append the project-memory section to AGENTS.md, creating the file if needed."""
    agents = root / AGENTS
    if agents.is_symlink() or (agents.exists() and not agents.is_file()):
        raise ValueError(f"AGENTS.md 须为常规文件：{agents}")
    if not agents.exists():
        agents.write_text(f"# {root.name}\n\n{AGENTS_BLOCK}", encoding="utf-8", newline="\n")
        return "created"
    text = agents.read_text(encoding="utf-8")
    if AGENTS_START in text:
        return "existing"
    separator = "" if text.endswith("\n\n") else ("\n" if text.endswith("\n") else "\n\n")
    with agents.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(separator + AGENTS_BLOCK)
    return "appended"


def initialize(path: Path, name: str | None) -> dict:
    root = path.expanduser().resolve(strict=True)
    if not root.is_dir():
        raise ValueError(f"项目根路径须为目录：{root}")
    if not (TEMPLATES / MEMORY / STATE).is_file():
        raise ValueError("技能包缺少项目模板。")
    name = name if name is not None else root.name
    if not name.strip() or name.splitlines() != [name]:
        raise ValueError("项目名须为非空单行文本")

    created, existing = [], []
    sources = sorted(p for p in TEMPLATES.rglob("*") if p.is_file() and p.name != ".DS_Store")
    for source in sources:
        relative = source.relative_to(TEMPLATES)
        destination = root / relative
        for parent in reversed(relative.parents[:-1]):
            folder = root / parent
            if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
                raise ValueError(f"模板路径须为项目内的目录：{folder}")
            folder.mkdir(exist_ok=True)
        content = source.read_text(encoding="utf-8").replace("{{项目名}}", name)
        try:
            with destination.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
        except FileExistsError:
            if not regular_file(destination):
                raise ValueError(f"模板路径已被其他类型的文件占用：{destination}") from None
            existing.append(str(relative))
        else:
            created.append(str(relative))
    return {
        "project_root": str(root),
        "created": created,
        "existing": existing,
        "agents_md": ensure_agents_block(root),
    }


def error_entries(path: Path) -> list[dict]:
    """Parse `## ` entries of 错误图鉴, ignoring fenced code blocks."""
    if not regular_file(path):
        return []
    entries, current, fenced = [], None, False
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        if match := HEADING.match(line):
            current = {"title": match[1], "line": number, "状态": "", "提炼": None}
            entries.append(current)
        elif current is not None and (match := FIELD.match(line)):
            current[match[1]] = match[2].strip()
    return entries


def pending_distill(entries: list[dict]) -> list[dict]:
    """Verified or fixed entries whose 提炼 field is missing or still 待提炼."""
    pending = []
    for entry in entries:
        status = entry["状态"]
        if "已失效" in status or not ("已验证" in status or "已修复" in status):
            continue
        mark = entry["提炼"]
        if mark is None or mark.startswith("待提炼"):
            pending.append({"title": entry["title"], "line": entry["line"]})
    return pending


def line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8", errors="replace").splitlines()) if regular_file(path) else 0


def context(root: Path) -> dict:
    memory = root / MEMORY
    state, errors, lessons = memory / STATE, memory / ERRORS, memory / LESSONS
    pending = pending_distill(error_entries(errors))
    state_lines = line_count(state)

    actions = []
    if len(pending) >= DISTILL_BATCH:
        actions.append(f"错误图鉴有 {len(pending)} 条待提炼（达到 {DISTILL_BATCH} 条），开始本次任务前先提炼经验与回归用例。")
    if state_lines > STATE_LIMIT:
        actions.append(f"当前状态有 {state_lines} 行（上限 {STATE_LIMIT}），需要复盘并重写。")

    agents = root / AGENTS
    spec = root / "docs" / "spec.md"
    prd = root / "docs" / "PRD.md"
    features = root / "feature_list.json"
    return {
        "project_root": str(root),
        "agents": str(agents) if regular_file(agents) else None,
        "prd": str(prd) if regular_file(prd) else None,
        "spec": str(spec) if regular_file(spec) else None,
        "features": str(features) if regular_file(features) else None,
        "state": str(state),
        "lessons": str(lessons) if regular_file(lessons) else None,
        "errors": str(errors) if regular_file(errors) else None,
        "state_lines": state_lines,
        "pending_distill": pending,
        "actions": actions,
    }


def hook_context() -> None:
    payload = json.load(sys.stdin)
    cwd = payload.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        return
    root = find_project(Path(cwd))
    if root is None:
        return
    info = context(root)
    message = (
        "当前工作区已启用项目记忆。首次处理该项目时，读取 state 和 lessons 中的「必读规则」，"
        "并对照 prd、spec 与 features 开展工作。"
    )
    if info["actions"]:
        message += "待处理：" + " ".join(info["actions"])
    keys = ("project_root", "agents", "prd", "spec", "features", "state", "lessons", "errors")
    message += " 文件入口 " + json.dumps({key: info[key] for key in keys}, ensure_ascii=False)
    emit({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": message}})


def shared_directory() -> Path:
    override = os.environ.get("PROJECT_MEMORY_SHARED_DIR")
    codex_home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    directory = Path(override) if override else codex_home / "project-memory" / "shared"
    return directory.expanduser().absolute()


def parse_args() -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="Create missing project skeleton and memory files")
    init.add_argument("--project", required=True, type=Path)
    init.add_argument("--name", help="Project display name, defaults to the directory name")
    load = commands.add_parser("context", help="Locate project memory and report pending consolidation")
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
            emit(initialize(args.project, args.name))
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
        parser.exit(1, f"agent-app-dev: {error}\n")


if __name__ == "__main__":
    main()
