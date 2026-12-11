"""Offline publication and non-destructive installation checks."""
import ast
import hashlib
import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


SKILL_NAMES = {
    "antigravity-operations",
    "chrome-form-filling",
    "cnki-live-session-pdf-downloader",
    "codex-handoff",
    "endnote-citation-audit",
    "linux-browser-desktop",
    "linux-codex-setup",
    "linux-workstation-setup",
    "literature-fulltext-fetcher",
    "manuscript-revision-diff",
    "markdown-report-to-word",
    "nature-downloader",
    "researchwiki-steward",
    "sciencedirect-live-session-fetcher",
    "slurm-case-workflow",
    "t3-code-environment-setup",
    "tailscale-remote-access",
    "web-access",
    "word-native-edit",
    "word-to-markdown-academic",
    "xuqh-engineering-paper-writing",
}


class PublicationTests(unittest.TestCase):
    def check_relative_links(self, entry, *allowed_roots):
        text = entry.read_text(encoding="utf-8-sig")
        body = re.sub(r"(?ms)^(`{3,}|~{3,}).*?^\1[^\n]*", "", text)
        for target in re.findall(r"\]\(([^)]+)\)", body):
            parsed = urlsplit(target)
            if parsed.scheme or parsed.netloc or not parsed.path:
                continue
            path = (entry.parent / unquote(parsed.path)).resolve()
            self.assertTrue(
                any(path.is_relative_to(base) for base in allowed_roots),
                f"Link outside scope: {entry.relative_to(ROOT)} -> {target}",
            )
            self.assertTrue(path.exists(), f"Broken link: {entry.relative_to(ROOT)} -> {target}")

    def test_runtime_inventory_and_links(self):
        skills = ROOT / "skills"
        self.assertEqual({path.name for path in skills.iterdir()}, SKILL_NAMES)
        readme = ROOT / "README.md"
        targets = re.findall(r"\]\(skills/([^/]+)/SKILL\.md\)", readme.read_text(encoding="utf-8"))
        self.assertCountEqual(targets, SKILL_NAMES)
        self.check_relative_links(readme, ROOT)
        data = json.loads((ROOT / "DEPENDENCIES.json").read_text(encoding="utf-8"))
        integrations = data["optional_skill_integrations"]
        for name in sorted(SKILL_NAMES):
            skill = skills / name
            entry = skill / "SKILL.md"
            with self.subTest(skill=name):
                text = entry.read_text(encoding="utf-8-sig")
                match = re.match(r"\A---\n(.*?)\n---\n", text, re.S)
                self.assertIsNotNone(match, f"Missing frontmatter: {entry.relative_to(ROOT)}")
                self.assertEqual(re.findall(r"(?m)^name: (\S+)[ \t]*$", match[1]), [name])
                description = re.findall(r"(?m)^description:[ \t]+(\S[^\n]*)", match[1])
                self.assertEqual(len(description), 1)
                self.assertLessEqual(len(description[0]), 1024)
                siblings = (skills / sibling for sibling in integrations.get(name, []))
                self.check_relative_links(entry, skill, *siblings)

    def test_no_profiles_secrets_backups_or_personal_paths(self):
        private_path = re.compile(
            r"(?:[A-Z]:[\\/]+Users[\\/]+|/(?:Users|home)/)"
            r"(?!u(?:[\\/]|$)|Name[\\/]|User Name[\\/]|U N[\\/])"
            r"[a-zA-Z0-9._-]+[\\/]", re.I
        )
        secrets = re.compile(
            r"(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|"
            r"sk-[A-Za-z0-9_-]{30,}|AIza[A-Za-z0-9_-]{35}|"
            r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----)"
        )
        for path in (ROOT / "skills").rglob("*"):
            self.assertNotIn(path.name, {"runtime", "credentials.json", "school.json", ".env", "config.env"})
            self.assertNotIn(".bak", path.name)
            self.assertNotIn(".before-", path.name)
            if not path.is_file():
                continue
            try:
                text = path.read_text(encoding="utf-8-sig")
            except UnicodeDecodeError:
                continue
            self.assertIsNone(private_path.search(text), f"Personal path: {path.relative_to(ROOT)}")
            self.assertIsNone(secrets.search(text), f"Potential secret: {path.relative_to(ROOT)}")

    def test_archives_match_current_skill_sources_and_checksums(self):
        package_dir = ROOT / "packages"
        data = json.loads((ROOT / "DEPENDENCIES.json").read_text(encoding="utf-8"))
        filenames = {
            name: f"{name}-v{data['bundle_version']}.zip" for name in SKILL_NAMES
        }
        self.assertEqual({path.name for path in package_dir.glob("*.zip")}, set(filenames.values()))
        checksums = (package_dir / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines()
        self.assertCountEqual(checksums, [
            f"{hashlib.sha256((package_dir / filename).read_bytes()).hexdigest()}  {filename}"
            for filename in filenames.values()
        ])
        for name, filename in sorted(filenames.items()):
            skill = ROOT / "skills" / name
            sources = {
                f"{name}/{path.relative_to(skill).as_posix()}": path
                for path in skill.rglob("*")
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc"
            }
            sources.setdefault(f"{name}/LICENSE", ROOT / "LICENSE")
            if name in {"nature-downloader", "web-access"}:
                sources.setdefault(f"{name}/THIRD_PARTY_NOTICES.md", ROOT / "THIRD_PARTY_NOTICES.md")
            with self.subTest(archive=filename), ZipFile(package_dir / filename) as archive:
                self.assertIsNone(archive.testzip())
                self.assertCountEqual(archive.namelist(), sources.keys())
                for member, source in sources.items():
                    expected = source.read_bytes()
                    try:
                        expected.decode("utf-8")
                    except UnicodeDecodeError:
                        pass
                    else:
                        expected = expected.replace(b"\r\n", b"\n")
                    self.assertEqual(archive.read(member), expected, member)

    def test_python_syntax(self):
        for path in ROOT.rglob("*.py"):
            if not {".git", ".codex_deps"}.intersection(path.parts):
                ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))

    def test_install_adds_dependencies_and_preserves_existing(self):
        with tempfile.TemporaryDirectory(prefix="student-skills-install-") as temp:
            destination = Path(temp) / "skills"
            args = [sys.executable, str(ROOT / "install.py"), "--destination", str(destination), "--no-default-scan", "--only", "nature-downloader"]
            dry = subprocess.run(args + ["--dry-run"], capture_output=True, encoding="utf-8")
            self.assertEqual(dry.returncode, 0, dry.stderr)
            self.assertFalse(destination.exists())
            first = subprocess.run(args, capture_output=True, encoding="utf-8")
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertTrue((destination / "web-access" / "SKILL.md").is_file())
            marker = destination / "nature-downloader" / "local-user-note.txt"
            marker.write_text("keep", encoding="utf-8")
            second = subprocess.run(args, capture_output=True, encoding="utf-8")
            self.assertNotEqual(second.returncode, 0)
            self.assertEqual(marker.read_text(), "keep")

    def test_install_all_skills_into_an_isolated_directory(self):
        with tempfile.TemporaryDirectory(prefix="student-skills-all-") as temp:
            destination = Path(temp) / "skills"
            result = subprocess.run(
                [sys.executable, str(ROOT / "install.py"), "--destination", str(destination), "--no-default-scan"],
                capture_output=True,
                encoding="utf-8",
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual({path.parent.name for path in destination.glob("*/SKILL.md")}, SKILL_NAMES)

    def test_snapshot_preserves_zero_missing_and_order(self):
        script = ROOT / "skills/chrome-form-filling/scripts/verify_snapshot.py"
        spec = importlib.util.spec_from_file_location("snapshot", script)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        expected = [{"key": "a", "fields": {"metric": 0}}, {"key": "b", "fields": {"metric": None}}]
        changed = [{"key": "b", "fields": {"metric": ""}}, {"key": "a", "fields": {"metric": 0}}]
        differences = module.compare(expected, changed)
        self.assertTrue(any(d["problem"] == "order" for d in differences))
        self.assertTrue(any(d["problem"] == "value" for d in differences))

    def test_dependencies_are_auditable(self):
        data = json.loads((ROOT / "DEPENDENCIES.json").read_text(encoding="utf-8"))
        self.assertEqual(data["bundled_dependencies"]["nature-downloader"], ["web-access"])
        delegates = data["optional_skill_integrations"]["literature-fulltext-fetcher"]
        manifest = (ROOT / "skills/literature-fulltext-fetcher/manifest.yaml").read_text(encoding="utf-8")
        self.assertCountEqual(delegates, [
            name for name in re.findall(r"(?m)^    delegate_skill: ([a-z-]+)$", manifest)
            if name != "null"
        ])
        self.assertTrue(set(delegates) <= SKILL_NAMES)
        self.assertRegex(data["upstreams"]["web-access"]["commit"], r"^[0-9a-f]{40}$")
        self.assertIn("baihe26", (ROOT / "skills/nature-downloader/LICENSE").read_text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
