"""Context-sensitive Dockerfile suggestions and project-based build recipes."""

import ast
import json
import os
import re
import sys
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

from core.config import IGNORED_DIRS

INSTRUCTIONS = [
    "ADD",
    "ARG",
    "CMD",
    "COPY",
    "ENTRYPOINT",
    "ENV",
    "EXPOSE",
    "FROM",
    "HEALTHCHECK",
    "LABEL",
    "ONBUILD",
    "RUN",
    "SHELL",
    "STOPSIGNAL",
    "USER",
    "VOLUME",
    "WORKDIR",
]
FLAGS = {
    "ADD": "--chown= --chmod= --checksum= --link --keep-git-dir=true --exclude=",
    "COPY": "--from= --chown= --chmod= --link --parents --exclude=",
    "FROM": "--platform=",
    "RUN": "--mount= --network= --security=",
    "HEALTHCHECK": "--interval= --timeout= --start-period= --start-interval= --retries= CMD NONE",
}


def suggestions(before: str, line: str, root: Path):
    """Return the typed prefix and replacements appropriate at the caret."""
    token = re.search(r"\S*$", line).group()
    # Continue the logical instruction for common backslash-wrapped builds.
    while before.rstrip().endswith("\\"):
        before, _, prior = before.rstrip().rpartition("\n")
        line = prior.rstrip()[:-1] + " " + line.lstrip()
    parts = line.lstrip().split()
    op = parts[0].upper() if parts else ""
    stages = re.findall(r"(?im)^\s*FROM\s+[^\n]+?\s+AS\s+([\w.-]+)\s*$", before)
    if line.lstrip().startswith("#"):
        options = (
            ["syntax=docker/dockerfile:1", "escape=", "check="]
            if line.lstrip().startswith("# ")
            else []
        )
    elif not parts or (len(parts) == 1 and token):
        options = INSTRUCTIONS
    elif op == "COPY" and token.startswith("--from="):
        options = ["--from=" + stage for stage in stages]
    elif token.startswith("$"):
        names = re.findall(r"(?im)^\s*(?:ARG|ENV)\s+([A-Za-z_]\w*)", before)
        options = [
            ("${" + name + "}" if token.startswith("${") else "$" + name)
            for name in names
        ]
    elif token.startswith("-") or op == "HEALTHCHECK":
        options = FLAGS.get(op, "").split()
    elif op == "FROM":
        options = stages + [
            "alpine",
            "python",
            "node",
            "rust",
            "golang",
            "debian",
            "scratch",
            "--platform=",
        ]
        if len(parts) >= 2 and (len(parts) > 2 or not token):
            options = ["AS"]
    elif op in ("COPY", "ADD"):
        options = FLAGS[op].split()
        parent, _, partial = token.rpartition("/")
        base = (root / parent).resolve()
        if base.is_relative_to(root.resolve()):
            try:
                for path in base.iterdir():
                    if path.name not in IGNORED_DIRS and path.name.startswith(partial):
                        options.append(
                            (parent + "/" if parent else "")
                            + path.name
                            + ("/" if path.is_dir() else "")
                        )
            except OSError:
                pass
    elif op == "ONBUILD":
        options = [word for word in INSTRUCTIONS if word not in ("FROM", "ONBUILD")]
    else:
        options = FLAGS.get(op, "").split()
    return token, sorted(
        {s for s in options if s.lower().startswith(token.lower()) and s != token}
    )


def project_files(root):
    for directory, dirs, files in os.walk(root):
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in IGNORED_DIRS and d not in ("target", "vendor", ".tox")
        )
        yield from (Path(directory) / name for name in sorted(files))


def services(files):
    roots = {}
    for file in files:
        for kind, markers in (
            (
                "Python",
                (
                    "pyproject.toml",
                    "requirements.txt",
                    "main.py",
                    "app.py",
                    "manage.py",
                ),
            ),
            ("Node", ("package.json",)),
            ("Rust", ("Cargo.toml",)),
            ("Go", ("go.mod",)),
        ):
            if file.name in markers:
                roots[(file.parent, kind)] = None
    if not roots:
        roots.update(((p.parent, "Python"), None) for p in files if p.suffix == ".py")
    return sorted(roots)


