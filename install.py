"""Install selected skills after checking for duplicate names and paths."""
from __future__ import annotations

import argparse
from collections.abc import Iterator
from pathlib import Path
import re
import shutil
import stat
import sys

ROOT = Path(__file__).resolve().parent
DEPENDENCIES = {"nature-downloader": ["web-access"], "researchwiki-steward": ["word-to-markdown-academic"]}
IGNORE_COPY = shutil.ignore_patterns("__pycache__", "*.pyc", ".git", "runtime", "node_modules", "config.env")
NAME_KEY = re.compile(r"""^(?:name|'name'|"name")[ \t]*:[ \t]*(.*)$""")
NAME_VALUE = re.compile(
    r"""(?:"([\w.-]+)"|'([\w.-]+)'|([\w.-]+))(?:[ \t]+#.*)?[ \t]*$"""
)


def planned_skills(selected: list[str] | None) -> list[str]:
    available = {p.name for p in (ROOT / "skills").iterdir() if (p / "SKILL.md").is_file()}
    requested = list(selected) if selected else sorted(available)
    missing = set(requested) - available
    if missing:
        raise ValueError("Unknown skills: " + ", ".join(sorted(missing)))
    result = []
    for name in requested:
        if name not in result:
            result.append(name)
        for dependency in DEPENDENCIES.get(name, []):
            if dependency not in result:
                result.append(dependency)
    return result


def skill_name(entry: Path) -> str | None:
    """Read the top-level name scalar in SKILL.md's YAML frontmatter."""
    with entry.open(encoding="utf-8-sig", errors="replace") as stream:
        if stream.readline().rstrip() != "---":
            return None
        name = None
        for line in stream:
            line = line.rstrip("\r\n")
            if line.rstrip() in {"---", "..."}:
                return name
            key = NAME_KEY.fullmatch(line)
            if key:
                value = NAME_VALUE.fullmatch(key[1])
                if name is not None or value is None:
                    return None
                name = next(group for group in value.groups() if group is not None)
    return None


def installed_skill_dirs(directory: Path, ancestors: frozenset[Path] = frozenset()) -> Iterator[Path]:
    if not directory.exists():
        return
    resolved = directory.resolve()
    if resolved in ancestors:
        return
    for child in sorted(directory.iterdir()):
        if child.name.startswith(".") or not child.is_dir():
            continue
        if (child / "SKILL.md").is_file():
            yield child
        else:
            # A linked grouping directory may point back to an ancestor.
            yield from installed_skill_dirs(child, ancestors | {resolved})


def is_link(path: Path) -> bool:
    if path.is_symlink():
        return True
    if sys.platform == "win32" and path.exists():
        return path.lstat().st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    return False


def check_plan(
    plan: list[tuple[Path, Path]],
    roots: list[Path],
    force: bool,
) -> set[Path]:
    declared = []
    for source, _ in plan:
        name = skill_name(source / "SKILL.md")
        if name is None:
            raise ValueError(f"Missing or invalid frontmatter name in {source / 'SKILL.md'}")
        declared.append(name)

    installed: dict[str, set[Path]] = {}
    for root in dict.fromkeys(roots):
        for directory in installed_skill_dirs(root):
            name = skill_name(directory / "SKILL.md")
            if name is not None:
                installed.setdefault(name, set()).add(directory)

    updates = set()
    conflicts = []
    scheduled: dict[str, Path] = {}
    for (source, target), name in zip(plan, declared):
        existing_paths = installed.get(name, set())
        linked = is_link(target)
        if target.exists() or linked:
            target_skill = target / "SKILL.md"
            target_name = skill_name(target_skill) if target.is_dir() and target_skill.is_file() else None
            if force and target.is_dir() and not linked and target_name in {None, name}:
                updates.add(target)
            else:
                existing_paths = existing_paths | {target}

        for existing in sorted(existing_paths):
            if existing == target and target in updates:
                continue
            conflicts.append(f"{name}：已有路径 {existing}，待安装路径 {target}")

        if name in scheduled:
            conflicts.append(f"{name}：两个待安装路径 {scheduled[name]} 和 {target}")
        scheduled[name] = target

        if target in updates:
            for entry in source.rglob("*"):
                relative = entry.relative_to(source)
                if IGNORE_COPY(source, relative.parts):
                    continue
                current = target / relative
                if is_link(current) or (current.exists() and current.is_dir() != entry.is_dir()):
                    conflicts.append(f"{name}：已有路径 {current} 无法安全更新，待安装路径 {target}")

    if conflicts:
        raise FileExistsError(
            "技能安装冲突，整批未安装。请保留已有副本，或先移除冲突副本后重试。--force 仅允许原路径更新。\n"
            + "\n".join(conflicts)
        )
    return updates


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", choices=["codex", "claude"], default="codex")
    parser.add_argument("--destination", "--target", type=Path, help="Explicit skills directory")
    parser.add_argument("--only", nargs="+", metavar="SKILL")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force", action="store_true", help="Update an existing skill at the same path")
    parser.add_argument("--scan-root", action="append", type=Path, default=[], help="Additional skills discovery directory")
    parser.add_argument("--no-default-scan", action="store_true", help="Skip Codex home discovery directories")
    args = parser.parse_args()

    try:
        destination = (args.destination or Path.home() / (".agents" if args.agent == "codex" else ".claude") / "skills").expanduser().resolve()
        roots = [destination]
        if args.agent == "codex" and not args.no_default_scan:
            roots.extend(Path.home() / directory / "skills" for directory in (".codex", ".agents"))
        roots.extend(root.expanduser() for root in args.scan_root)
        plan = [(ROOT / "skills" / name, destination / name) for name in planned_skills(args.only)]
        updates = check_plan(plan, [root.resolve() for root in roots], args.force)
        for source, target in plan:
            print(f"{source.name} -> {target}")
        if args.dry_run:
            print("Dry run: no files changed.")
            return 0
        destination.mkdir(parents=True, exist_ok=True)
        for source, target in plan:
            shutil.copytree(source, target, ignore=IGNORE_COPY, dirs_exist_ok=target in updates)
        print(f"Installed {len(plan)} skills. Reload your agent's skills list.")
        return 0
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
