"""YAML editing and local Actions workflows in the native workspace."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QSettings, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QInputDialog, QMessageBox

from core.actions_server import server_path
from core.config import settings
from core.yaml_support import is_actions, job_columns, suggestions, workflow
from ui.main_window import MainWindow
from ui.workspace_icons import file_icon, icon

app = QApplication.instance() or QApplication([])
CI = """name: Verificación
on: [push, pull_request]
jobs:
  lint:
    runs-on: ubuntu-latest
    steps:
      - run: ruff check .
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Probar
        run: python -m unittest
  build:
    needs: [lint, test]
    runs-on: ubuntu-latest
    steps:
      - run: python -m build
"""


class YamlTests(unittest.TestCase):
    def test_suggestions(self):
        path = Path("app.yml")
        self.assertIn("usuario: ", suggestions(path, "usuario: Ana", "usu")[1])
        self.assertIn("*base", suggestions(path, "config: &base", "copy: *b")[1])
        self.assertIn("depends_on: ", suggestions(Path("compose.yaml"), "", "    dep")[1])
        self.assertFalse(suggestions(path, "body: |\n  hola", "  dep")[1])
        self.assertFalse(suggestions(path, "", "# nam")[1])
        self.assertFalse(is_actions(Path("config.yml")))
        self.assertTrue(is_actions(Path("my-action/action.yaml")))

    def test_parallel_and_malformed_dependencies(self):
        name, events, jobs = workflow(CI)
        self.assertEqual((name, events), ("Verificación", ("push", "pull_request")))
        self.assertEqual(job_columns(jobs), [["lint", "test"], ["build"]])
        self.assertEqual(jobs["test"].steps[1], ("Probar", 11))
        _, events, jobs = workflow(
            '"on": {push: {branches: [main]}}\njobs:\n  a: {needs: b}\n  b: {needs: a}'
        )
        self.assertEqual(events, ("push",))
        self.assertEqual(job_columns(jobs), [["a", "b"]])


class ActionsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "proyecto con espacios"
        self.root.mkdir()
        self.folder = self.root / ".github/workflows"
        store = QSettings(str(self.root.parent / "test.ini"), QSettings.Format.IniFormat)
        config = patch.object(settings, "_settings", store)
        config.start()
        self.addCleanup(config.stop)
        self.window = MainWindow(str(self.root))
        self.window.resize(1366, 768)
        self.window.show()
        self.window.activateWindow()
        self.tabs = self.window.editor_tabs
        self.panel = self.window.actions_panel
        app.processEvents()

    def tearDown(self):
        for editor in self.tabs._editors.values():
            editor.setModified(False)
        self.window.close()
        terminal = self.window.terminal_panel.current_terminal()
        self.wait(lambda: not terminal or not terminal.pid)
        self.window.deleteLater()
        app.processEvents()

    def wait(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            QTest.qWait(15)
        self.assertTrue(condition())

    def open(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        editor = self.tabs.open_file(str(path))
        editor.setFocus()
        editor.setCursorPosition(text.count("\n"), len(text.split("\n")[-1]))
        return editor

    def accept(self, editor):
        self.wait(lambda: editor.SendScintilla(editor.SCI_AUTOCACTIVE))
        QTest.keyClick(editor, Qt.Key.Key_Return)

    def test_local_completion_indent_icon_save_and_errors(self):
        path = self.root / "config.YAML"
        editor = self.open(path, "name: Café 🌱\nserver:")
        self.assertIsNone(self.tabs.actions_server.process)
        self.assertFalse(icon("yaml", "").isNull())
        self.assertEqual(self.tabs.tabIcon(0).cacheKey(), icon("yaml", "").cacheKey())
        self.assertEqual(file_icon(Path("ci.yml"), "").cacheKey(), icon("yaml", "").cacheKey())
        QTest.keyClick(editor, Qt.Key.Key_Return)
        self.assertEqual(editor.getCursorPosition(), (2, 2))
        QTest.keyClicks(editor, "ena")
        self.accept(editor)
        QTest.keyClicks(editor, "tr")
        QTest.keyClick(editor, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
        self.accept(editor)
        QTest.keyClick(editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(path.read_text(), "name: Café 🌱\nserver:\n  enabled: true")
        self.tabs.close_tab(0)
        editor = self.tabs.open_file(str(path))
        self.assertEqual(editor.text(), path.read_text())
        editor.setText("name: test\nbad: ]")
        editor.setCursorPosition(0, 0)
        self.wait(lambda: editor.yaml.diagnostics)
        QTest.keyClick(editor, Qt.Key.Key_F8)
        self.assertEqual(editor.getCursorPosition(), (1, 0))
        self.assertIn("F8", editor.breadcrumbs.text())
        editor.setText("name: test")
        self.wait(lambda: not editor.yaml.diagnostics)
        self.assertFalse(editor._diagnostics)

    @patch("core.actions_server.server_path", return_value=None)
    def test_diagram_tracks_unsaved_workflow_and_project(self, _server):
        self.folder.mkdir(parents=True)
        (self.folder / "ci.yaml").write_text(CI)
        (self.folder / "ignore.txt").write_text("no")
        self.window.actions_button.click()
        panel = self.panel
        self.assertTrue(panel.isVisible())
        self.assertEqual(panel.files.count(), 1)
        self.assertIn("push", panel.triggers.text())
        self.assertIn("Validación local", panel.triggers.text())
        panel.graph.buttons["test"].click()
        self.assertEqual(panel.steps.count(), 2)
        self.window.apply_theme("Brisa oscuro")
        self.assertTrue(panel.graph.buttons["test"].isChecked())
        panel.steps.itemClicked.emit(panel.steps.item(1))
        self.assertEqual(panel.editor.getCursorPosition(), (11, 0))
        panel.editor.setText(CI.replace("Probar", "Probar todo"))
        self.wait(lambda: "Probar todo" in panel.steps.item(1).text())
        self.assertEqual((self.folder / "ci.yaml").read_text(), CI)
        self.window.editor_button.click()
        self.assertFalse(panel.isVisible())
        self.window.actions_button.click()
        self.assertEqual(panel.job, "test")
        panel.editor.setModified(False)
        self.tabs.close_tab(0)
        self.assertIsNone(panel.editor)
        self.assertEqual(panel.pages.currentWidget(), panel.empty)
        other = self.root / "other"
        other.mkdir()
        self.window.set_project_directory(str(other))
        self.assertEqual(panel.files.count(), 0)
        self.assertFalse(panel.jobs)

    @patch("core.actions_server.server_path", return_value=None)
    def test_create_manual_workflow_without_overwriting(self, _server):
        self.window.actions_button.click()
        with patch.object(QInputDialog, "getText", return_value=("manual.yml", True)):
            self.panel.create()
            self.assertEqual(self.panel.files.count(), 1)
            self.assertIn("workflow_dispatch", self.panel.triggers.text())
            path = self.folder / "manual.yml"
            path.write_text("original")
            with patch.object(QMessageBox, "warning") as warning:
                self.panel.create()
                warning.assert_called_once()
            self.assertEqual(path.read_text(), "original")

    @unittest.skipUnless(
        server_path(), "Instalá @actions/languageserver con npm ci --prefix tools/actions"
    )
    def test_official_completions_diagnostics_and_shutdown(self):
        path = self.folder / "ci.yml"
        prefix = "name: CI\non: push\njobs:\n  test:\n    "
        editor = self.open(path, prefix + "runs-")
        QTest.keyClick(editor, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
        self.accept(editor)
        self.assertEqual(editor.text(), prefix + "runs-on: ")
        QTest.keyClicks(editor, "ubuntu-l")
        self.accept(editor)
        self.assertEqual(editor.text(), prefix + "runs-on: ubuntu-latest")
        self.window.actions_button.click()
        editor.setText(CI.replace("run: ruff", "rnu: ruff"))
        panel = self.panel
        self.wait(lambda: panel.errors.count() and "rnu" in panel.errors.item(0).text())
        panel.problems.click()
        self.assertIs(panel.pages.currentWidget(), panel.errors)
        panel.errors.itemClicked.emit(panel.errors.item(0))
        self.assertEqual(editor.getCursorPosition(), (6, 0))
        editor.setText(CI)
        self.wait(lambda: not panel.errors.count())
        self.assertIs(panel.pages.currentWidget(), panel.canvas)
        self.assertEqual(len(panel.graph.buttons), 3)
        self.assertTrue(self.tabs.actions_server.ready)
        process = self.tabs.actions_server.process
        metadata = self.open(self.root / "action.yml", "name: Local\ndescription: Test\nruns:\n  usi")
        QTest.keyClick(metadata, Qt.Key.Key_Space, Qt.KeyboardModifier.ControlModifier)
        self.accept(metadata)
        self.assertTrue(metadata.text().endswith("using: "), metadata.text())
        editor.setModified(False)
        self.tabs.close_tab(0)
        self.assertIs(self.tabs.actions_server.process, process)
        metadata.setModified(False)
        self.tabs.close_tab(0)
        self.assertIsNone(self.tabs.actions_server.process)
