"""Inicialização da bancada pelo mecanismo real do FreeCAD (sem __file__).

O FreeCAD executa ``InitGui.py`` num namespace onde ``__file__`` não existe.
Este teste reproduz esse carregamento e garante que:

* não ocorre ``NameError``;
* a pasta da instalação correta vai para o início do ``sys.path``;
* caminhos de backups/instalações antigas são descartados;
* a bancada é registrada via ``Gui.addWorkbench``.
"""
import sys
import types
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
INITGUI = RAIZ / 'InitGui.py'


class FakeConsole:
    def __init__(self):
        self.mensagens = []

    def PrintMessage(self, texto):
        self.mensagens.append(texto)

    def PrintError(self, texto):
        self.mensagens.append(texto)

    def PrintWarning(self, texto):
        self.mensagens.append(texto)


class FakeGui(types.ModuleType):
    def __init__(self):
        super().__init__('FreeCADGui')
        self.workbenches = []
        self.commands = {}

    def addWorkbench(self, workbench):
        self.workbenches.append(workbench)

    def addCommand(self, nome, comando):
        self.commands[nome] = comando

    def getMainWindow(self):
        return None


class InitGuiSemFileTests(unittest.TestCase):
    def _carregar(self, caminhos_antigos=()):
        """Executa InitGui.py como o FreeCAD faz: sem __file__, com Workbench injetado."""
        falso_gui = FakeGui()
        console = FakeConsole()
        falso_app = types.ModuleType('FreeCAD')
        falso_app.getUserAppDataDir = lambda: str(RAIZ.parent.parent)
        falso_app.Console = console

        salvos = {nome: sys.modules.get(nome)
                  for nome in ('FreeCAD', 'FreeCADGui')}
        sys.modules['FreeCAD'] = falso_app
        sys.modules['FreeCADGui'] = falso_gui
        caminho_original = list(sys.path)
        for antigo in caminhos_antigos:
            sys.path.insert(0, str(antigo))
        try:
            codigo = INITGUI.read_text(encoding='utf-8')
            # O carregador do FreeCAD usa globais e locais SEPARADOS e não define
            # __file__: reproduzimos exatamente isso (foi o que quebrou a 0.0.7).
            globais = {'Workbench': object, '__name__': 'InitGui', '__builtins__': __builtins__}
            locais = {}
            exec(compile(codigo, str(INITGUI), 'exec'), globais, locais)
            caminhos_apos = list(sys.path)
        finally:
            sys.path[:] = caminho_original
            for nome, modulo in salvos.items():
                if modulo is None:
                    sys.modules.pop(nome, None)
                else:
                    sys.modules[nome] = modulo
        return falso_gui, console, caminhos_apos

    def test_carrega_sem_file_e_registra_bancada(self):
        gui, _console, _caminhos = self._carregar()
        self.assertEqual(len(gui.workbenches), 1)
        self.assertEqual(gui.workbenches[0].MenuText, 'FreeEletroTech')

    def test_remove_caminho_de_backup_do_sys_path(self):
        backup = Path.home() / 'Documentos' / 'backups_freeeletrotech' / 'FreeEletroTech_backup_20261129-0809'
        if not backup.is_dir():
            self.skipTest('backup de referência não existe')
        original = list(sys.path)
        try:
            gui, _, caminhos = self._carregar(caminhos_antigos=[backup])
            _ = gui
        finally:
            sys.path[:] = original
        # a instalação correta fica na frente e o backup é removido
        self.assertEqual(caminhos[0], str(RAIZ))
        self.assertNotIn(str(backup), caminhos)

    def test_pasta_da_bancada_contem_o_pacote(self):
        globais = {'__name__': 'InitGui', '__builtins__': __builtins__}
        locais = {}
        codigo = INITGUI.read_text(encoding='utf-8')
        trecho = codigo.split('import FreeCADGui as Gui')[0]
        exec(compile(trecho, str(INITGUI), 'exec'), globais, locais)
        self.assertTrue((Path(locais['_pasta']) / 'freeeletrotech').is_dir())


if __name__ == '__main__':
    unittest.main()
