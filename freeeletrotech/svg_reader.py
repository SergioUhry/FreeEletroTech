"""Leitor de SVG → traços (polilinhas), para usar desenhos como fundo de folha."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

NS = 'http://www.w3.org/2000/svg'
NUM = re.compile(r'[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?')


def _tag(nome):
    return f'{{{NS}}}{nome}'


def _numeros(texto: str) -> list[float]:
    return [float(n) for n in NUM.findall(texto or '')]


def _caminho_para_pontos(d: str) -> list[list[tuple[float, float]]]:
    """Interpreta ``d`` (M/L/H/V/C/Q/A/Z) aproximando curvas por segmentos."""
    tokens = re.findall(r'[MmLlHhVvCcSsQqTtAaZz]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?', d or '')
    tracos: list[list[tuple[float, float]]] = []
    atual: list[tuple[float, float]] = []
    x = y = 0.0
    inicio_x = inicio_y = 0.0
    comando = 'M'
    i = 0

    def fechar():
        nonlocal atual
        if len(atual) >= 2:
            tracos.append(atual[:])
        atual = []

    while i < len(tokens):
        token = tokens[i]
        if token.isalpha():
            comando = token
            i += 1
            continue
        relativo = comando.islower()
        cmd = comando.upper()
        try:
            if cmd in {'M', 'L'}:
                px, py = float(tokens[i]), float(tokens[i + 1]); i += 2
                if relativo:
                    px += x; py += y
                if cmd == 'M':
                    fechar()
                    atual = [(px, py)]
                    inicio_x, inicio_y = px, py
                else:
                    atual.append((px, py))
                x, y = px, py
            elif cmd == 'H':
                px = float(tokens[i]); i += 1
                if relativo:
                    px += x
                atual.append((px, y)); x = px
            elif cmd == 'V':
                py = float(tokens[i]); i += 1
                if relativo:
                    py += y
                atual.append((x, py)); y = py
            elif cmd in {'C', 'S', 'Q', 'T'}:
                # aproxima a curva por 3 segmentos até o ponto final
                quantos = 6 if cmd in {'C', 'S'} else 4
                valores = [float(tokens[i + k]) for k in range(quantos)]
                i += quantos
                if relativo:
                    valores = [v + (x if k % 2 == 0 else y) for k, v in enumerate(valores)]
                destino_x, destino_y = valores[-2], valores[-1]
                for passo in range(1, 5):
                    t = passo / 4
                    atual.append((x + (destino_x - x) * t, y + (destino_y - y) * t))
                x, y = destino_x, destino_y
            elif cmd == 'A':
                valores = [float(tokens[i + k]) for k in range(7)]
                i += 7
                destino_x, destino_y = valores[5], valores[6]
                if relativo:
                    destino_x += x; destino_y += y
                atual.append((destino_x, destino_y))
                x, y = destino_x, destino_y
            elif cmd == 'Z':
                atual.append((inicio_x, inicio_y))
                fechar()
                x, y = inicio_x, inicio_y
            else:
                i += 1
        except (IndexError, ValueError):
            i += 1
    fechar()
    return tracos


def ler_svg(origem) -> list[list[tuple[float, float]]]:
    """Extrai polilinhas de um SVG (path, line, polyline, rect, circle).

    Aceita também **fragmentos** (só os elementos, sem `<svg>` em volta), que é
    o que o `TechDraw.exportSVGEdges` devolve.
    """
    texto = origem if isinstance(origem, str) else origem.decode('utf-8', 'replace')
    texto = (texto or '').strip()
    if not texto:
        return []
    try:
        raiz = ET.fromstring(texto)
    except ET.ParseError:
        try:
            raiz = ET.fromstring(f'<svg xmlns="{NS}">{texto}</svg>')
        except ET.ParseError:
            return []
    tracos: list[list[tuple[float, float]]] = []
    for no in raiz.iter():
        tag = no.tag.split('}')[-1] if isinstance(no.tag, str) else no.tag
        if tag == 'path':
            tracos.extend(_caminho_para_pontos(no.get('d', '')))
        elif tag == 'line':
            try:
                tracos.append([(float(no.get('x1', 0)), float(no.get('y1', 0))),
                               (float(no.get('x2', 0)), float(no.get('y2', 0)))])
            except ValueError:
                continue
        elif tag in {'polyline', 'polygon'}:
            valores = _numeros(no.get('points', ''))
            pontos = list(zip(valores[::2], valores[1::2]))
            if len(pontos) >= 2:
                tracos.append(pontos)
        elif tag == 'rect':
            try:
                x, y = float(no.get('x', 0)), float(no.get('y', 0))
                w, h = float(no.get('width', 0)), float(no.get('height', 0))
                tracos.append([(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)])
            except ValueError:
                continue
        elif tag == 'circle':
            try:
                import math
                cx, cy, r = (float(no.get('cx', 0)), float(no.get('cy', 0)),
                             float(no.get('r', 0)))
                if r > 0:
                    tracos.append([(cx + r * math.cos(2 * math.pi * k / 24),
                                    cy + r * math.sin(2 * math.pi * k / 24))
                                   for k in range(25)])
            except ValueError:
                continue
    return tracos