def recipe(root, service, kind, files):
    """Generate only from identifiable build and entry-point conventions."""
    names = {p.name for p in files if p.parent == service}
    relative = service.relative_to(root).as_posix()
    work = "/app" if relative == "." else "/app/" + relative
    if re.search(r"[^\w ./-]", work):
        raise ValueError(
            "Esta ruta requiere un WORKDIR personalizado. Editá el Dockerfile manualmente."
        )
    steps = ["WORKDIR /app", "COPY . ."]
    if relative != ".":
        steps.append("WORKDIR " + work)

    if kind == "Python":
        base, cmd = python_image(service, names, files, steps, work)
    elif kind == "Node":
        base, cmd = node_image(service, names, files, steps)
    elif kind == "Rust":
        base, cmd = rust_image(service, names, files, steps)
    elif kind == "Go":
        base, cmd = go_image(service, files, steps)
    else:
        raise ValueError(f"Tipo de servicio desconocido: {kind}")
    return "\n".join(["FROM " + base, *steps, "CMD " + json.dumps(cmd), ""])


def python_image(service, names, files, steps, work):
    base = "python:3.12-slim"
    meta = {}
    if "pyproject.toml" in names:
        meta = tomllib.loads((service / "pyproject.toml").read_text())
    version = (
        (service / ".python-version").read_text().strip()
        if ".python-version" in names
        else ""
    )
    if not version:
        match = re.search(
            r"(?:>=|==|~=)\s*(3\.\d+)",
            meta.get("project", {}).get("requires-python", ""),
        )
        version = match[1] if match else ""
    if re.fullmatch(r"3\.\d+(?:\.\d+)?", version):
        base = "python:" + version + "-slim"
    entry = next((n for n in ("main.py", "app.py") if n in names), None)
    if not entry:
        scripts_here = sorted(
            n for n in names if n.endswith(".py") and n not in ("manage.py", "setup.py")
        )
        if len(scripts_here) == 1:
            entry = scripts_here[0]
    if "uv.lock" in names:
        steps += [
            "COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv",
            "RUN uv sync --frozen --no-dev",
            f'ENV PATH="{work}/.venv/bin:$PATH"',
        ]
    elif "requirements.txt" in names:
        steps.append("RUN pip install --no-cache-dir -r requirements.txt")
    elif "poetry.lock" in names or "Pipfile.lock" in names:
        raise ValueError(
            "Este proyecto requiere un flujo de instalación específico para su lockfile."
        )
    elif meta:
        project = meta.get("project", {})
        if entry and project.get("dependencies") and not project.get("dynamic"):
            deps = list(project["dependencies"])
            # Source-based applications may declare their GUI bindings as wheel extras.
            if "wheels" in project.get("optional-dependencies", {}):
                deps.extend(project["optional-dependencies"]["wheels"])
            steps.append(
                "RUN "
                + json.dumps(
                    ["python", "-m", "pip", "install", "--no-cache-dir", *deps]
                )
            )
        else:
            steps.append("RUN pip install --no-cache-dir .")
    scripts = meta.get("project", {}).get("scripts", {})
    if entry:
        cmd = ["python", "-u", entry]
    elif len(scripts) == 1 and "requirements.txt" not in names:
        cmd = [next(iter(scripts))]
    elif "manage.py" in names:
        cmd = ["python", "manage.py", "runserver", "0.0.0.0:8000"]
        steps.append("EXPOSE 8000")
    else:
        raise ValueError("No se pudo determinar el comando de inicio Python.")
    if entry and not meta and "requirements.txt" not in names:
        local = {p.stem for p in files if p.suffix == ".py"} | {
            p.parent.name for p in files
        }
        imports = set()
        for path in files:
            if (
                path.is_relative_to(service)
                and path.suffix == ".py"
                and not path.is_symlink()
            ):
                for node in ast.walk(ast.parse(path.read_bytes())):
                    if isinstance(node, ast.Import):
                        imports.update(alias.name.split(".")[0] for alias in node.names)
                    elif (
                        isinstance(node, ast.ImportFrom)
                        and not node.level
                        and node.module
                    ):
                        imports.add(node.module.split(".")[0])
        missing = imports - sys.stdlib_module_names - local
        if missing:
            raise ValueError(
                "Falta declarar dependencias Python para: " + ", ".join(sorted(missing))
            )
    return base, cmd


