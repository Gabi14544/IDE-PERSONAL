"""Minimal stdio LSP client for GitHub's official Actions language server."""

import json
import os
import shutil
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

LOCAL_SERVER = (
    Path(__file__).resolve().parents[1] / "tools/actions/node_modules/.bin/actions-languageserver"
)


def server_path():
    if not shutil.which("node"):
        return None
    if LOCAL_SERVER.is_file():
        return str(LOCAL_SERVER)
    return shutil.which("actions-languageserver")


class ActionsServer(QObject):
    """One lazy process shared across workflow tabs. No token or remote requests."""

    unavailable = pyqtSignal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.process = None
        self.ready = False
        self.documents = {}
        self.pending = {}
        self.sequence = 0
        self.buffer = bytearray()

    def attach(self, document):
        path = server_path()
        if not path:
            return False
        self.documents[document.uri] = document
        if self.ready:
            document.sync()
        elif self.process is None:
            self.buffer.clear()
            self.process = QProcess(self)
            self.process.setWorkingDirectory(str(LOCAL_SERVER.parents[2]))
            self.process.readyReadStandardOutput.connect(self._read)
            self.process.readyReadStandardError.connect(self._drain_errors)
            self.process.finished.connect(self._failed)
            self.process.errorOccurred.connect(self._failed)
            self.process.started.connect(self._initialize)
            self.process.start(path, ["--stdio"])
        return True

    def _initialize(self):
        self._send(
            "initialize",
            {"processId": os.getpid(), "rootUri": None, "capabilities": {}, "initializationOptions": {}},
            0,
        )

    def _drain_errors(self):
        if self.process:
            self.process.readAllStandardError()

    def _failed(self):
        if not self.process:
            return
        docs = list(self.documents.values())
        self.stop()
        for doc in docs:
            doc.fallback()
        self.unavailable.emit(
            "GitHub Actions no disponible. Verificá Node.js 20+ y npm ci --prefix tools/actions."
        )

    def detach(self, document):
        if self.documents.pop(document.uri, None) is None:
            return
        if self.ready:
            self._send("textDocument/didClose", {"textDocument": {"uri": document.uri}})
        self.pending = {key: value for key, value in self.pending.items() if value[0] is not document}
        if not self.documents:
            self.stop()

    def stop(self):
        self.documents.clear()
        self.pending.clear()
        self.ready = False
        self.buffer.clear()
        process, self.process = self.process, None
        if process:
            process.closeWriteChannel()
            if process.state() != QProcess.ProcessState.NotRunning:
                process.terminate()
                if not process.waitForFinished(150):
                    process.kill()
                    process.waitForFinished(150)
            process.deleteLater()

    def _send(self, method, params, request_id=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if request_id is not None:
            message["id"] = request_id
        body = json.dumps(message, ensure_ascii=False).encode()
        self.process.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)

    def update(self, document, text, first):
        info = {"uri": document.uri, "version": document.version}
        if first:
            self._send(
                "textDocument/didOpen",
                {"textDocument": {**info, "languageId": "github-actions", "text": text}},
            )
        else:
            self._send(
                "textDocument/didChange", {"textDocument": info, "contentChanges": [{"text": text}]}
            )

    def complete(self, document, line, character):
        self.sequence += 1
        self.pending[self.sequence] = (document, document.version, line, character)
        self._send(
            "textDocument/completion",
            {"textDocument": {"uri": document.uri}, "position": {"line": line, "character": character}},
            self.sequence,
        )

    def _read(self):
        if not self.process:
            return
        self.buffer.extend(self.process.readAllStandardOutput())
        while (end := self.buffer.find(b"\r\n\r\n")) >= 0:
            try:
                headers = dict(
                    line.split(b":", 1) for line in bytes(self.buffer[:end]).lower().splitlines()
                )
                size = int(headers[b"content-length"])
                if size <= 0:
                    raise ValueError
            except (ValueError, KeyError):
                self._failed()
                return
            offset = end + 4
            if len(self.buffer) < offset + size:
                return
            try:
                message = json.loads(self.buffer[offset : offset + size])
            except ValueError:
                self._failed()
                return
            del self.buffer[: offset + size]
            self._dispatch(message)

    def _dispatch(self, message):
        if message.get("method") == "textDocument/publishDiagnostics":
            params = message["params"]
            doc = self.documents.get(params["uri"])
            if doc and params.get("version", doc.version) == doc.version:
                doc.receive_diagnostics(params["diagnostics"])
        elif message.get("id") == 0:
            if "error" in message:
                self._failed()
                return
            self.ready = True
            self._send("initialized", {})
            for doc in self.documents.values():
                doc.sync()
        elif request := self.pending.pop(message.get("id"), None):
            doc, version, line, character = request
            if doc.version == version:
                result = message.get("result") or []
                items = result["items"] if isinstance(result, dict) else result
                doc.receive_completions(line, character, items)
