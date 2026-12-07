"""Exportação do esquemático em DXF (ASCII), para abrir no QCAD/LibreCAD.

Sem dependências externas: escreve os grupos de código do DXF R12, que todo
CAD aceita. As folhas são desenhadas lado a lado, em milímetros e com o eixo Y
invertido (SVG cresce para baixo, DXF para cima).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .export import ExportError

SVG_NS = 'http://www.w3.org/2000/svg'


def _tag(nome: str) -> str:
    return f'{{{SVG_NS}}}{nome}'


class _Dxf:
    """Escritor mínimo de DXF R12 (linhas, polilinhas, círculos e textos)."""

    def __init__(self, largura: float, altura: float):
        self.entidades: list[str] = []
        self.largura = largura
        self.altura = altura

    @staticmethod
    def _par(codigo: int, valor) -> str:
        return f'{codigo}\n{valor}\n'

    def _ponto(self, x: float, y: float, desloc_x: float, desloc_y: float) -> tuple[float, float]:
        # inverte Y e aplica o deslocamento da folha
        return x + desloc_x, (self.altura - y) + desloc_y

    def linha(self, x1, y1, x2, y2, camada='DESENHO', dx=0.0, dy=0.0):
        a = self._ponto(x1, y1, dx, dy)
        b = self._ponto(x2, y2, dx, dy)
        self.entidades.append(
            self._par(0, 'LINE') + self._par(8, camada)
            + self._par(10, f'{a[0]:.6f}') + self._par(20, f'{a[1]:.6f}')
            + self._par(30, '0.0')
            + self._par(11, f'{b[0]:.6f}') + self._par(21, f'{b[1]:.6f}')
            + self._par(31, '0.0'))

    def polilinha(self, pontos, camada='DESENHO', fechada=False, dx=0.0, dy=0.0):
        if len(pontos) < 2:
            return
        cabeca = (self._par(0, 'POLYLINE') + self._par(8, camada)
                  + self._par(66, 1) + self._par(10, '0.0') + self._par(20, '0.0')
                  + self._par(30, '0.0')
                  + self._par(70, 1 if fechada else 0))
        vertices = []
        for x, y in pontos:
            px, py = self._ponto(x, y, dx, dy)
            vertices.append(self._par(0, 'VERTEX') + self._par(8, camada)
                            + self._par(10, f'{px:.6f}') + self._par(20, f'{py:.6f}')
                            + self._par(30, '0.0'))
        self.entidades.append(cabeca + ''.join(vertices) + self._par(0, 'SEQEND')
                              + self._par(8, camada))

    def circulo(self, cx, cy, raio, camada='DESENHO', dx=0.0, dy=0.0):
        p = self._ponto(cx, cy, dx, dy)
        self.entidades.append(
            self._par(0, 'CIRCLE') + self._par(8, camada)
            + self._par(10, f'{p[0]:.6f}') + self._par(20, f'{p[1]:.6f}')
            + self._par(30, '0.0') + self._par(40, f'{abs(raio):.6f}'))

    def texto(self, x, y, altura, conteudo, camada='TEXTO', dx=0.0, dy=0.0):
        conteudo = (conteudo or '').strip()
        if not conteudo:
            return
        p = self._ponto(x, y, dx, dy)
        self.entidades.append(
            self._par(0, 'TEXT') + self._par(8, camada)
            + self._par(10, f'{p[0]:.6f}') + self._par(20, f'{p[1]:.6f}')
            + self._par(30, '0.0') + self._par(40, f'{max(abs(altura), 0.5):.6f}')
            + self._par(1, conteudo.replace('\n', ' ')))

    def bytes(self) -> bytes:
        cabecalho = (
            self._par(0, 'SECTION') + self._par(2, 'HEADER')
            + self._par(9, '$ACADVER') + self._par(1, 'AC1009')
            + self._par(9, '$INSUNITS') + self._par(70, 4)      # milímetros
            + self._par(0, 'ENDSEC'))
        tabelas = (
            self._par(0, 'SECTION') + self._par(2, 'TABLES')
            + self._par(0, 'TABLE') + self._par(2, 'LAYER') + self._par(70, 3)
            + self._camada('DESENHO', 7) + self._camada('TEXTO', 3)
            + self._camada('MOLDURA', 8)
            + self._par(0, 'ENDTAB') + self._par(0, 'ENDSEC'))
        entidades = (self._par(0, 'SECTION') + self._par(2, 'ENTITIES')
                     + ''.join(self.entidades) + self._par(0, 'ENDSEC'))
        return (cabecalho + tabelas + entidades + self._par(0, 'EOF')).encode('latin-1', 'replace')

    @staticmethod
    def _camada(nome: str, cor: int) -> str:
        return (_Dxf._par(0, 'LAYER') + _Dxf._par(2, nome) + _Dxf._par(70, 0)
                + _Dxf._par(62, cor) + _Dxf._par(6, 'CONTINUOUS'))


def _converter_svg(svg: str, dx: float, dy: float, desenho: _Dxf) -> int:
    raiz = ET.fromstring(svg)
    quantos = 0

    def camada(no, padrao='DESENHO'):
        return 'TEXTO' if no.tag == _tag('text') else padrao

    for no in raiz.iter():
        tag = no.tag
        if tag == _tag('line'):
            desenho.linha(float(no.get('x1', 0)), float(no.get('y1', 0)),
                          float(no.get('x2', 0)), float(no.get('y2', 0)),
                          camada(no), dx, dy)
            quantos += 1
        elif tag == _tag('polyline'):
            pontos = []
            for par in (no.get('points') or '').replace(',', ' ').split():
                try:
                    pontos.append(float(par))
                except ValueError:
                    continue
            pares = list(zip(pontos[::2], pontos[1::2]))
            desenho.polilinha(pares, camada(no), False, dx, dy)
            quantos += 1
        elif tag == _tag('rect'):
            x, y = float(no.get('x', 0)), float(no.get('y', 0))
            w, h = float(no.get('width', 0)), float(no.get('height', 0))
            desenho.polilinha([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                              camada(no), True, dx, dy)
            quantos += 1
        elif tag == _tag('circle'):
            cx = float(no.get('cx', 0)); cy = float(no.get('cy', 0))
            desenho.circulo(cx, cy, float(no.get('r', 0)), camada(no), dx, dy)
            quantos += 1
        elif tag == _tag('path'):
            d = no.get('d') or ''
            pontos = [(float(m.group(1)), float(m.group(2)))
                      for m in re.finditer(r'[ML]\s*([-\d.]+)[ ,]([-\d.]+)', d)]
            if len(pontos) >= 2:
                desenho.polilinha(pontos, camada(no), False, dx, dy)
                quantos += 1
        elif tag == _tag('text'):
            conteudo = ''.join(no.itertext()).strip()
            tamanho = float(no.get('font-size', 7) or 7)
            x = no.get('x'); y = no.get('y')
            if x is None or y is None:
                continue
            desenho.texto(float(x), float(y), tamanho, conteudo, 'TEXTO', dx, dy)
            quantos += 1
    return quantos


def exportar_dxf(previewer, destino: str | Path, indices: list[int] | None = None,
                 espacamento: float = 30.0) -> tuple[Path, int]:
    """Grava as folhas do projeto num DXF único, lado a lado."""
    alvo = Path(destino).expanduser()
    if alvo.suffix.lower() != '.dxf':
        raise ExportError('A saída deve ter extensão .dxf')
    if alvo.exists():
        raise ExportError(f'Já existe um arquivo em {alvo}')
    total = len(previewer.project.sheets)
    selecionadas = list(range(total)) if indices is None else list(indices)
    if not selecionadas:
        raise ExportError('Nenhuma folha selecionada')

    deslocamento = 0.0
    desenho = None
    entidades = 0
    for indice in selecionadas:
        if not 0 <= indice < total:
            raise ExportError(f'Folha fora do intervalo: {indice + 1}')
        svg = previewer.render_sheet(indice, grade=False).svg
        raiz = ET.fromstring(svg)
        largura = float(str(raiz.get('width', '1100')).rstrip('px'))
        altura = float(str(raiz.get('height', '740')).rstrip('px'))
        if desenho is None:
            desenho = _Dxf(largura, altura)
        entidades += _converter_svg(svg, deslocamento, 0.0, desenho)
        deslocamento += largura + float(espacamento)
    alvo.write_bytes(desenho.bytes())
    return alvo, entidades
