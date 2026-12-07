"""Criação e edição de símbolos .elmt na coleção do usuário."""
import tempfile
import unittest
from pathlib import Path

from freeeletrotech.library import Biblioteca
from freeeletrotech.qet import parse_element
from freeeletrotech.symbols import (Primitiva, SimboloNovo, TerminalSimbolo,
                                   abrir)


def _simbolo(nome='resistor_teste'):
    return SimboloNovo(
        nome=nome, rotulo='Resistor de teste', categoria='uhry_teste',
        largura=30, altura=60, hotspot_x=15, hotspot_y=30,
        primitivas=[Primitiva('rect', 5, -10, 20, 20),
                    Primitiva('line', 0, -24, 0, 24)],
        terminais=[TerminalSimbolo(0, -20, 'n'), TerminalSimbolo(0, 20, 's')],
    )


class SimboloTests(unittest.TestCase):
    def test_xml_valido(self):
        xml = _simbolo().para_xml()
        elemento = parse_element(xml)
        self.assertEqual(len(elemento.terminals), 2)
        self.assertIn(b'<description>', xml)
        self.assertIn(b'<terminal', xml)

    def test_round_trip(self):
        simbolo = _simbolo()
        with tempfile.TemporaryDirectory() as pasta:
            destino = simbolo.salvar(Path(pasta))
            self.assertTrue(destino.is_file())
            relido = abrir(destino)
        self.assertEqual(relido.nome, simbolo.nome)
        self.assertEqual(relido.largura, simbolo.largura)
        self.assertEqual(len(relido.terminais), 2)
        self.assertEqual(len(relido.primitivas), 2)

    def test_nao_sobrescreve(self):
        simbolo = _simbolo()
        with tempfile.TemporaryDirectory() as pasta:
            simbolo.salvar(Path(pasta))
            with self.assertRaises(Exception):
                simbolo.salvar(Path(pasta))

    def test_validacoes(self):
        simbolo = _simbolo()
        simbolo.nome = 'nome/com/barra'
        with self.assertRaises(Exception):
            simbolo.validar()
        simbolo = _simbolo()
        simbolo.terminais = []
        with self.assertRaises(Exception):
            simbolo.validar()
        simbolo = _simbolo()
        simbolo.terminais[0].orientacao = 'x'
        with self.assertRaises(Exception):
            simbolo.validar()

    def test_biblioteca_enxerga_colecao_do_usuario(self):
        simbolo = _simbolo('simbolo_biblioteca_teste')
        with tempfile.TemporaryDirectory() as pasta:
            base = Path(pasta)
            simbolo.salvar(base)
            biblioteca = Biblioteca(base, incluir_usuario=False)
            nomes = {s.caminho.name for s in biblioteca.simbolos}
        self.assertIn('simbolo_biblioteca_teste.elmt', nomes)


if __name__ == '__main__':
    unittest.main()
