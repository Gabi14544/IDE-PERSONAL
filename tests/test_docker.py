import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.docker import docker_command
from core.execution import command_for_file


class DockerCommandsTest(unittest.TestCase):
    @patch("core.docker.shutil.which", return_value="/usr/bin/docker")
    def test_nested_build_uses_project_context_and_literal_filename(self, _which):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "ruta con espacios" / "Dockerfile.$(dev)"
            path.parent.mkdir()
            path.touch()
            argv, cwd = docker_command(path, root, "build")
            self.assertEqual(cwd, directory)
            self.assertEqual(argv[argv.index("-f") + 1], str(path))
            self.assertEqual(argv[-1], directory)
            run, cwd = command_for_file(str(path), directory)
            self.assertIn(str(path), run[3:])
            self.assertNotIn(str(path), run[2])

    def test_ignore_file_explains_build_context(self):
        with self.assertRaisesRegex(ValueError, "Dockerfile"):
            command_for_file("Dockerfile.dev.dockerignore", ".")


class DockerAuthoringTest(unittest.TestCase):
    def test_contextual_completion(self):
        from core.docker_authoring import suggestions

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "requirements.txt").touch()
            before = "FROM alpine AS build\nARG VERSION=1\n"
            for line, item in [
                ("fro", "FROM"),
                ("COPY --from=bu", "--from=build"),
                ("COPY req", "requirements.txt"),
                ("RUN echo ${V", "${VERSION}"),
            ]:
                with self.subTest(line=line):
                    self.assertIn(item, suggestions(before, line, root)[1])
            self.assertFalse(suggestions(before, "# comentario", root)[1])

    def test_project_service_uses_lockfile_and_nested_workdir(self):
        from core.docker_authoring import project_files, recipe, services

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            service = root / "api"
            service.mkdir()
            (service / "package.json").write_text(
                '{"scripts":{"start":"node server.js"}}'
            )
            (service / "package-lock.json").touch()
            files = list(project_files(root))
            self.assertEqual(services(files), [(service, "Node")])
            content = recipe(root, service, "Node", files)
            for instruction in (
                "WORKDIR /app/api",
                "RUN npm ci",
                'CMD ["npm", "start"]',
            ):
                self.assertIn(instruction, content)

    def test_detect_compiled_entry_points(self):
        from core.docker_authoring import project_files, recipe

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Cargo.toml").write_text('[package]\nname = "example"\n')
            binary = root / "src/bin/worker.rs"
            binary.parent.mkdir(parents=True)
            binary.write_text("fn main() {}")
            self.assertIn(
                "--bin worker", recipe(root, root, "Rust", list(project_files(root)))
            )
            (root / "go.mod").write_text("module example\ngo 1.23\n")
            (root / "server.go").write_text("package main\nfunc main() {}")
            go = recipe(root, root, "Go", list(project_files(root)))
            self.assertIn("FROM golang:1.23", go)
            self.assertIn('CMD ["/usr/local/bin/app"]', go)
