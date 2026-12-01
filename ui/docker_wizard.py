"""Offer manual editing or a reviewable Dockerfile and image build."""

from pathlib import Path

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QVBoxLayout,
)

from core.docker import TEMPLATES, docker_command
from core.docker_authoring import project_files, recipe, services


def offer_dockerfile(window, path):
    choice = QMessageBox(window)
    choice.setWindowTitle("Preparar Dockerfile")
    choice.setText(f"¿Cómo querés editar {path.name}?")
    choice.setInformativeText(
        "En modo manual podés usar el autocompletado. Analizar proyecto guarda los archivos modificados y propone una receta."
    )
    generate = choice.addButton("Analizar proyecto", QMessageBox.ButtonRole.AcceptRole)
    manual = choice.addButton("Editar manualmente", QMessageBox.ButtonRole.RejectRole)
    choice.setDefaultButton(manual)
    choice.exec()
    editor = window.editor_tabs.open_file(str(path))
    if editor is None or choice.clickedButton() != generate:
        return
    if window.terminal_panel.run_is_active():
        window.set_status_message(
            "Detené la ejecución actual antes de construir la imagen."
        )
        return
    if not window.editor_tabs.save_all():
        return
    root = Path(window.project_dir).resolve()
    if not path.is_relative_to(root):
        root = path.parent
    try:
        files = [p for p in project_files(root) if not p.is_symlink()]
        targets = services(files)
        if not targets:
            raise ValueError(
                "No se reconoció un proyecto Python, Node, Rust o Go con punto de entrada."
            )
        target = targets[0]
        if len(targets) > 1:
            labels = [
                f"{directory.relative_to(root)} · {kind}" for directory, kind in targets
            ]
            selected, ok = QInputDialog.getItem(
                window, "Imagen Docker", "Servicio a empaquetar", labels, 0, False
            )
            if not ok:
                return
            target = targets[labels.index(selected)]
        proposed = recipe(root, *target, files)
        argv, cwd = docker_command(path, root, "build")
    except (
        OSError,
        ValueError,
        SyntaxError,
        KeyError,
        TypeError,
        AttributeError,
    ) as error:
        QMessageBox.information(window, "Generación de Dockerfile", str(error))
        return

    dialog = QDialog(window)
    dialog.setWindowTitle("Revisar Dockerfile")
    layout = QVBoxLayout(dialog)
    location = QLabel(
        f"Se guardará {path.name} y se construirá la imagen desde {root}."
    )
    location.setWordWrap(True)
    layout.addWidget(location)
    preview = QPlainTextEdit(proposed)
    layout.addWidget(preview)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
    buttons.addButton("Guardar y construir", QDialogButtonBox.ButtonRole.AcceptRole)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    dialog.resize(700, 420)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return
    try:
        with (root / ".dockerignore").open("x", encoding="utf8") as stream:
            stream.write(TEMPLATES[".dockerignore"])
    except FileExistsError:
        pass
    except OSError as error:
        QMessageBox.warning(window, "Error al preparar el contexto", str(error))
        return
    editor.selectAll()
    editor.replaceSelectedText(preview.toPlainText())
    if window.editor_tabs.save_file(str(path)):
        window._start_run(argv, cwd, path.name)