def node_image(service, names, files, steps):
    pkg = json.loads((service / "package.json").read_text())
    version = str(pkg.get("engines", {}).get("node", ""))
    major = re.fullmatch(r"[~^v]?(\d+)(?:\.[\dx*]+){0,2}", version)
    base = f"node:{major[1] if major else '22'}-slim"
    pm = "npm"
    if "pnpm-lock.yaml" in names or "yarn.lock" in names:
        pm = "pnpm" if "pnpm-lock.yaml" in names else "yarn"
        flag = (
            "--immutable"
            if pm == "yarn" and ".yarnrc.yml" in names
            else "--frozen-lockfile"
        )
        steps += ["RUN corepack enable", f"RUN {pm} install {flag}"]
    else:
        steps.append(
            "RUN npm ci"
            if names & {"package-lock.json", "npm-shrinkwrap.json"}
            else "RUN npm install"
        )
    scripts = pkg.get("scripts", {})
    if "build" in scripts:
        steps.append(f"RUN {pm} run build")
    if "start" in scripts:
        cmd = [pm, "start"]
    else:
        entry = pkg.get("main", "index.js")
        if not isinstance(entry, str) or (service / entry) not in files:
            raise ValueError(
                "Falta un script start o un punto de entrada Node identificable."
            )
        cmd = ["node", entry]
    return base, cmd


def rust_image(service, names, files, steps):
    manifest = tomllib.loads((service / "Cargo.toml").read_text())
    package = manifest.get("package", {})
    binaries = {b["name"] for b in manifest.get("bin", [])}
    if service / "src/main.rs" in files and package.get("name"):
        binaries.add(package["name"])
    for path in files:
        if path.parent == service / "src/bin" and path.suffix == ".rs":
            binaries.add(path.stem)
    binary = package.get("default-run") or (
        next(iter(binaries)) if len(binaries) == 1 else None
    )
    if not binary or not re.fullmatch(r"[\w-]+", binary):
        raise ValueError(
            "Se necesita un binario Cargo identificable o la clave default-run."
        )
    base = "rust:1"
    steps.append(
        "RUN CARGO_TARGET_DIR=/tmp/pymint-target cargo build --release --bin "
        + binary
        + (" --locked" if "Cargo.lock" in names else "")
        + " && cp /tmp/pymint-target/release/"
        + binary
        + " /usr/local/bin/app"
    )
    cmd = ["/usr/local/bin/app"]
    return base, cmd


def go_image(service, files, steps):
    manifest = (service / "go.mod").read_text()
    version = re.search(r"(?m)^go (\d+\.\d+(?:\.\d+)?)$", manifest)
    base = "golang:" + (version[1] if version else "latest")
    mains = {
        p.parent
        for p in files
        if p.suffix == ".go"
        and p.is_relative_to(service)
        and not p.is_symlink()
        and re.search(rb"(?m)^package main\s*$", p.read_bytes())
    }
    if len(mains) != 1:
        raise ValueError("Se necesita un único paquete main de Go.")
    target = "./" + mains.pop().relative_to(service).as_posix()
    steps += [
        "RUN go mod download",
        "RUN " + json.dumps(["go", "build", "-o", "/usr/local/bin/app", target]),
    ]
    cmd = ["/usr/local/bin/app"]
    return base, cmd
