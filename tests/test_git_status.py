"""Only local temporary repositories. No Git executable or server required."""

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pygit2

from dashboard.git_status import read_git


class GitStatusTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "Project café"
        self.repo = pygit2.init_repository(self.project, initial_head="main")
        self.addCleanup(self.repo.free)
        self.author = pygit2.Signature("Example", "example@example.org", 1700000000, 0)

    def commit(self, text="Hello\n\nBody"):
        self.write("tracked", text)
        self.repo.index.add("tracked")
        self.repo.index.write()
        parents = [] if self.repo.head_is_unborn else [self.repo.head.target]
        return self.repo.create_commit(
            "HEAD",
            self.author,
            self.author,
            text,
            self.repo.index.write_tree(),
            parents,
        )

    def write(self, name, data):
        (self.project / name).write_text(data, encoding="utf-8")

    def test_worker_passes_only_github_slug(self):
        self.repo.remotes.create("origin", "git@github.com:Example/Studio.git")
        self.assertEqual(read_git(self.project).github, "example/studio")

    def test_missing_and_empty(self):
        self.assertEqual(read_git(self.root).state, "none")
        self.assertEqual(read_git(self.project / ".git").state, "none")
        status = read_git(self.project)
        self.assertEqual((status.state, status.branch, status.commit), ("clean", "main", ""))
        self.assertIn("No commits", status.note)

    def test_changes_ignore_and_index_is_read_only(self):
        commit = self.commit()
        self.write("tracked", "staged")
        self.repo.index.add("tracked")
        self.write(".gitignore", "*.tmp\n")
        self.repo.index.add(".gitignore")
        self.repo.index.write()
        self.write("tracked", "unstaged changes")
        self.write("ignored.tmp", "private")
        (self.project / "new").mkdir()
        self.write("new/test.txt", "one")
        self.write("new/test2.txt", "two")
        self.write("another", "another")
        index = self.project / ".git/index"
        before = index.stat().st_mtime_ns, index.read_bytes()
        status = read_git(self.project)
        self.assertEqual((status.state, status.branch), ("changes", "main"))
        self.assertEqual((status.staged, status.modified, status.untracked), (2, 1, 2))
        self.assertEqual(status.commit, str(commit)[:8])
        self.assertEqual(status.summary, "Hello")
        self.assertEqual(status.committed, 1700000000)
        self.assertEqual((index.stat().st_mtime_ns, index.read_bytes()), before)
        self.assertFalse((index.parent / "index.lock").exists())

    def test_detached(self):
        self.repo.set_head(self.commit())
        status = read_git(self.project)
        self.assertEqual((status.state, status.branch), ("clean", "Detached HEAD"))

    def test_linked_worktree(self):
        self.commit()
        second = self.root / "second"
        self.repo.add_worktree("review", str(second))
        (second / "edit").touch()
        status = read_git(second)
        self.assertEqual((status.state, status.branch, status.untracked), ("changes", "review", 1))

    def test_local_upstream_divergence(self):
        base = self.commit()
        self.repo.remotes.create("origin", "https://example.invalid/project.git")
        tree = self.repo[base].tree_id
        self.repo.create_commit(
            "refs/remotes/origin/main", self.author, self.author, "Another change", tree, [base]
        )
        self.repo.config["branch.main.remote"] = "origin"
        self.repo.config["branch.main.merge"] = "refs/heads/main"
        self.commit("next")
        self.commit("another")
        status = read_git(self.project)
        self.assertEqual((status.upstream, status.ahead, status.behind), ("origin/main", 2, 1))

    def test_conflicts_are_counted_separately(self):
        self.commit()
        entry = self.repo.index["tracked"]
        other = pygit2.IndexEntry("tracked", self.repo.create_blob(b"other"), entry.mode)
        self.repo.index.add_conflict(entry, entry, other)
        self.repo.index.write()
        status = read_git(self.project)
        self.assertEqual((status.state, status.conflicts, status.staged), ("changes", 1, 0))

    def test_ignores_configured_commands_and_project_python(self):
        self.commit()
        marker = self.project / "executed"
        self.repo.config["core.fsmonitor"] = "!touch executed"
        self.repo.config["filter.test.clean"] = "touch executed"
        self.write(".gitattributes", "tracked filter=test\n")
        self.write("tracked", "change")
        self.write("pygit2.py", "open(__file__[:-9] + 'executed', 'w').close()")
        self.assertEqual(read_git(self.project).modified, 1)
        self.assertFalse(marker.exists())

    def test_rejects_redirects_includes_and_corruption(self):
        external = self.root / ".git"
        external.write_text("gitdir: //example.invalid/share\n", encoding="ascii")
        self.assertEqual(read_git(self.root).state, "unknown")
        self.repo.free()
        self.write(".git/config", "[include]\npath = ../settings\n")
        self.assertIn("Skipped", read_git(self.project).note)
        self.write(".git/config", "[broken")
        self.assertEqual(read_git(self.project).state, "unknown")

    def test_timeout_falls_back_without_exposing_command(self):
        with patch(
            "dashboard.git_status.subprocess.run", side_effect=subprocess.TimeoutExpired(["worker"], 4)
        ) as run:
            status = read_git(self.project)
        self.assertGreater(run.call_args.kwargs["timeout"], 0)
        self.assertEqual(status.state, "unknown")
        self.assertIn("too long", status.note)
        self.assertNotIn("worker", status.note)
