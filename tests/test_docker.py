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
            path = root / "ruta con espacios" / 'Dockerfile.$(dev)'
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
