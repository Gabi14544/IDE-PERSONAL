"""Exercise GitHub UI with a local gh fixture and real, isolated Git repositories."""

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt6.QtCore import QSettings
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QInputDialog

from core.config import settings
from core.github import error_message, github_repo, push_targets, valid_repo
from ui.main_window import MainWindow

app = QApplication.instance() or QApplication([])

GH = """#!/usr/bin/env python3
import os, sys, json, time
from pathlib import Path
root = Path(__file__).parent
args = sys.argv[1:]
assert 'GH_TOKEN' not in os.environ and 'GITHUB_TOKEN' not in os.environ
with (root / 'calls').open('a') as f:
    print(json.dumps(args),file=f)
account = root / 'account'
if args[:2] == ['auth','login']:
    print('! First copy your one-time code: ABCD-1234',file=sys.stderr,flush=True)
    while not (root/'allow').exists():
        time.sleep(.02)
    account.write_text('maria')
elif args[:2] == ['auth','logout']:
    account.unlink()
elif args[:2] == ['auth','status']:
    print('Logged in to github.com account maria (keyring)')
    print('Logged in to github.com account pruebas (keyring)')
elif args[:2] == ['auth','switch']:
    account.write_text(args[-1])
elif args[:2] == ['auth','setup-git']:
    pass
elif not account.exists():
    sys.exit('Run gh auth login (sensitive-url)')
elif 'user' in args:
    print(json.dumps({'login':account.read_text(), 'id':123}))
elif 'user/repos' in args:
    assert 'private=true' in args
    print(json.dumps({'full_name':account.read_text()+'/'+next(a[5:] for a in args if a.startswith('name='))}))
elif any(x.startswith('user/repos?') for x in args):
    print(json.dumps([{'full_name':account.read_text()+'/'+repo,'private':i%2==0}
                      for i,repo in enumerate(['portal','calculadora','notas','tienda','api'])]))
else:
    sys.exit('unexpected arguments')
"""

# Redirect only the transport in the isolated test process. Never contact GitHub.
GIT = """#!/usr/bin/env python3
import os, sys, json
from pathlib import Path
root = Path(__file__).parent
args = sys.argv[1:]
if 'push' in args or 'clone' in args:
    assert os.environ['GIT_ALLOW_PROTOCOL']=='https'
    assert os.environ['GIT_TERMINAL_PROMPT']=='0'
    assert 'credential.https://github.com.helper=!gh auth git-credential' in args
    with (root / 'transport').open('a') as f:
        print(json.dumps(args),file=f)
    os.environ['GIT_ALLOW_PROTOCOL']='file'
    args = ['-c','url.'+(root/'bare.git').as_uri()+'.insteadOf=https://github.com/maria/portal.git'] + args
os.execv(os.environ['TEST_GIT'], ['git']+args)
"""


class RemoteTests(unittest.TestCase):
    def test_remote_validation(self):
        for url in (
            "https://github.com/org/proyecto.git",
            "git@github.com:org/proyecto.git",
            "ssh://git@github.com/org/proyecto",
        ):
            self.assertEqual(github_repo(url), "org/proyecto")
        for url in (
            "https://user:secret@github.com/org/repo",
            "https://github.com.invalid/org/repo",
            "https://github.com/org/repo?token=secret",
            "file:///tmp/repo",
            "https://github.com/org/..",
        ):
            self.assertFalse(github_repo(url))
        urls = (
            "origin\thttps://github.com/org/first (push)\norigin\thttps://github.com/org/second (push)\n"
        )
        self.assertEqual(push_targets(urls), {"origin": ""})
        self.assertFalse(valid_repo("org/../other"))
        self.assertNotIn("secret", error_message("fatal https://user:secret@github.com", "Error"))


class GitHubTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = self.root / "portal"
        self.project.mkdir()
        self.real_git = shutil.which("git")
        for name, script in [("gh", GH), ("git-test", GIT)]:
            binary = self.root / name
            binary.write_text(script)
            binary.chmod(0o700)
        env = patch.dict(
            os.environ,
            PATH=str(self.root) + os.pathsep + os.environ["PATH"],
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GH_TOKEN="ignored",
            TEST_GIT=self.real_git,
        )
        env.start()
        self.addCleanup(env.stop)
        store = QSettings(str(self.root / "test.ini"), QSettings.Format.IniFormat)
        store.setValue("git_path", str(self.root / "git-test"))
        config = patch.object(settings, "_settings", store)
        config.start()
        self.addCleanup(config.stop)
        self.window = MainWindow(str(self.project))
        self.window.resize(1366, 768)
        self.window.show()
        self.panel = self.window.github_panel
        self.client = self.panel.client
        app.processEvents()
        self.assertFalse((self.root / "calls").exists())

    def tearDown(self):
        self.idle()
        terminal = self.window.terminal_panel.current_terminal()
        self.window.close()
        self.wait(lambda: not terminal or not terminal.pid)
        self.window.deleteLater()
        app.processEvents()

    def wait(self, check):
        deadline = time.monotonic() + 8
        while not check() and time.monotonic() < deadline:
            QTest.qWait(15)
        self.assertTrue(check(), self.panel.message.text())

    def idle(self):
        self.wait(lambda: not self.client.busy and not self.window.git_manager._active_processes)

    def git(self, *args):
        return subprocess.check_output([self.real_git, *args], cwd=self.project, text=True).strip()

    def show_account(self):
        (self.root / "account").write_text("maria")
        self.window.github_button.click()
        self.idle()
        self.assertEqual(self.client.login, "maria", self.panel.message.text())

    def test_login_cancel_switch_and_logout(self):
        self.window.github_button.click()
        self.idle()
        self.assertFalse(self.client.login)
        self.assertNotIn("sensitive-url", self.panel.message.text())
        self.panel.sign_in.click()
        self.wait(lambda: self.panel.code.text() == "ABCD-1234")
        self.panel.cancel_btn.click()
        self.assertFalse(self.panel.code.text())
        self.panel.sign_in.click()
        self.wait(lambda: self.panel.code.text() == "ABCD-1234")
        (self.root / "allow").touch()
        self.idle()
        self.assertEqual(self.client.login, "maria")
        self.assertFalse(self.panel.code.text())
        self.assertNotIn("ABCD-1234", (self.root / "test.ini").read_text())
        with patch.object(QInputDialog, "getItem", return_value=("pruebas", True)):
            self.panel.switch.click()
            self.idle()
        self.assertEqual(self.panel.selected(), "pruebas/portal")
        with patch("ui.github_panel.ask", return_value=True):
            self.panel.logout.click()
            self.idle()
        self.assertFalse(self.client.login)
        self.assertEqual(self.panel.repos.topLevelItemCount(), 0)
        self.assertFalse(self.panel.push_btn.isEnabled())

    def test_create_link_and_change_project(self):
        self.show_account()
        self.panel.search.setText("notas")
        self.assertEqual(self.panel.selected(), "maria/notas")
        self.client.create("nuevo", True)
        self.idle()
        self.assertEqual(self.panel.selected(), "maria/nuevo")
        with patch.object(QInputDialog, "getText", return_value=("origin", True)):
            self.panel.link_btn.click()
            self.idle()
        self.assertEqual(self.git("remote", "get-url", "origin"), "https://github.com/maria/nuevo.git")
        self.assertFalse(self.panel.push_btn.isEnabled())
        self.assertFalse((self.root / "transport").exists())
        with patch("ui.github_panel.ask", return_value=True):
            self.panel.author.click()
            self.idle()
        self.assertEqual(self.git("config", "user.email"), "123+maria@users.noreply.github.com")
        self.panel.commit_btn.click()
        self.idle()
        self.assertTrue(self.window.git_panel.isVisible())
        self.assertEqual(self.window.git_panel.pages.currentIndex(), 1)
        self.window.git_panel.github_button.click()
        self.idle()
        other = self.root / "otro"
        other.mkdir()
        self.window.set_project_directory(str(other))
        self.idle()
        self.assertFalse(self.client.remotes)
        self.assertEqual(self.panel.user.text(), "@maria")
        calls = [json.loads(line) for line in (self.root / "calls").read_text().splitlines()]
        self.assertNotIn(["auth", "login"], [cmd[:2] for cmd in calls])

    def prepare_repo(self):
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Local")
        self.git("config", "user.email", "test@example.invalid")
        self.git("commit", "-qm", "Base", "--allow-empty")
        self.git("branch", "feature/pruebas")
        self.git("commit", "-qm", "Next", "--allow-empty")
        self.git("remote", "add", "origin", "https://github.com/maria/portal.git")
        self.git("remote", "add", "equipo", "git@github.com:org/otro.git")
        self.git("init", "-q", "--bare", "-b", "main", str(self.root / "bare.git"))

    def test_setup_terminal_is_optional(self):
        self.show_account()
        with patch("ui.github_panel.ask", return_value=False):
            self.panel.terminal.click()
        self.assertNotIn("setup-git", (self.root / "calls").read_text())
        with patch("ui.github_panel.ask", return_value=True):
            self.panel.terminal.click()
            self.idle()
        args = json.loads((self.root / "calls").read_text().splitlines()[-1])
        self.assertEqual(args, ["auth", "setup-git", "--hostname", "github.com"])

    def test_ssh_alias_and_new_remote_selection(self):
        self.prepare_repo()
        self.show_account()
        self.assertEqual(self.client.remotes["equipo"], "org/otro")
        self.client.link("nuevo", "maria/notas")
        self.idle()
        self.assertEqual(self.panel.remote.currentData(), "nuevo")
        self.assertEqual(self.git("remote", "get-url", "origin"), "https://github.com/maria/portal.git")
        self.git("commit", "--allow-empty", "-qm", "Cambio externo")
        self.client.push("origin", "main", lambda *_: True)
        self.idle()
        self.assertIn("último commit", self.panel.message.text())
        self.assertFalse((self.root / "transport").exists())

    def test_push_and_clone_local_transport(self):
        self.prepare_repo()
        self.show_account()
        self.assertTrue(self.panel.push_btn.isEnabled(), self.panel.message.text())
        self.assertEqual(self.panel.remote.currentData(), "origin")
        self.panel.branch.setCurrentIndex(self.panel.branch.findData("feature/pruebas"))
        self.window.apply_theme("Brisa oscuro")
        with patch("ui.github_panel.ask", return_value=False):
            self.panel.push_btn.click()
        self.assertFalse((self.root / "transport").exists())
        with patch("ui.github_panel.ask", return_value=True):
            self.panel.push_btn.click()
            self.idle()
        self.assertIn("Push completado", self.panel.message.text())
        cmd = json.loads((self.root / "transport").read_text())
        self.assertNotIn("--force", cmd)
        self.assertEqual(self.panel.branch.currentData(), "feature/pruebas")
        self.assertEqual(self.git("branch", "--show-current"), "main")
        self.assertEqual(
            self.git("--git-dir=../bare.git", "rev-parse", "refs/heads/feature/pruebas"),
            self.git("rev-parse", "feature/pruebas"),
        )
        self.assertEqual(self.git("config", "branch.feature/pruebas.remote"), "origin")
        copies = self.root / "clones"
        copies.mkdir()
        self.client.clone("maria/portal", copies)
        self.idle()
        self.assertEqual(self.window.project_dir, str(copies / "portal"))
        self.assertTrue((copies / "portal" / ".git").is_dir())

    def test_stale_remote_or_account_blocks_push(self):
        self.prepare_repo()
        self.show_account()
        self.git("remote", "set-url", "--push", "origin", "https://github.com/maria/otro.git")
        self.client.push("origin", "main", lambda *_: True)
        self.idle()
        self.assertIn("destino cambió", self.panel.message.text())
        (self.root / "account").write_text("pruebas")
        self.client.push("equipo", "main", lambda *_: True)
        self.idle()
        self.assertIn("Cambió la cuenta", self.panel.message.text())
        self.assertFalse((self.root / "transport").exists())
