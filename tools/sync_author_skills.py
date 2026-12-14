"""Build the independent editor package and install only known skill files."""
import argparse
import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WRITE = "author-scientific-write"
EDIT = "author-scientific-edit"
CHECK = "ai-text-check"
ENTRY = ("SKILL.md", "agents/openai.yaml")
SHARED = (
    "references/author-rules.md", "references/formatting.md", "references/validation.md",
    "references/author-profile.md", "references/discourse-traits.md", "references/terminology.md",
    "references/author-lexicon.md", "references/article-lexicon.md", "references/article-sources.md",
    "scripts/analyze_style.py", "scripts/style_check.py",
)
PACKAGES = {
    WRITE: ENTRY + SHARED,
    EDIT: ENTRY + SHARED,
    CHECK: ENTRY + ("references/signs.md", "references/source.md"),
}


def differs(source, target):
    # A Git checkout may have LF or CRLF depending on the machine.
    return not target.is_file() or source.read_text(encoding="utf-8") != target.read_text(encoding="utf-8")


def copy_file(source, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    path = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as tmp:
            path = Path(tmp.name)
            tmp.write(source.read_bytes())
        os.replace(path, target)
    finally:
        if path is not None:
            path.unlink(missing_ok=True)


def sync(root, update=False):
    for name in SHARED:
        source, target = root / WRITE / name, root / EDIT / name
        if not source.is_file():
            raise SystemExit(f"Нет общего исходника {source}")
        if differs(source, target):
            if not update:
                raise SystemExit(f"Расхождение {target}. Сверьте изменения и запустите --sync.")
            copy_file(source, target)
            print(f"Обновлен {EDIT}/{name}")


def install(root, destination, selected):
    destination = destination.resolve()
    if destination == root or root in destination.parents:
        raise SystemExit("Для установки укажите папку скиллов вне репозитория.")
    for skill in selected:
        count = 0
        for name in PACKAGES[skill]:
            source = root / skill / name
            target = destination / skill / name
            if target.resolve() != target:
                raise SystemExit(f"Неожиданная ссылка в пути установки {target}")
            if differs(source, target):
                copy_file(source, target)
                count += 1
        print(f"{skill}: обновлено файлов {count}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="проверить совпадение (по умолчанию)")
    mode.add_argument("--sync", action="store_true", help="обновить общие файлы в пакете редактора")
    mode.add_argument("--install", type=Path, metavar="DIR", help="установить пакеты в DIR")
    parser.add_argument("--skill", choices=PACKAGES, action="append", help="ограничить установку")
    args = parser.parse_args()
    if args.skill and not args.install:
        parser.error("--skill применяется с --install")
    sync(ROOT, args.sync)
    if args.install:
        install(ROOT, args.install, args.skill or PACKAGES)
    else:
        print(f"Общие файлы совпадают ({len(SHARED)}).")


if __name__ == "__main__":
    main()
