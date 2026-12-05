"""Build deterministic skill ZIPs from the public source tree."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PACKAGES = ROOT / "packages"


def archive_bytes(path: Path) -> bytes:
    data = path.read_bytes()
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    return data.replace(b"\r\n", b"\n")


def build_skill(skill: Path, bundle_version: str) -> Path:
    files = {}
    for path in skill.rglob("*"):
        if path.is_symlink() or getattr(path, "is_junction", lambda: False)():
            raise ValueError(f"Unexpected link in skill: {path.relative_to(ROOT)}")
        if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        files[path.relative_to(skill).as_posix()] = path
    files.setdefault("LICENSE", ROOT / "LICENSE")
    if skill.name in {"nature-downloader", "web-access"}:
        files.setdefault("THIRD_PARTY_NOTICES.md", ROOT / "THIRD_PARTY_NOTICES.md")

    legacy_package = skill.name == "linux-codex-setup"
    version = "0.1.0" if legacy_package else bundle_version
    target = PACKAGES / f"{skill.name}-v{version}.zip"
    # Preserve the existing release checksum when the Linux package payload is unchanged.
    stamp = (2026, 11, 1, 0, 0, 0) if legacy_package else (1980, 1, 1, 0, 0, 0)
    payload = BytesIO()
    with ZipFile(payload, "w") as archive:
        for name in sorted(files, key=str.casefold):
            info = ZipInfo(f"{skill.name}/{name}", stamp)
            info.create_system = 0 if legacy_package else 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, archive_bytes(files[name]), compress_type=ZIP_DEFLATED)
    contents = payload.getvalue()
    if not target.is_file() or target.read_bytes() != contents:
        target.write_bytes(contents)
    return target


def main() -> None:
    data = json.loads((ROOT / "DEPENDENCIES.json").read_text(encoding="utf-8"))
    skills = sorted((ROOT / "skills").glob("*/SKILL.md"))
    archives = sorted(build_skill(entry.parent, data["bundle_version"]) for entry in skills)
    checksums = [f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in archives]
    (PACKAGES / "SHA256SUMS.txt").write_text("".join(checksums), encoding="utf-8", newline="\n")
    print(f"Built {len(archives)} skill archives and their SHA-256 manifest.")


if __name__ == "__main__":
    main()
