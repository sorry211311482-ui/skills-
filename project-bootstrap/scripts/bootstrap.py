import argparse
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description="搭建项目文档骨架，保留已有文件。")
    parser.add_argument("directory", type=Path, help="目标项目根目录")
    parser.add_argument("--name", help="项目显示名，默认为目录名")
    args = parser.parse_args()

    root = args.directory.expanduser().resolve()
    name = args.name if args.name is not None else root.name
    if not name.strip() or name.splitlines() != [name]:
        parser.error("项目名须为非空单行文本")

    templates = Path(__file__).resolve().parents[1] / "assets" / "project"
    sources = sorted(templates.glob("*.md")) + sorted(templates.glob("docs/*.md"))
    sources.append(templates / ".gitignore")

    docs = root / "docs"
    if docs.is_symlink() or (docs.exists() and not docs.is_dir()):
        parser.error(f"docs 路径须为项目内的目录：{docs}")

    pending = []
    preserved = []
    for source in sources:
        relative_path = source.relative_to(templates)
        target = root / relative_path
        if target.is_file():
            preserved.append(relative_path)
        elif target.exists() or target.is_symlink():
            parser.error(f"骨架路径已被其他类型的文件占用：{target}")
        else:
            content = source.read_text(encoding="utf-8")
            pending.append((relative_path, content.replace("{{项目名}}", name)))

    docs.mkdir(parents=True, exist_ok=True)
    for relative_path, content in pending:
        target = root / relative_path
        try:
            with target.open("x", encoding="utf-8", newline="\n") as stream:
                stream.write(content)
        except FileExistsError:
            if not target.is_file():
                raise
            preserved.append(relative_path)
        else:
            print(f"创建 {relative_path}")

    for relative_path in sorted(preserved):
        print(f"保留 {relative_path}")


if __name__ == "__main__":
    main()
