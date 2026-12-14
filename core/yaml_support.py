"""Local YAML assistance and a source-mapped view of GitHub Actions workflows."""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

LOADER = getattr(yaml, "CBaseLoader", yaml.BaseLoader)
YAML_SUFFIXES = (".yml", ".yaml")
KEYS = [
    "name",
    "version",
    "description",
    "enabled",
    "host",
    "port",
    "user",
    "password",
    "database",
    "environment",
    "server",
    "debug",
    "timeout",
    "retries",
    "paths",
    "labels",
    "services",
    "image",
    "build",
    "ports",
    "volumes",
    "networks",
    "command",
    "dependencies",
    "apiVersion",
    "kind",
    "metadata",
    "spec",
    "containers",
    "resources",
]
SERVICE_KEYS = [
    "build",
    "image",
    "container_name",
    "command",
    "entrypoint",
    "environment",
    "env_file",
    "ports",
    "volumes",
    "networks",
    "restart",
    "depends_on",
    "profiles",
    "healthcheck",
    "deploy",
    "working_dir",
    "labels",
    "expose",
    "secrets",
    "configs",
    "user",
    "platform",
    "pull_policy",
    "extra_hosts",
]
WORKFLOW_KEYS = [
    "name",
    "on",
    "jobs",
    "permissions",
    "env",
    "defaults",
    "concurrency",
    "runs-on",
    "needs",
    "steps",
    "uses",
    "run",
    "with",
    "if",
    "id",
    "strategy",
    "matrix",
    "timeout-minutes",
    "continue-on-error",
    "outputs",
    "shell",
]


def is_workflow(path: Path) -> bool:
    return path.suffix.lower() in YAML_SUFFIXES and path.parent.parts[-2:] in (
        (".github", "workflows"),
        (".github", "workflows-lab"),
    )


def is_actions(path: Path) -> bool:
    return is_workflow(path) or path.name.lower() in ("action.yml", "action.yaml")


def suggestions(path, before, line, after=""):
    """Return (typed token, replacements) even when the YAML is incomplete."""
    match = re.fullmatch(r" *(?:- +)?(?:([\w.-]+): +)?(\*?[\w.-]*)", line)
    if not match:
        return "", []
    key, prefix = match.groups()
    # Block scalars (scripts, README excerpts...) have their own language.
    indent = len(line) - len(line.lstrip())
    for previous in reversed(before.splitlines()):
        if previous.strip() and len(previous) - len(previous.lstrip()) < indent:
            if re.search(r"[|>][+-]?\s*(?:#.*)?$", previous):
                return "", []
            break

    if prefix.startswith("*"):
        choices = ["*" + name for name in re.findall(r"(?:^|\s)&([\w.-]+)", before)]
    elif key:
        choices = {
            "restart": ["always", "no", "on-failure", "unless-stopped"],
            "runs-on": ["ubuntu-latest", "macos-latest", "windows-latest", "self-hosted"],
        }.get(key, ["false", "null", "true"])
    else:
        keys = re.findall(r"(?m)^ *(?:- +)?([\w.-]+):(?:\s|$)", before + "\n" + after)
        if is_actions(path):
            keys.extend(WORKFLOW_KEYS)
        elif path.name.lower().startswith(("docker-compose.", "compose.", "docker-stack.")):
            keys.extend(
                SERVICE_KEYS
                if indent
                else ["services", "networks", "volumes", "secrets", "configs", "name"]
            )
        else:
            keys.extend(KEYS)
        suffix = "" if after.startswith(":") else ": "
        choices = [item + suffix for item in keys]
        if line.lstrip().startswith("- "):
            choices.extend(["true", "false", "null"])
    return prefix, sorted(
        {s for s in choices if s.casefold().startswith(prefix.casefold()) and s != prefix}
    )[:80]


def syntax_errors(text):
    """Check syntax only, without constructing YAML objects or executing tags."""
    try:
        for _ in yaml.parse(text, Loader=LOADER):
            pass
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        return [
            {
                "line": mark.line if mark else 0,
                "code": "YAML",
                "severity": "error",
                "message": getattr(error, "problem", None) or str(error),
            }
        ]
    return []


@dataclass(frozen=True)
class Job:
    key: str
    name: str
    line: int
    needs: tuple[str, ...]
    runner: str
    steps: tuple[tuple[str, int], ...]


def mapping(node):
    if isinstance(node, yaml.MappingNode):
        return {k.value: v for k, v in node.value if isinstance(k, yaml.ScalarNode)}
    return {}


def scalar(node):
    return node.value if isinstance(node, yaml.ScalarNode) else ""


def values(node):
    if isinstance(node, yaml.SequenceNode):
        return tuple(filter(None, map(scalar, node.value)))
    if isinstance(node, yaml.MappingNode):
        return tuple(mapping(node))
    return (scalar(node),) if scalar(node) else ()


def workflow(text):
    """Use YAML nodes for source locations. 'on' must stay a string, not a boolean."""
    doc = mapping(yaml.compose(text, Loader=LOADER))
    jobs = {}
    nodes = doc.get("jobs")
    if isinstance(nodes, yaml.MappingNode):
        for key, node in nodes.value:
            if not scalar(key):
                continue
            job = mapping(node)
            steps = []
            items = job.get("steps")
            if isinstance(items, yaml.SequenceNode):
                for item in items.value:
                    data = mapping(item)
                    title = next(
                        (scalar(data.get(k)) for k in ("name", "uses", "run") if scalar(data.get(k))),
                        "Paso",
                    )
                    steps.append((title, item.start_mark.line))
            runner = ", ".join(values(job.get("runs-on"))) or scalar(job.get("uses"))
            jobs[key.value] = Job(
                key.value,
                scalar(job.get("name")) or key.value,
                key.start_mark.line,
                values(job.get("needs")),
                runner,
                tuple(steps),
            )
    return scalar(doc.get("name")), values(doc.get("on")), jobs


def job_columns(jobs):
    """Place jobs after dependencies, preserving parallel jobs and malformed cycles."""
    remaining = set(jobs)
    columns = []
    while remaining:
        ready = [k for k in jobs if k in remaining and remaining.isdisjoint(jobs[k].needs)]
        if not ready:
            columns.append([k for k in jobs if k in remaining])
            break
        columns.append(ready)
        remaining.difference_update(ready)
    return columns
