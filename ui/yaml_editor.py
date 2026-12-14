"""Translate YAML and Actions completions into QScintilla edits."""

import re
from html import escape
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, pyqtSignal
from PyQt6.QtWidgets import QToolTip

from core.yaml_support import is_actions, suggestions, syntax_errors


def utf16_length(text):
    return len(text.encode("utf-16-le")) // 2


def from_utf16(text, units):
    return len(text.encode("utf-16-le")[: 2 * units].decode("utf-16-le", errors="ignore"))


class YamlSupport(QObject):
    updated = pyqtSignal()
    LIST_ID = 2

    def __init__(self, editor, server):
        super().__init__(editor)
        self.editor = editor
        self.path = Path(editor.filepath).absolute()
        self.uri = self.path.as_uri()
        self.server = server if is_actions(self.path) else None
        self.version = 0
        self.sent = None
        self.options = {}
        self.waiting = None
        self.diagnostics = []
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self.sync)
        editor.textChanged.connect(self.changed)
        editor.marginClicked.connect(self.show_problem)
        editor.userListActivated.connect(self.insert)
        editor.setTabWidth(2)
        editor.setIndentationWidth(2)

    def start(self):
        if not self.server or not self.server.attach(self):
            self.fallback()

    def fallback(self):
        self.server = None
        self.sync()

    def stop(self):
        self.timer.stop()
        if self.server:
            self.server.detach(self)

    def changed(self):
        self.version += 1
        if self.options:
            self.editor.SendScintilla(self.editor.SCI_AUTOCCANCEL)
            self.options.clear()
        self.waiting = None
        self.timer.start()

    def sync(self):
        self.timer.stop()
        if self.server:
            if not self.server.ready:
                return
            if self.sent != self.version:
                self.server.update(self, self.editor.text(), self.sent is None)
                self.sent = self.version
        else:
            self.set_problems(syntax_errors(self.editor.text()))
        if self.waiting is not None:
            manual, self.waiting = self.waiting, None
            self.complete(manual)

    def set_problems(self, errors):
        self.diagnostics = errors
        self.editor.set_diagnostics(errors)
        self.editor.update_breadcrumbs()
        self.updated.emit()
        if self.editor.hasFocus():
            self.editor.show_diagnostic(self.editor.getCursorPosition()[0])

    def receive_diagnostics(self, items):
        if self.sent != self.version:
            return
        self.set_problems(
            [
                {
                    "line": item["range"]["start"]["line"],
                    "code": "Actions",
                    "message": item["message"],
                    "severity": "warning" if item.get("severity", 1) > 1 else "error",
                }
                for item in items
            ]
        )

    def show_problem(self, margin, line, _modifiers):
        if margin == 1:
            messages = [d["message"] for d in self.diagnostics if d["line"] == line]
            if messages:
                QToolTip.showText(
                    self.editor.cursor().pos(), "<br>".join(map(escape, messages)), self.editor
                )

    def complete(self, manual=False):
        editor = self.editor
        if not editor.hasFocus() or editor.hasSelectedText():
            return
        line, col = editor.getCursorPosition()
        text = editor.text(line)
        current = text[:col]
        if current.lstrip().startswith("#") or (not manual and not re.search(r"[\w.*-]$", current)):
            return
        if self.server:
            if not self.server.ready:
                self.waiting = manual
                return
            self.sync()
            self.server.complete(self, line, utf16_length(current))
            return
        pos = editor.positionFromLineIndex(line, col)
        before = editor.text(max(0, pos - 65536), pos).rpartition("\n")[0]
        after = editor.text(pos, min(editor.length(), pos + 65536))
        prefix, items = suggestions(self.path, before, current, after)
        if items:
            editor.SendScintilla(editor.SCI_AUTOCSETSEPARATOR, ord("\n"))
            editor.SendScintilla(editor.SCI_AUTOCSETIGNORECASE, 1)
            editor.SendScintilla(editor.SCI_AUTOCSETORDER, editor.SC_ORDER_PERFORMSORT)
            editor.SendScintilla(editor.SCI_AUTOCSHOW, len(prefix.encode()), "\n".join(items).encode())
            editor._apply_autocomplete_style()

    def receive_completions(self, line, character, items):
        editor = self.editor
        current_line, col = editor.getCursorPosition()
        if not editor.hasFocus() or current_line != line or editor.hasSelectedText():
            return
        text = editor.text(line)
        if utf16_length(text[:col]) != character:
            return
        token = re.search(r"[\w-]*$", text[:col]).group()
        options = {}
        for item in items:
            label = item["label"]
            if item.get("additionalTextEdits") or item.get("insertTextFormat") == 2:
                continue
            if token and not label.casefold().startswith(token.casefold()):
                continue
            edit = item.get("textEdit")
            if edit:
                start, end = edit["range"]["start"], edit["range"]["end"]
                if start["line"] != line or end["line"] != line:
                    continue
                a, b = (from_utf16(text, p["character"]) for p in (start, end))
                replacement = edit["newText"]
            else:
                a, b = col - len(token), col
                replacement = item.get("insertText", label)
            if a == b == col and token:
                a -= len(token)
            if not 0 <= a <= col <= b <= len(text):
                continue
            options.setdefault(label, (line, col, a, b, replacement))
        self.options = options
        if options:
            editor.showUserList(self.LIST_ID, list(options)[:100])
            editor._apply_autocomplete_style()

    def insert(self, list_id, label):
        if list_id != self.LIST_ID or label not in self.options:
            return
        line, col, start, end, text = self.options[label]
        if self.editor.getCursorPosition() != (line, col):
            return
        self.editor.setSelection(line, start, line, end)
        self.editor.replaceSelectedText(text)
        self.editor._debounce_timer.stop()
