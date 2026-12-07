"""Canvas do editor de símbolos: criar, mover e remover primitivas/terminais."""
import unittest

from freeeletrotech.symbols import Primitiva, SimboloNovo, TerminalSimbolo

try:
    from PySide6 import QtWidgets
    from freeeletrotech.symbolcanvas import CanvasSimbolo
    QT_OK = True
except Exception:       # pragma: no cover - ambiente sem Qt
    QT_OK = False


@unittest.skipUnless(QT_OK, 'PySide6/symbolcanvas indisponível')
class CanvasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

    def _canvas(self):
        canvas = CanvasSimbolo()
        canvas.resize(500, 350)
        canvas.definir_simbolo(SimboloNovo(
            nome='teste', largura=40, altura=40, hotspot_x=20, hotspot_y=20,
            primitivas=[], terminais=[]))
        return canvas

    def test_criar_primitivas(self):
        canvas = self._canvas()
        canvas.definir_ferramenta('linha')
        canvas._criar_primitiva((0, 0), (10, 10))
        canvas.definir_ferramenta('retangulo')
        canvas._criar_primitiva((4, 4), (14, 12))
        canvas.definir_ferramenta('circulo')
        canvas._criar_primitiva((0, 0), (8, 0))
        tipos = [p.tipo for p in canvas.simbolo.primitivas]
        self.assertEqual(tipos, ['line', 'rect', 'circle'])
        self.assertEqual(canvas.simbolo.primitivas[1].x2, 10)   # largura = |x2-x1|
        self.assertEqual(canvas.simbolo.primitivas[2].x2, 8)    # diâmetro

    def test_grade_ajusta_coordenadas(self):
        canvas = self._canvas()
        canvas.grade = 5
        self.assertEqual(canvas._ajustar(7.4), 5.0)
        self.assertEqual(canvas._ajustar(12.6), 15.0)

    def test_mover_e_remover(self):
        canvas = self._canvas()
        canvas.simbolo.terminais.append(TerminalSimbolo(0, -20, 'n'))
        canvas.simbolo.terminais.append(TerminalSimbolo(0, 20, 's'))
        canvas.simbolo.primitivas.append(Primitiva('line', 0, -10, 0, 10))
        canvas.atualizar()
        self.assertGreater(len(canvas.cena.items()), 5)   # grade + eixos + desenho
        # mover terminal
        canvas.simbolo.terminais[0].x = 5
        canvas.atualizar()
        self.assertEqual(canvas.simbolo.terminais[0].x, 5)
        # remover a primitiva selecionada
        canvas._selecionado = ('primitiva', 0)
        self.assertTrue(canvas.remover_selecionado())
        self.assertEqual(canvas.simbolo.primitivas, [])
        # remover terminal
        canvas._selecionado = ('terminal', 0)
        self.assertTrue(canvas.remover_selecionado())
        self.assertEqual(len(canvas.simbolo.terminais), 1)

    def test_ferramenta_terminal_acrescenta(self):
        canvas = self._canvas()
        canvas.definir_ferramenta('terminal')
        self.assertEqual(canvas.ferramenta, 'terminal')
        canvas._selecionado = None
        self.assertEqual(canvas.simbolo.terminais, [])


if __name__ == '__main__':
    unittest.main()
