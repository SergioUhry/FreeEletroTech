"""Extrai a geometria de uma página do TechDraw para usar como fundo de folha."""
from __future__ import annotations

from pathlib import Path


def disponivel() -> bool:
    try:
        import FreeCAD  # noqa: F401
        import TechDraw  # noqa: F401
    except Exception:
        return False
    return True


def vistas_do_arquivo(caminho: str | Path) -> list[str]:
    """Rótulos das vistas de página (DrawViewPart) existentes no arquivo."""
    import FreeCAD

    documento = FreeCAD.openDocument(str(caminho))
    try:
        return [obj.Label or obj.Name for obj in documento.Objects
                if obj.TypeId in {'TechDraw::DrawViewPart', 'TechDraw::DrawViewSymbol',
                                  'TechDraw::DrawViewDraft'}]
    finally:
        FreeCAD.closeDocument(documento.Name)


def limpar_duplicados(tracos: list, tolerancia: float = 0.5) -> list:
    """Remove traços repetidos (faces de cima e de baixo da mesma parede)."""
    vistos = set()
    resultado = []
    for traco in tracos:
        if len(traco) < 2:
            continue
        inicio = (round(traco[0][0] / tolerancia), round(traco[0][1] / tolerancia))
        fim = (round(traco[-1][0] / tolerancia), round(traco[-1][1] / tolerancia))
        chave = tuple(sorted((inicio, fim))) + (len(traco),)
        if chave in vistos:
            continue
        vistos.add(chave)
        resultado.append(traco)
    return resultado


def _base_da_vista(direcao) -> tuple:
    """Dois vetores unitários perpendiculares à direção de visão."""
    import math
    # aceita Vector do FreeCAD ou tupla (testes)
    if hasattr(direcao, 'x'):
        x, y, z = float(direcao.x), float(direcao.y), float(direcao.z)
    else:
        x, y, z = (float(direcao[0]), float(direcao[1]), float(direcao[2]))
    norma = math.sqrt(x * x + y * y + z * z) or 1.0
    d = (x / norma, y / norma, z / norma)
    # referência perpendicular à direção (Z não serve para vista de topo)
    ref = (0.0, 1.0, 0.0) if abs(d[2]) > 0.9 else (0.0, 0.0, 1.0)
    # u = ref × d  (mantém X para a direita e Y para cima na vista de topo)
    ux = ref[1] * d[2] - ref[2] * d[1]
    uy = ref[2] * d[0] - ref[0] * d[2]
    uz = ref[0] * d[1] - ref[1] * d[0]
    nu = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    u = (ux / nu, uy / nu, uz / nu)
    v = (d[1] * u[2] - d[2] * u[1],
         d[2] * u[0] - d[0] * u[2],
         d[0] * u[1] - d[1] * u[0])
    return u, v


def _posicionamento_pendente(forma, obj):
    """Placement a aplicar — ou ``None`` se a forma já vem posicionada.

    ``Part::Feature.Shape`` normalmente já inclui o ``Placement`` do objeto;
    aplicar de novo duplicaria o deslocamento.
    """
    try:
        posicionamento_objeto = obj.Placement
    except Exception:
        return None
    try:
        posicionamento_forma = forma.Placement
        mesma_base = (abs(posicionamento_forma.Base.x - posicionamento_objeto.Base.x) < 1e-6
                      and abs(posicionamento_forma.Base.y - posicionamento_objeto.Base.y) < 1e-6
                      and abs(posicionamento_forma.Base.z - posicionamento_objeto.Base.z) < 1e-6)
        mesmo_giro = (abs(getattr(posicionamento_forma.Rotation, 'Angle', 0.0)
                          - getattr(posicionamento_objeto.Rotation, 'Angle', 0.0)) < 1e-6)
        if mesma_base and mesmo_giro:
            return None
    except Exception:
        pass
    return posicionamento_objeto


def _forma_valida(obj):
    """``obj.Shape`` só quando existe e não é nula (a vista exige GUI p/ HLR)."""
    try:
        forma = obj.Shape
    except Exception:
        return None
    if forma is None:
        return None
    try:
        return None if forma.isNull() else forma
    except Exception:
        return None


