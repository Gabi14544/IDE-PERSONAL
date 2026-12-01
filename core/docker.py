"""Docker project files and commands used by the editor and run menu."""

import hashlib
import shutil
from pathlib import Path


COMPOSE_FILES = ("compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml")
TEMPLATES = {
    "Dockerfile": 'FROM alpine:3.21\nWORKDIR /app\nCOPY . .\nCMD ["echo", "Hola desde Docker"]\n',
    ".dockerignore": ".git\n.venv\n__pycache__\n*.pyc\n.env\n.env.*\nnode_modules\n",
    "compose.yaml": "services:\n  app:\n    build: .\n",
}


def file_kind(name: str) -> str | None:
    name = name.lower()
    if name.endswith(".dockerignore"):
        return "ignore"
    if name == "dockerfile" or name.startswith("dockerfile.") or name.endswith(".dockerfile"):
        return "dockerfile"
    if name.startswith(("compose.", "docker-compose.")) and name.endswith((".yaml", ".yml")):
        return "compose"
    return None


def docker_command(path: Path, project: Path, action: str) -> tuple[list[str], str]:
    if not shutil.which("docker"):
        raise ValueError("Instalá Docker CLI y conectalo a Docker Engine para ejecutar el proyecto.")
    if not path.is_file():
        raise ValueError(f"No se encontró {path.name}. Abrí el archivo o crealo desde Docker.")
    if action in ("up", "down"):
        args = ["up", "--build"] if action == "up" else ["down"]
        return ["docker", "compose", "-f", str(path), *args], str(path.parent)

    context = project if path.is_relative_to(project) else path.parent
    tag = "pymint-local:" + hashlib.sha256(str(path).encode()).hexdigest()[:16]
    build = ["docker", "build", "-f", str(path), "-t", tag, str(context)]
    if action == "build":
        return build, str(context)
    # The image ID ties this run to this build even if another IDE retags the image.
    script = (
        'iid=$(mktemp) || exit 1\n'
        'trap \'rm -f -- "$iid"\' EXIT\n'
        'docker build --iidfile "$iid" -f "$1" -t "$2" "$3" || exit $?\n'
        'image=$(cat "$iid") || exit 1\n'
        'rm -f -- "$iid"\n'
        'exec docker run --rm -it "$image"'
    )
    return ["bash", "-c", script, "pymint-docker", str(path), tag, str(context)], str(context)
