"""Register the FreeEletroTech FreeCAD workbench and its QET editor."""

# ATENCAO: o FreeCAD executa este arquivo com globais e locais separados e SEM
# definir __file__. Nada de funcoes ou compreensoes aqui: apenas comandos simples,
# que resolvem nomes no escopo local do exec.

import os
import sys

_pasta = ""
try:
    _pasta = os.path.dirname(os.path.abspath(__file__))
except NameError:
    _pasta = ""
try:
    import FreeCAD as _fc
    if not _pasta or not os.path.isdir(os.path.join(_pasta, "freeeletrotech")):
        _pasta = os.path.join(_fc.getUserAppDataDir(), "Mod", "FreeEletroTech")
except Exception:
    pass

_restante = []
for _entrada in list(sys.path):
    _nome = os.path.basename(_entrada.rstrip(os.sep))
    # remove QUALQUER cópia homônima (inclui backups tipo "FreeEletroTech_backup_*")
    if _nome.startswith("FreeEletroTech") and os.path.abspath(_entrada) != os.path.abspath(_pasta):
        continue
    _restante.append(_entrada)
_final = []
for _p in _restante:
    if os.path.abspath(_p) != os.path.abspath(_pasta):
        _final.append(_p)
sys.path[:] = _final
if _pasta:
    sys.path.insert(0, _pasta)

for _nome_mod in list(sys.modules):
    if _nome_mod == "freeeletrotech" or _nome_mod.startswith("freeeletrotech."):
        _origem = getattr(sys.modules.get(_nome_mod), "__file__", "") or ""
        if _origem and _pasta and not os.path.abspath(_origem).startswith(os.path.abspath(_pasta)):
            del sys.modules[_nome_mod]

# Diagnóstico opcional do carregamento (ativo com UHRY_ELETRICA_DEBUG=1).
try:
    if os.environ.get("UHRY_ELETRICA_DEBUG") == "1":
        with open("/tmp/freeeletrotech_initgui.txt", "a", encoding="utf-8") as _arq:
            _arq.write("pasta=%s sys.path0=%s\n" % (_pasta, sys.path[0] if sys.path else ""))
except Exception:
    pass

import FreeCADGui as Gui


class FreeEletroTechWorkbench(Workbench):
    MenuText = "FreeEletroTech"
    ToolTip = "Esquemas elétricos e projetos QElectroTech — editor experimental"

    # FreeCAD may execute InitGui with independent global and local mappings.
    # Keep these imports in the class body so the icon resolves reliably.
    from os.path import join as _join
    import FreeCAD as _app
    Icon = _join(_app.getUserAppDataDir(), "Mod", "FreeEletroTech", "Resources",
                 "icons", "freeeletrotech.svg")

    def Initialize(self):
        from freeeletrotech.freecad_gui import register_commands
        register_commands(self.Icon)
        commands = ["FreeEletroTech_AbrirQET", "FreeEletroTech_ExportarPDF",
                    "FreeEletroTech_ExportarCSV"]
        self.appendToolbar("FreeEletroTech", commands)
        self.appendMenu("FreeEletroTech", commands)

    def Activated(self):
        # Diagnóstico: mostra qual cópia da bancada está realmente carregada.
        try:
            import freeeletrotech as _pacote
            import FreeCAD as _App
            _App.Console.PrintMessage(
                f"FreeEletroTech: módulo carregado de {_pacote.__file__}\n")
        except Exception:
            pass
        """Show the QET editor as a central FreeCAD document, with last QET."""
        # Defer until the Qt MDI document area is ready following workbench selection.
        try:
            from PySide import QtCore
        except ImportError:
            try:
                from PySide6 import QtCore
            except ImportError:
                from PySide2 import QtCore

        def open_editor():
            try:
                from freeeletrotech.freecad_gui import show_viewer
                show_viewer(ask_for_file=False)
            except Exception:
                import traceback
                import FreeCAD as App
                App.Console.PrintError(
                    "FreeEletroTech: falha ao abrir o editor automaticamente.\n"
                    + traceback.format_exc() + "\n"
                )

        QtCore.QTimer.singleShot(0, open_editor)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


Gui.addWorkbench(FreeEletroTechWorkbench())

# Diagnóstico opcional (UHRY_ELETRICA_DEBUG=1): confirma o registro da bancada.
try:
    if os.environ.get("UHRY_ELETRICA_DEBUG") == "1":
        with open("/tmp/freeeletrotech_initgui.txt", "a", encoding="utf-8") as _arq:
            _arq.write("registrada=1 sys.path0=%s\n" % (sys.path[0] if sys.path else ""))
except Exception:
    pass
