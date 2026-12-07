"""Monta uma prancha do TechDraw com as folhas do projeto (impressão direta)."""
from __future__ import annotations

from pathlib import Path


def disponivel() -> bool:
    """True quando o FreeCAD atual tem o TechDraw com símbolo SVG."""
    try:
        import FreeCAD  # noqa: F401
        import TechDraw  # noqa: F401
    except Exception:
        return False
    try:
        import FreeCAD
        documento = FreeCAD.newDocument('_sonda_td')
        try:
            documento.addObject('TechDraw::DrawViewSymbol', 'Sonda')
            return True
        finally:
            FreeCAD.closeDocument(documento.Name)
    except Exception:
        return False


def montar(previewer, indices: list[int], escala: float = 1.0,
           caminho: str | Path | None = None, nome: str = 'Prancha'):
    """Cria um documento do TechDraw com uma página por folha e devolve o caminho."""
    import FreeCAD

    projeto = previewer.project
    if not indices:
        raise ValueError('Nenhuma folha selecionada')
    for indice in indices:
        if not 0 <= indice < len(projeto.sheets):
            raise ValueError(f'Folha fora do intervalo: {indice + 1}')

    documento = FreeCAD.newDocument(nome)
    try:
        for ordem, indice in enumerate(indices):
            folha = projeto.sheets[indice]
            pagina = documento.addObject('TechDraw::DrawPage', f'Folha{indice + 1:02d}')
            pagina.Label = f'{indice + 1:02d} — {folha.title or "Sem título"}'
            modelo = documento.addObject('TechDraw::DrawSVGTemplate',
                                        f'Moldura{indice + 1:02d}')
            pagina.Template = modelo
            simbolo = documento.addObject('TechDraw::DrawViewSymbol',
                                          f'Desenho{indice + 1:02d}')
            simbolo.Label = folha.title or f'Folha {indice + 1}'
            simbolo.Symbol = previewer.render_sheet(indice, grade=False).svg
            try:
                simbolo.Scale = float(escala or 1.0)
            except Exception:
                pass
            pagina.addView(simbolo)
        documento.recompute()
        if caminho is None:
            return documento
        destino = Path(caminho).expanduser()
        if destino.suffix.lower() != '.fcstd':
            destino = destino.with_suffix('.FCStd')
        destino.parent.mkdir(parents=True, exist_ok=True)
        documento.saveAs(str(destino))
        return destino
    except Exception:
        try:
            FreeCAD.closeDocument(documento.Name)
        except Exception:
            pass
        raise
