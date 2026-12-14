"""GitHub.com sessions via GitHub CLI. Credentials stay with gh and Git."""

import json
import re
import shutil
from pathlib import Path

from PyQt6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer, pyqtSignal

from core.config import settings

USER = r"[a-zA-Z0-9][a-zA-Z0-9-]*"
NAME = r"[a-zA-Z0-9_.-]{1,100}"
REMOTE = re.compile(r"[\w][\w./-]*")
API = ["api", "--hostname", "github.com"]
HOST = ["--hostname", "github.com"]
HTTPS = "https://github.com/"
# Scoped to the Git process. Leave existing helpers for other hosts alone.
GIT_OPTIONS = [
    "-c",
    "credential.https://github.com.helper=",
    "-c",
    "credential.https://github.com.helper=!gh auth git-credential",
    "-c",
    "url.https://github.com/.insteadOf=git@github.com:",
    "-c",
    "url.https://github.com/.insteadOf=ssh://git@github.com/",
    "-c",
    "http.followRedirects=false",
]


def valid_name(value):
    return bool(
        re.fullmatch(NAME, value) and value not in (".", "..") and not value.lower().endswith(".git")
    )


def valid_repo(value):
    owner, _, name = value.partition("/")
    return bool(re.fullmatch(USER, owner) and valid_name(name))


def github_repo(url):
    """Only clean, canonical GitHub URLs may use the shared credential helper."""
    for prefix in (HTTPS, "git@github.com:", "ssh://git@github.com/"):
        if url.startswith(prefix):
            repo = url[len(prefix) :].removesuffix("/").removesuffix(".git")
            if valid_repo(repo):
                return repo
    return ""


def push_targets(output):
    result = {}
    for line in output.splitlines():
        name, _, url = line.partition("\t")
        if REMOTE.fullmatch(name) and url.endswith(" (push)"):
            # Never silently push to multiple URLs.
            result[name] = "" if name in result else github_repo(url[:-7])
    return result


def error_message(error, fallback):
    # git and gh can include authenticated URLs or headers in error output.
    message = error.lower()
    for clues, explanation in (
        (
            ("non-fast-forward", "fetch first"),
            "La rama remota tiene cambios. Integralos antes de hacer push.",
        ),
        (
            ("workflow scope", "without `workflow` scope", "without `workflow`"),
            "Volvé a vincular la cuenta con permiso para workflows.",
        ),
        (
            ("protected branch", "gh006", "gh013"),
            "La rama está protegida. Subí los cambios a otra rama.",
        ),
        (("already exists", "name already exists"), "El nombre ya está en uso. Elegí otro."),
        (
            ("could not resolve", "error connecting", "timeout", "connection refused"),
            "No se pudo conectar a GitHub. Revisá la conexión.",
        ),
        (
            ("403", "permission denied", "access denied"),
            "GitHub rechazó la operación. Revisá los permisos de la cuenta.",
        ),
        (
            ("repository not found", "http 404"),
            "No se encontró el repositorio o la cuenta no tiene acceso.",
        ),
        (
            ("401", "authentication failed", "not logged", "gh auth login", "bad credentials"),
            "Iniciá sesión en GitHub para continuar.",
        ),
    ):
        if any(c in message for c in clues):
            return explanation
    return fallback


