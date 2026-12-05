"""Offline regression checks for installer discovery and duplicate detection."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = "sciencedirect-live-session-fetcher"


class InstallerDedupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="installer-dedup-")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.destination = self.home / ".agents" / "skills"
        self.codex_root = self.home / ".codex" / "skills"
        self.target = self.destination / SKILL
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            PYTHONIOENCODING="utf-8",
        )
        # Windows falls back to HOMEDRIVE/HOMEPATH if USERPROFILE is absent.
        self.env.pop("HOMEDRIVE", None)
        self.env.pop("HOMEPATH", None)

    def install(self, *options, selected=(SKILL,), project=ROOT):
        return subprocess.run(
            [sys.executable, str(project / "install.py"), "--only", *selected, *options],
            cwd=self.home,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            check=False,
        )

    def write_skill(self, directory, name=SKILL):
        directory.mkdir(parents=True)
        entry = directory / "SKILL.md"
        entry.write_text(
            f'---\nname: "{name}" # installed skill\n'
            "description: |\n  name: documentation-example\n---\n\nLocal copy.\n",
            encoding="utf-8-sig",
        )
        return entry

    def assert_conflict(self, result, existing, target):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        for value in (SKILL, str(existing), str(target)):
            self.assertIn(value, result.stderr)

    def test_fresh_install(self):
        dry = self.install("--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertFalse(self.destination.exists())
        result = self.install()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (self.target / "SKILL.md").read_bytes(),
            (ROOT / "skills" / SKILL / "SKILL.md").read_bytes(),
        )

    def test_same_name_different_directory_blocks_entire_batch(self):
        existing = self.destination / "codex-skill"
        entry = self.write_skill(existing)
        original = entry.read_bytes()
        for options in ((), ("--force",), ("--dry-run",), ("--force", "--dry-run")):
            with self.subTest(options=options):
                result = self.install(*options, selected=("nature-downloader", SKILL))
                self.assert_conflict(result, existing, self.target)
                for name in (SKILL, "nature-downloader", "web-access"):
                    self.assertFalse((self.destination / name).exists())
                self.assertEqual(entry.read_bytes(), original)

    def test_same_name_in_other_home_root(self):
        existing = self.codex_root / "foo"
        self.write_skill(existing)
        for options in ((), ("--force",), ("--dry-run",)):
            with self.subTest(options=options):
                self.assert_conflict(self.install(*options), existing, self.target)
                self.assertFalse(self.destination.exists())

    def test_explicit_codex_destination_scans_agents_root(self):
        self.write_skill(self.target)
        new_target = self.codex_root / SKILL
        result = self.install("--destination", str(self.codex_root), "--dry-run")
        self.assert_conflict(result, self.target, new_target)
        self.assertFalse(self.codex_root.exists())

    def test_same_path_update_requires_force(self):
        entry = self.write_skill(self.target)
        original = entry.read_bytes()
        local_note = self.target / "local-user-note.txt"
        local_note.write_text("keep", encoding="utf-8")
        self.assert_conflict(self.install(), self.target, self.target)
        self.assertEqual(entry.read_bytes(), original)

        dry = self.install("--force", "--dry-run")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(entry.read_bytes(), original)
        updated = self.install("--force")
        self.assertEqual(updated.returncode, 0, updated.stderr)
        self.assertEqual(entry.read_bytes(), (ROOT / "skills" / SKILL / "SKILL.md").read_bytes())
        self.assertEqual(local_note.read_text(encoding="utf-8"), "keep")

    def test_force_update_still_checks_other_roots(self):
        entry = self.write_skill(self.target)
        original = entry.read_bytes()
        existing = self.codex_root / "foo"
        self.write_skill(existing)
        self.assert_conflict(self.install("--force"), existing, self.target)
        self.assertEqual(entry.read_bytes(), original)

    def test_path_collision_without_matching_name(self):
        self.write_skill(self.target, name="another-skill")
        self.assert_conflict(self.install("--dry-run"), self.target, self.target)

    def test_source_declared_name_is_checked(self):
        project = self.home / "project"
        self.write_skill(project / "skills" / "renamed-source")
        shutil.copyfile(ROOT / "install.py", project / "install.py")
        existing = self.destination / "codex-skill"
        self.write_skill(existing)
        result = self.install(selected=("renamed-source",), project=project)
        target = self.destination / "renamed-source"
        self.assert_conflict(result, existing, target)
        self.assertFalse(target.exists())

    def test_discovery_root_override(self):
        self.write_skill(self.codex_root / "ignored")
        extra_root = self.home / "extra"
        existing = extra_root / "group" / "renamed"
        self.write_skill(existing)
        target_root = self.home / "target"
        options = ("--target", str(target_root), "--no-default-scan")
        result = self.install(*options, "--scan-root", str(extra_root))
        self.assert_conflict(result, existing, target_root / SKILL)
        self.assertNotIn(str(self.codex_root / "ignored"), result.stderr)
        self.assertFalse(target_root.exists())

        result = self.install(*options)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((target_root / SKILL / "SKILL.md").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
