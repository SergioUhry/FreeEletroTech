"""Fundo a partir de uma página do TechDraw (projeção da vista)."""
import tempfile
import unittest
from pathlib import Path

from freeeletrotech import techdraw_bg
from freeeletrotech.dxf_reader import limites


class FundoTechDrawTests(unittest.TestCase):
    def test_base_da_vista_eh_ortogonal(self):
        u, v = techdraw_bg._base_da_vista((0, 0, 1))
        import math
        # vista de topo: u = +X e v = +Y
        self.assertAlmostEqual(u[0], 1.0, places=6)
        self.assertAlmostEqual(v[1], 1.0, places=6)
        # perpendicular à direção
        self.assertAlmostEqual(u[2], 0.0, places=6)
        self.assertAlmostEqual(v[2], 0.0, places=6)
        # produto escalar entre u e v é zero
        self.assertAlmostEqual(sum(a * b for a, b in zip(u, v)), 0.0, places=6)

    def test_projecao_de_uma_parede(self):
        if not techdraw_bg.disponivel():
            self.skipTest('FreeCAD/TechDraw indisponível')
        import FreeCAD
        documento = FreeCAD.newDocument('_teste_fundo')
        try:
            parede = documento.addObject('Part::Box', 'Parede')
            parede.Length, parede.Width, parede.Height = 4000, 100, 2600
            parede.Placement.Base = FreeCAD.Vector(1000, 500, 0)
            documento.recompute()
            u, v = techdraw_bg._base_da_vista((0, 0, 1))
            pendente = techdraw_bg._posicionamento_pendente(parede.Shape, parede)
            tracos = techdraw_bg._tracos_da_forma(
                parede.Shape, u, v, 1.0, (0, 0, 0), pendente)
            self.assertGreaterEqual(len(tracos), 4)
            xmin, ymin, xmax, ymax = limites(tracos)
            # a peça foi deslocada para (1000, 500)
            self.assertAlmostEqual(xmin, 1000.0, delta=1.0)
            self.assertAlmostEqual(ymin, 500.0, delta=1.0)
            self.assertAlmostEqual(xmax, 5000.0, delta=1.0)
            self.assertAlmostEqual(ymax, 600.0, delta=1.0)
            # as arestas verticais colapsam (vista de topo)
            self.assertTrue(all(len(t) >= 2 for t in tracos))
        finally:
            FreeCAD.closeDocument(documento.Name)

    def test_limpar_duplicados(self):
        tracos = [[(0, 0), (10, 0)], [(10, 0), (0, 0)], [(0, 0), (0, 10)]]
        limpos = techdraw_bg.limpar_duplicados(tracos)
        self.assertEqual(len(limpos), 2)


if __name__ == '__main__':
    unittest.main()
