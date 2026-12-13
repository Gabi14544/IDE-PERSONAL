"""Asynchronous, repository-scoped Git operations for the Pulso dock."""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, pyqtSignal

from core.config import settings


@dataclass(frozen=True)
class Branch:
    name: str
    oid: str
    remote: bool = False

    @property
    def ref(self):
        return ("refs/remotes/" if self.remote else "refs/heads/") + self.name


@dataclass(frozen=True)
class Change:
    path: str
    index: str
    worktree: str


def parse_status(output):
    """Porcelain v2, -z and --no-renames keep even multiline paths unambiguous."""
    headers, changes = {}, []
    for record in output.split("\0"):
        if record.startswith("# "):
            _, key, value = record.split(" ", 2)
            headers[key] = value
        elif record.startswith("? "):
            changes.append(Change(record[2:], ".", "?"))
        elif record.startswith(("1 ", "u ")):
            fields = record.split(" ", 8 if record[0] == "1" else 10)
            changes.append(Change(fields[-1], *fields[1]))
    return headers, changes


@dataclass(frozen=True)
class Commit:
    oid: str
    author: str
    age: str
    subject: str
    lane: int
    incoming: tuple
    outgoing: tuple


def short_age(timestamp):
    if not timestamp.isdigit():
        return "—"
    delta = int(datetime.now().timestamp()) - int(timestamp)
    for seconds, unit in ((31536000, "a"), (2592000, "mes"), (86400, "d"), (3600, "h"), (60, "min")):
        if delta >= seconds:
            return f"{delta // seconds} {unit}"
    return "Ahora"


def parse_log(output):
    """Keep a lane for each pending parent. Edges join adjacent row centres."""
    fields = output.removesuffix("\0").split("\0")
    pending = []
    for i in range(0, len(fields) - 4, 5):
        oid, parents, author, age, subject = fields[i : i + 5]
        incoming = tuple(range(len(pending)))
        if oid not in pending:
            pending.append(oid)
        lane = pending.index(oid)
        old = pending.copy()
        pending.pop(lane)
        parent_ids = parents.split()
        for j, parent in enumerate(parent_ids):
            if parent not in pending:
                pending.insert(lane + j, parent)
        edges = [(j, pending.index(other)) for j, other in enumerate(old) if j != lane]
        edges.extend((lane, pending.index(parent)) for parent in parent_ids)
        yield Commit(oid, author, short_age(age), subject, lane, incoming, tuple(edges))


def has_git_metadata(folder):
    marker = folder / ".git"
    return marker.is_file() or (marker / "HEAD").is_file()


class GitManager(QObject):
    failed = pyqtSignal(str)
    changed = pyqtSignal()
    switched = pyqtSignal(str)
    busy_changed = pyqtSignal(bool)

    def __init__(self, repo_dir="", parent=None):
        super().__init__(parent)
        self._active_processes = set()
        self._reads = {}
        self.busy = False
        self.set_repo_dir(repo_dir or os.getcwd())

    def set_repo_dir(self, path):
        self.stop_all()
        folder = Path(path).absolute()
        self.repo_dir = str(next((p for p in (folder, *folder.parents) if has_git_metadata(p)), folder))
        self.current_branch = ""

    def is_repo(self):
        return has_git_metadata(Path(self.repo_dir))

    def stop_all(self):
        self._reads.clear()
        for proc in list(self._active_processes):
            self._active_processes.discard(proc)
            proc.kill()
            proc.waitForFinished(100)

    def read(self, key, args, callback):
        """Only the newest request of each kind can update the current project."""
        if key in self._reads:
            self._reads.pop(key).kill()
        self._start(key, ["--no-optional-locks", *args], callback)

    def write(self, args, *, switch=False):
        if self.busy:
            return
        self.busy = True
        self.busy_changed.emit(True)
        self._start(None, args, lambda _: self.switched.emit(self.repo_dir) if switch else None)

    def _start(self, key, args, callback):
        proc = QProcess(self)
        proc.setWorkingDirectory(self.repo_dir)
        self._active_processes.add(proc)
        if key:
            self._reads[key] = proc

        def done(code, *_):
            proc.deleteLater()
            if proc not in self._active_processes:
                return
            self._active_processes.remove(proc)
            if key:
                if self._reads.get(key) is not proc:
                    return
                del self._reads[key]
            if not code:
                callback(bytes(proc.readAllStandardOutput()).decode(errors="replace"))
            if not key:
                self.busy = False
                self.busy_changed.emit(False)
                self.changed.emit()
            if code:
                error = bytes(proc.readAllStandardError()).decode(errors="replace")
                self.failed.emit(error.strip() or proc.errorString())

        def on_error(error):
            if error == QProcess.ProcessError.FailedToStart:
                done(-1)

        proc.finished.connect(done)
        proc.errorOccurred.connect(on_error)
        proc.start(settings.get_git_path(), ["--literal-pathspecs", *args])
        proc.closeWriteChannel()

    def status(self, callback):
        def receive(output):
            headers, changes = parse_status(output)
            self.current_branch = headers.get("branch.head", "")
            callback(headers, changes)

        self.read(
            "status", ["status", "--porcelain=v2", "--branch", "--no-renames", "-z", "-uall"], receive
        )

    def branches(self, callback):
        def receive(output):
            branches = []
            for line in output.split("\n"):
                if not line:
                    continue
                ref, oid, target = line.split("\t")
                if not target:
                    _, kind, name = ref.split("/", 2)
                    branches.append(Branch(name, oid, kind == "remotes"))
            callback(branches)

        self.read(
            "refs",
            [
                "for-each-ref",
                "--format=%(refname)%09%(objectname)%09%(symref)",
                "refs/heads/",
                "refs/remotes/",
            ],
            receive,
        )

    def history(self, callback):
        self.read(
            "log",
            [
                "log",
                "--no-show-signature",
                "--no-notes",
                "--all",
                "--topo-order",
                "-n",
                "100",
                "-z",
                "--format=%H%x00%P%x00%an%x00%at%x00%s",
            ],
            lambda output: callback(list(parse_log(output))),
        )

    def files(self, oid, callback):
        self.read(
            "files",
            [
                "show",
                "--no-show-signature",
                "--format=",
                "--no-ext-diff",
                "--no-textconv",
                "--first-parent",
                "--numstat",
                "-z",
                "--no-renames",
                oid,
                "--",
            ],
            callback,
        )