def _tracos_da_forma(forma, u, v, escala: float, origem, posicionamento=None) -> list:
    """Projeta as arestas (já posicionadas) de uma forma no plano da vista."""
    tracos = []
    for aresta in getattr(forma, 'Edges', []):
        try:
            pontos3d = aresta.discretize(10)
        except Exception:
            continue
        pontos2d = []
        for ponto in pontos3d:
            if posicionamento is not None:
                try:
                    ponto = posicionamento.multVec(ponto)
                except Exception:
                    pass
            px = float(ponto.x) - origem[0]
            py = float(ponto.y) - origem[1]
            pz = float(ponto.z) - origem[2]
            pontos2d.append((round((px * u[0] + py * u[1] + pz * u[2]) * escala, 3),
                             round((px * v[0] + py * v[1] + pz * v[2]) * escala, 3)))
        limpos = [pontos2d[0]]
        for ponto in pontos2d[1:]:
            if abs(ponto[0] - limpos[-1][0]) > 0.05 or abs(ponto[1] - limpos[-1][1]) > 0.05:
                limpos.append(ponto)
        if len(limpos) >= 2:
            tracos.append(limpos)
    return tracos


def tracos_do_arquivo(caminho: str | Path, vista: str | None = None,
                      folha: str | None = None) -> tuple[list, str]:
    """Devolve (traços, descrição) com a geometria da vista escolhida.

    ``vista`` é o rótulo de uma DrawViewPart; sem escolha, usa a primeira.
    ``folha`` filtra pela página (rótulo); sem escolha, usa a primeira página.
    """
    import FreeCAD
    import TechDraw

    from . import techdraw_bg as cl

    from .svg_reader import ler_svg

    documento = FreeCAD.openDocument(str(caminho))
    try:
        paginas = [o for o in documento.Objects if o.TypeId == 'TechDraw::DrawPage']
        if folha:
            paginas = [p for p in paginas if (p.Label or p.Name) == folha] or paginas
        alvo = None
        candidatas = []
        for pagina in paginas:
            for obj in getattr(pagina, 'Views', []) or []:
                if obj.TypeId in {'TechDraw::DrawViewPart', 'TechDraw::DrawViewSymbol',
                                 'TechDraw::DrawViewDraft'}:
                    candidatas.append(obj)
        if vista:
            alvo = next((o for o in candidatas if (o.Label or o.Name) == vista), None)
        if alvo is None and candidatas:
            alvo = candidatas[0]
        if alvo is None:
            return [], 'Nenhuma vista encontrada'
        descricao = alvo.Label or alvo.Name
        tracos: list = []
        forma = _forma_valida(alvo) if hasattr(alvo, 'Shape') else None

        # 1) vista de símbolo: o SVG já está pronto no objeto
        simbolo = getattr(alvo, 'Symbol', None)
        if isinstance(simbolo, str) and simbolo.strip().startswith('<'):
            tracos.extend(ler_svg(simbolo))

        # 2) projeção/vista de peça: projeta as formas de origem: aplica o Placement de cada peça e projeta no plano
        # da vista (direção + escala), que é o que dá uma planta legível.
        direcao = getattr(alvo, 'Direction', None)
        escala_vista = float(getattr(alvo, 'Scale', 1.0) or 1.0)
        u, v = _base_da_vista(direcao) if direcao is not None else ((1.0, 0.0, 0.0),
                                                                   (0.0, 1.0, 0.0))
        origem = (0.0, 0.0, 0.0)
        fontes = []
        for fonte in (getattr(alvo, 'Source', None) or []):
            forma_fonte = _forma_valida(fonte)
            if forma_fonte is not None:
                fontes.append((forma_fonte, _posicionamento_pendente(forma_fonte, fonte)))
        if fontes:
            tracos.extend(cl.limpar_duplicados(
                [traco for forma_fonte, posicionamento in fontes
                 for traco in _tracos_da_forma(forma_fonte, u, v, escala_vista,
                                               origem, posicionamento)]))
        elif forma is not None:
            tracos.extend(cl.limpar_duplicados(
                _tracos_da_forma(forma, u, v, escala_vista, origem)))
        if not tracos:
            return [], f'{descricao}: sem geometria'
        return tracos, descricao
    finally:
        FreeCAD.closeDocument(documento.Name)
