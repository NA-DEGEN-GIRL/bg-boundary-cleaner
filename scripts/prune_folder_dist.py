from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist" / "BoundaryCleanerFolder"


UNUSED_FILES = [
    "_internal/PIL/_avif.cp313-win_amd64.pyd",
    "_internal/PySide6/Qt6OpenGL.dll",
    "_internal/PySide6/Qt6Pdf.dll",
    "_internal/PySide6/Qt6Qml.dll",
    "_internal/PySide6/Qt6QmlMeta.dll",
    "_internal/PySide6/Qt6QmlModels.dll",
    "_internal/PySide6/Qt6QmlWorkerScript.dll",
    "_internal/PySide6/Qt6Quick.dll",
    "_internal/PySide6/Qt6VirtualKeyboard.dll",
    "_internal/PySide6/QtNetwork.pyd",
    "_internal/PySide6/Qt6Network.dll",
    "_internal/PySide6/opengl32sw.dll",
    "_internal/PySide6/plugins/generic/qtuiotouchplugin.dll",
    "_internal/PySide6/plugins/iconengines/qsvgicon.dll",
    "_internal/PySide6/plugins/imageformats/qicns.dll",
    "_internal/PySide6/plugins/imageformats/qpdf.dll",
    "_internal/PySide6/plugins/imageformats/qsvg.dll",
    "_internal/PySide6/plugins/imageformats/qtga.dll",
    "_internal/PySide6/plugins/imageformats/qwbmp.dll",
    "_internal/PySide6/plugins/networkinformation/qnetworklistmanager.dll",
    "_internal/PySide6/plugins/platforminputcontexts/qtvirtualkeyboardplugin.dll",
    "_internal/PySide6/plugins/tls/qcertonlybackend.dll",
    "_internal/PySide6/plugins/tls/qopensslbackend.dll",
    "_internal/PySide6/plugins/tls/qschannelbackend.dll",
]


UNUSED_DIRS = [
    "_internal/PySide6/qml",
    "_internal/PySide6/translations",
]


def main() -> None:
    removed = 0
    for relative in UNUSED_FILES:
        path = DIST / relative
        if path.exists():
            removed += path.stat().st_size
            path.unlink()

    for relative in UNUSED_DIRS:
        path = DIST / relative
        if path.exists():
            for child in sorted(path.rglob("*"), reverse=True):
                if child.is_file():
                    removed += child.stat().st_size
                    child.unlink()
                elif child.is_dir():
                    child.rmdir()
            path.rmdir()

    print(f"Pruned {removed / 1024 / 1024:.1f} MB from folder build")


if __name__ == "__main__":
    main()
