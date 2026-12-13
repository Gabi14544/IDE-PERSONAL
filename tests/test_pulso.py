"""Native integration tests with real, isolated Git repositories."""

import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QSettings
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox

from core.config import settings
from ui.main_window import MainWindow

app = QApplication.instance() or QApplication([])


class PulsoTests(unittest.TestCase):
    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.root, text=True).strip()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "repo"
        self.root.mkdir()
        store = QSettings(str(self.root.parent / "test.ini"), QSettings.Format.IniFormat)
        config = patch.object(settings, "_settings", store)
        config.start()
        self.addCleanup(config.stop)
        self.git("init", "-b", "main", "-q")
        self.git("config", "user.name", "PyMint")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.doc = self.root / "file.txt"
        self.doc.write_text("base\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Base")
        self.window = MainWindow(str(self.root))
        self.window.resize(1366, 768)
        self.window.show()
        self.panel = self.window.git_panel
        self.manager = self.window.git_manager
        self.assertFalse(self.manager._active_processes)

    def tearDown(self):
        self.idle()
        for editor in self.window.editor_tabs._editors.values():
            editor.setModified(False)
        self.window.close()
        terminal = self.window.terminal_panel.current_terminal()
        deadline = time.monotonic() + 3
        while terminal and terminal.pid and time.monotonic() < deadline:
            QTest.qWait(20)
        self.window.deleteLater()
        app.processEvents()

    def idle(self):
        deadline = time.monotonic() + 5
        while self.manager._active_processes and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertFalse(self.manager._active_processes)
        app.processEvents()

    def show_git(self):
        self.window.git_button.click()
        self.idle()
        self.assertTrue(self.panel.isVisible())
        self.assertFalse(self.panel.message.isVisible(), self.panel.message.text())

    def test_graph_and_switch_theme_keep_selection(self):
        self.git("switch", "-qc", "feat/test")
        (self.root / "extra").write_text("new\n")
        self.git("add", ".")
        self.git("commit", "-qm", "Feature")
        self.git("switch", "-q", "main")
        self.doc.write_text("main\n")
        self.git("commit", "-qam", "Change")
        self.git("merge", "-q", "--no-ff", "feat/test", "-m", "Merge")
        self.git("update-ref", "refs/remotes/upstream/main", "HEAD")
        self.git("symbolic-ref", "refs/remotes/upstream/HEAD", "refs/remotes/upstream/main")
        self.show_git()
        self.assertEqual(len(self.panel.refs), 3)
        self.assertEqual(len(self.panel.commits), 4)
        self.assertEqual(self.panel.commits[0].outgoing, ((0, 0), (0, 1)))
        self.assertEqual(self.panel.files.topLevelItem(0).text(0), "extra")
        self.panel.search.setText("feat")
        self.panel.choose(self.panel.branches.topLevelItem(0).child(0))
        self.idle()
        selected = self.git("rev-parse", "feat/test")
        self.assertEqual(self.panel.selected, selected)
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(settings.get_theme(), "Brisa claro")
        self.window.theme_toggle.click()
        self.assertEqual(settings.get_theme(), "Brisa oscuro")
        self.assertEqual(self.panel.search.text(), "feat")
        self.assertEqual(self.panel.selected, selected)
        self.assertFalse(self.manager._active_processes)
        self.window.editor_button.click()
        self.assertFalse(self.panel.isVisible())
        self.assertTrue(self.window.terminal_island.isVisible())

    def test_checkout_guards_unsaved_files_and_reloads_clean_buffers(self):
        self.git("branch", "old")
        self.doc.write_text("modified\n")
        self.git("commit", "-qam", "Change")
        editor = self.window.editor_tabs.open_file(str(self.doc))
        self.show_git()
        item = self.panel.branches.topLevelItem(0).child(1)
        editor.append("pending")
        editor.setModified(True)
        self.panel.activate_branch(item)
        self.assertIn("sin guardar", self.panel.message.text())
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertTrue(self.window.editor_tabs.save_file())
        self.idle()
        self.git("commit", "-qam", "Saved")
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.panel.activate_branch(self.panel.branches.topLevelItem(0).child(1))
        self.idle()
        self.assertEqual(self.manager.current_branch, "old", self.panel.message.text())
        self.assertEqual(editor.text(), "base\n")
        self.assertFalse(editor.isModified())

    def test_stage_and_commit_literal_path(self):
        name = "a [*]\t'$;.txt"
        (self.root / name).write_text("new\n")
        self.doc.write_text("unstaged\n")
        self.show_git()
        self.panel.page(1)

        def select_file():
            item = next(i for i, c in enumerate(self.panel.changes) if c.path == name)
            self.panel.status.setCurrentItem(self.panel.status.topLevelItem(item))

        select_file()
        self.panel.stage.click()
        self.idle()
        self.assertEqual(self.git("diff", "--cached", "--name-only", "-z"), name + "\0")
        select_file()
        self.panel.unstage.click()
        self.idle()
        self.assertEqual(self.git("diff", "--cached", "--name-only"), "")
        select_file()
        self.panel.add()
        self.idle()
        with patch.object(QInputDialog, "getText", return_value=("Commit de prueba", True)):
            self.panel.commit_button.click()
        self.idle()
        self.assertEqual(self.git("log", "-1", "--format=%s"), "Commit de prueba")
        self.assertEqual([change.path for change in self.panel.changes], ["file.txt"])

    def test_create_and_failed_switch_feedback(self):
        self.show_git()
        with patch.object(QInputDialog, "getText", return_value=("feat/demo", True)):
            self.panel.create_button.click()
            self.idle()
            self.assertEqual(self.manager.current_branch, "feat/demo")
            self.panel.create_button.click()
            self.idle()
        self.assertTrue(self.panel.message.isVisible())
        self.assertIn("feat/demo", self.panel.message.text())
        self.assertFalse(self.manager.busy)

    def test_tracking_branch_on_non_origin_remote(self):
        self.git("remote", "add", "equipo", str(self.root))
        self.git("update-ref", "refs/remotes/equipo/feat/uno", "HEAD")
        self.show_git()
        remote = self.panel.branches.topLevelItem(1).child(0)
        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes):
            self.panel.activate_branch(remote)
        self.idle()
        self.assertEqual(self.manager.current_branch, "feat/uno", self.panel.message.text())
        self.assertEqual(self.git("rev-parse", "--abbrev-ref", "@{upstream}"), "equipo/feat/uno")

    def test_initial_branch_before_first_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            subprocess.run(["git", "init", "-qb", "nuevo", directory], check=True)
            self.window.set_project_directory(directory)
            self.show_git()
            self.assertEqual(self.panel.branches.topLevelItem(0).child(0).text(0), "nuevo")
            self.assertEqual(self.panel.summary.text(), "Sin commits")
            self.assertFalse(self.panel.compare_button.isEnabled())
            self.assertFalse(self.panel.create_button.isEnabled())

    def test_project_change_cancels_previous_reads(self):
        self.window.git_button.click()
        with tempfile.TemporaryDirectory() as folder:
            self.window.set_project_directory(folder)
            self.idle()
            self.assertEqual(self.panel.history.topLevelItemCount(), 0)
            self.assertEqual(self.panel.refs, [])
            self.assertIn("repositorio", self.panel.message.text())
