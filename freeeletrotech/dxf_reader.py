"""Leitor mínimo de DXF ASCII: extrai linhas e polilinhas para usar como fundo.

Serve para desenhar sobre uma planta/leiaute vindo do CAD. Círculos e arcos são
aproximados por segmentos, porque o fundo é só referência visual.
"""
from __future__ import annotations

from pathlib import Path


def _pares(texto: str) -> list[tuple[int, str]]:
    linhas = texto.replace('\r\n', '\n').replace('\r', '\n').split('\n')
    pares = []
    for i in range(0, len(linhas) - 1, 2):
        try:
            codigo = int(linhas[i].strip())
        except ValueError:
            continue
        pares.append((codigo, linhas[i + 1].strip()))
    return pares


def ler_dxf(origem: bytes | str | Path) -> list[list[tuple[float, float]]]:
    """Devolve uma lista de traços (cada um uma lista de pontos em mm)."""
    if isinstance(origem, (str, Path)):
        dados = Path(origem).read_bytes()
    else:
        dados = origem
    try:
        texto = dados.decode('latin-1')
    except UnicodeDecodeError:
        texto = dados.decode('utf-8', 'replace')
    tracos: list[list[tuple[float, float]]] = []
    atual: list[tuple[float, float]] | None = None
    tipo = ''
    valores: dict[int, list[str]] = {}
    em_entidades = False
    circulo: tuple[float, float, float] | None = None

    def fechar():
        nonlocal atual
        if atual and len(atual) >= 2:
            tracos.append(atual)
        atual = None

    for codigo, valor in _pares(texto):
        if codigo == 0:
            if tipo == 'LINE':
                fechar()
                x1, y1 = valores.get(10, ['0'])[-1], valores.get(20, ['0'])[-1]
                x2, y2 = valores.get(11, ['0'])[-1], valores.get(21, ['0'])[-1]
                try:
                    tracos.append([(float(x1), float(y1)), (float(x2), float(y2))])
                except ValueError:
                    pass
            elif tipo in {'LWPOLYLINE', 'POLYLINE'}:
                fechar()
            elif tipo == 'CIRCLE':
                fechar()
                try:
                    cx = float(valores.get(10, ['0'])[-1])
                    cy = float(valores.get(20, ['0'])[-1])
                    r = float(valores.get(40, ['0'])[-1])
                    circulo = (cx, cy, r)
                except ValueError:
                    circulo = None
            novo = valor.upper()
            if novo == 'SECTION':
                em_entidades = False
            elif novo == 'ENDSEC':
                fechar()
                em_entidades = False
            elif novo == 'EOF':
                fechar()
            tipo = novo
            valores = {}
            continue
        if tipo == 'SECTION' and codigo == 2:
            em_entidades = valor.upper() == 'ENTITIES'
            continue
        if not em_entidades and tipo not in {'LINE', 'CIRCLE', 'LWPOLYLINE', 'POLYLINE', 'VERTEX'}:
            continue
        valores.setdefault(codigo, []).append(valor)
        if tipo == 'VERTEX' and codigo in {10, 20}:
            continue
        if tipo in {'LWPOLYLINE', 'POLYLINE'} and codigo == 10:
            if atual is None:
                atual = []
            atual.append((float(valores[10][-1]), 0.0))
        elif tipo in {'LWPOLYLINE', 'POLYLINE'} and codigo == 20 and atual:
            x, _ = atual[-1]
            atual[-1] = (x, float(valor))
        elif tipo == 'VERTEX' and codigo == 10:
            if atual is None:
                atual = []
            atual.append((float(valor), 0.0))
        elif tipo == 'VERTEX' and codigo == 20 and atual:
            x, _ = atual[-1]
            atual[-1] = (x, float(valor))
    fechar()
    if circulo is not None:
        import math
        cx, cy, r = circulo
        pontos = [(cx + r * math.cos(2 * math.pi * i / 36),
                   cy + r * math.sin(2 * math.pi * i / 36)) for i in range(37)]
        tracos.append(pontos)
    return tracos


def limites(tracos: list[list[tuple[float, float]]]) -> tuple[float, float, float, float]:
    xs = [x for traco in tracos for x, _ in traco]
    ys = [y for traco in tracos for _, y in traco]
    if not xs:
        return (0.0, 0.0, 0.0, 0.0)
    return (min(xs), min(ys), max(xs), max(ys))