class GitHubClient(QObject):
    """One cancellable command at a time, started only from the GitHub panel."""

    busy_changed = pyqtSignal(bool)
    notice = pyqtSignal(str, bool)
    device_code = pyqtSignal(str)
    identity_changed = pyqtSignal()
    repositories_changed = pyqtSignal()
    project_changed = pyqtSignal()
    git_changed = pyqtSignal()
    destination = pyqtSignal(str, str)
    cloned = pyqtSignal(str)

    def __init__(self, git, parent=None):
        super().__init__(parent)
        self.git = git
        self.process = None
        self.writing = False
        self.login = ""
        self.user_id = None
        self.repos = []
        self.current_branch = ""
        self.branches = {}
        self.remotes = {}
        self.page = 0
        self.has_more = False

    @property
    def busy(self):
        return self.process is not None

    def cancel(self):
        if self.process and not self.writing:
            process, self.process = self.process, None
            process.kill()
            process.waitForFinished(500)
            self.device_code.emit("")
            self.busy_changed.emit(False)

    def _run(
        self, args, done, failure, *, git=False, write=False, login=False, timeout=30, on_error=None
    ):
        if self.busy:
            return
        if self.git.busy and write:
            self.fail("Esperá a que termine la operación de Git y volvé a intentar.")
            return
        program = settings.get_git_path() if git else shutil.which("gh")
        if not program:
            self._clear_account()
            self.notice.emit("Instalá GitHub CLI (gh) 2.46 o posterior y volvé a actualizar.", True)
            return
        proc = QProcess(self)
        self.process = proc
        self.writing = write
        self.busy_changed.emit(True)
        proc.setWorkingDirectory(self.git.repo_dir if git else str(Path.home()))
        env = QProcessEnvironment.systemEnvironment()
        # Use the account chosen in gh, even if the IDE inherited a CI token.
        for key in (
            "GH_TOKEN",
            "GITHUB_TOKEN",
            "GH_DEBUG",
            "GH_REPO",
            "GIT_ASKPASS",
            "SSH_ASKPASS",
            "GIT_DIR",
            "GIT_WORK_TREE",
            "GIT_INDEX_FILE",
            "CLICOLOR_FORCE",
            "GH_FORCE_TTY",
        ):
            env.remove(key)
        for key, value in {
            "GH_HOST": "github.com",
            "GH_PROMPT_DISABLED": "1",
            "NO_COLOR": "1",
            "GH_NO_UPDATE_NOTIFIER": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "https",
            "LC_ALL": "C",
        }.items():
            env.insert(key, value)
        proc.setProcessEnvironment(env)
        timer = QTimer(proc)
        timer.setSingleShot(True)
        timer.timeout.connect(proc.kill)
        errors = bytearray()
        displayed = False

        def stderr():
            nonlocal displayed
            errors.extend(proc.readAllStandardError())
            if login and not displayed and self.process is proc:
                code = re.search(rb"one-time code:\s*([A-Z0-9]{4}-[A-Z0-9]{4})\b", errors)
                if code:
                    displayed = True
                    self.device_code.emit(code[1].decode())

        def finish(code, *_):
            proc.deleteLater()
            if self.process is not proc:
                return
            stderr()
            timed_out = not timer.isActive()
            timer.stop()
            data = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            error = errors.decode(errors="replace")
            self.process = None
            self.writing = False
            if login:
                self.device_code.emit("")
            self.busy_changed.emit(False)
            if code or timed_out or proc.exitStatus() != QProcess.ExitStatus.NormalExit:
                message = error_message(error, failure)
                if timed_out:
                    message = "La operación demoró demasiado. Actualizá para comprobar su estado."
                (on_error or self.fail)(message)
                return
            if login:
                if "plain text" in error:
                    self.notice.emit(
                        "GitHub CLI guardó la sesión en texto plano. Configurá el llavero del sistema.",
                        True,
                    )
                else:
                    self.notice.emit("Sesión iniciada en GitHub CLI.", False)
            try:
                done(data)
            except (ValueError, KeyError, TypeError):
                self.fail("No se pudo interpretar la respuesta. Actualizá el panel.")

        proc.readyReadStandardError.connect(stderr)
        proc.finished.connect(finish)
        proc.errorOccurred.connect(
            lambda e: finish(-1) if e == QProcess.ProcessError.FailedToStart else None
        )
        timer.start(timeout * 1000)
        proc.start(program, args)
        proc.closeWriteChannel()

    def fail(self, message):
        self.notice.emit(message, True)

    def _clear_account(self):
        self.login = ""
        self.user_id = None
        self.repos = []
        self.has_more = False
        self.identity_changed.emit()
        self.repositories_changed.emit()

    def account(self, then=None):
        previous = self.login

        def failed(message):
            self._clear_account()
            self.fail(message)

        def received(data):
            user = json.loads(data)
            name = user["login"]
            if not re.fullmatch(USER, name) or not isinstance(user["id"], int):
                raise ValueError
            if name != previous:
                self._clear_account()
            self.login, self.user_id = name, user["id"]
            self.identity_changed.emit()
            if then is not None and previous == name:
                then()
            else:
                if then:
                    self.fail(
                        "Cambió la cuenta activa de GitHub CLI. Revisá la cuenta antes de continuar."
                    )
                self.repositories()

        self._run(
            [*API, "user", "--jq", "{login, id}"],
            received,
            "No se pudo verificar la sesión. Volvé a iniciar sesión o revisá la conexión.",
            on_error=failed,
        )

    def sign_in(self):
        self._run(
            ["auth", "login", *HOST, "--web", "--scopes", "workflow"],
            lambda _: self.account(),
            "No se completó el inicio de sesión.",
            login=True,
            timeout=930,
        )

    def accounts(self, choose):
        def receive(data):
            names = re.findall(r"Logged in to github\.com account (" + USER + r")\b", data)
            choose([name for name in names if name != self.login])

        self._run(["auth", "status", *HOST], receive, "No se pudieron consultar las cuentas.")

    def switch(self, name):
        self._run(
            ["auth", "switch", *HOST, "--user", name],
            lambda _: self.account(),
            "No se pudo cambiar de cuenta.",
            write=True,
        )

    def sign_out(self):
        def finished(_):
            self._clear_account()
            self.notice.emit(
                "Sesión cerrada en GitHub CLI. Actualizá para consultar otras cuentas.", False
            )

        self._run(
            ["auth", "logout", *HOST, "--user", self.login],
            finished,
            "No se pudo cerrar la sesión.",
            write=True,
        )

    def repositories(self, page=1):
        def received(data):
            rows = json.loads(data)
            if not isinstance(rows, list):
                raise TypeError
            items = [(row["full_name"], row["private"]) for row in rows if valid_repo(row["full_name"])]
            previous = self.repos if page > 1 else []
            self.repos = list(dict(previous + items).items())
            self.page, self.has_more = page, len(rows) == 100
            self.repositories_changed.emit()

        self._run(
            [
                *API,
                f"user/repos?sort=created&direction=desc&per_page=100&page={page}",
                "--jq",
                "map({full_name, private})",
            ],
            received,
            "No se pudieron listar los repositorios.",
        )

    def create(self, name, private):
        if not valid_name(name):
            self.fail("Nombre inválido. Usá letras, números, puntos, guiones o guiones bajos.")
            return

        def created(data):
            repo = json.loads(data)["full_name"]
            if not valid_repo(repo):
                raise ValueError
            self.repos.insert(0, (repo, private))
            self.repositories_changed.emit()
            self.notice.emit(f"Se creó {repo}. Usá Vincular para conectarlo al proyecto.", False)

        self.account(
            lambda: self._run(
                [
                    *API,
                    "user/repos",
                    "-X",
                    "POST",
                    "-f",
                    "name=" + name,
                    "-F",
                    "private=" + str(private).lower(),
                    "--jq",
                    "{full_name}",
                ],
                created,
                "No se pudo crear el repositorio.",
                write=True,
            )
        )

    def refresh_project(self, then=None):
        self.current_branch = ""
        self.branches, self.remotes = {}, {}
        self.project_changed.emit()
        if not self.git.is_repo():
            if then:
                then()
            return

        def remotes(data):
            self.remotes = push_targets(data)
            self.project_changed.emit()
            if then:
                then()

        def branches(data):
            for line in data.splitlines():
                active, name, oid, upstream = line.split("\t")
                self.branches[name] = (oid, upstream)
                if active == "*":
                    self.current_branch = name
            self._run(["remote", "-v"], remotes, "No se pudieron consultar los remotos.", git=True)

        self._run(
            [
                "for-each-ref",
                "--format=%(HEAD)%09%(refname:strip=2)%09%(objectname)%09%(upstream:remotename)",
                "refs/heads/",
            ],
            branches,
            "No se pudieron leer las ramas del proyecto.",
            git=True,
        )

    def _changed(self, message, remote, branch=""):
        self.notice.emit(message, False)
        self.git_changed.emit()
        self.refresh_project(lambda: self.destination.emit(remote, branch))

    def link(self, name, repo):
        if not valid_repo(repo) or not REMOTE.fullmatch(name) or name in self.remotes:
            self.fail("Elegí un nombre de remoto nuevo y válido.")
            return

        def add(_):
            self._run(
                ["remote", "add", name, HTTPS + repo + ".git"],
                lambda _: self._changed(f"{repo} vinculado como {name}.", name),
                "No se pudo agregar el remoto. Revisá si ya existe.",
                git=True,
                write=True,
            )

        if self.git.is_repo():
            add("")
        else:
            self._run(
                ["init", "-b", "main"],
                add,
                "No se pudo iniciar Git en la carpeta.",
                git=True,
                write=True,
            )

    def push(self, remote, branch, confirm):
        repo = self.remotes.get(remote)
        oid, tracking = self.branches.get(branch, ("", ""))
        if not repo or not oid:
            self.fail("Elegí un remoto de GitHub y una rama con commits.")
            return

        ref = "refs/heads/" + branch

        def ready(data):
            urls = data.splitlines()
            if len(urls) != 1 or not urls[0].startswith(HTTPS) or github_repo(urls[0]) != repo:
                self.fail("El destino cambió o tiene varias URL. Actualizá el panel.")
                return
            upstream = [] if tracking else ["--set-upstream"]
            self._run(
                [
                    *GIT_OPTIONS,
                    "-c",
                    f"remote.{remote}.mirror=false",
                    "push",
                    "--porcelain",
                    "--no-follow-tags",
                    "--recurse-submodules=no",
                    *upstream,
                    "--",
                    remote,
                    f"{ref}:{ref}",
                ],
                lambda _: self._changed(f"Push completado en {repo} · {branch}.", remote, branch),
                "Falló el push. Revisá los permisos y la rama remota.",
                git=True,
                write=True,
                timeout=180,
            )

        def check(data):
            if data.strip() != oid:
                self.fail("Cambió la rama o el último commit. Actualizá el panel.")
                return
            self._run(
                [*GIT_OPTIONS, "remote", "get-url", "--push", "--all", remote],
                ready,
                "No se pudo verificar el destino.",
                git=True,
            )

        if confirm(self.login, repo, branch, oid):
            self.account(
                lambda: self._run(
                    ["rev-parse", "--verify", ref],
                    check,
                    "No se pudo verificar el último commit.",
                    git=True,
                )
            )

    def clone(self, repo, folder):
        if not valid_repo(repo):
            return
        target = Path(folder).resolve() / repo.split("/")[1]
        if target.exists() or target.is_symlink():
            self.fail("La carpeta de destino ya existe. Elegí otra ubicación.")
            return
        self.account(
            lambda: self._run(
                [*GIT_OPTIONS, "clone", "--", HTTPS + repo + ".git", str(target)],
                lambda _: self.cloned.emit(str(target)),
                "No se pudo clonar el repositorio.",
                git=True,
                write=True,
                timeout=300,
            )
        )

    def setup_terminal(self):
        self._run(
            ["auth", "setup-git", *HOST],
            lambda _: self.notice.emit("Git ahora usa GitHub CLI para github.com por HTTPS.", False),
            "No se pudo configurar Git para la terminal.",
            write=True,
        )

    def set_author(self):
        name = self.login
        email = f"{self.user_id}+{name}@users.noreply.github.com"

        def save_email(_):
            self._run(
                ["config", "--local", "user.email", email],
                lambda _: self.notice.emit(f"Autor configurado para este proyecto · {email}", False),
                "Se guardó el nombre pero falló el correo de Git.",
                git=True,
                write=True,
            )

        self._run(
            ["config", "--local", "user.name", name],
            save_email,
            "No se pudo configurar el autor de Git.",
            git=True,
            write=True,
        )
