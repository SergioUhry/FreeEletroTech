"""Read-only 2D previews of QElectroTech project sheets.

The SVG represents embedded symbol geometry at the saved element positions.
It is a diagnostic preview, not a pixel-identical QET renderer: conductor
routes, text layout, and title blocks need further parity verification.
No project data is modified or written back to QET.
"""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
import xml.etree.ElementTree as ET

from .project import (MAX_PROJECT_BYTES, Project, ProjectFormatError, parse_project,
                      terminal_world)
from .qet import Element, ElementFormatError, parse_element
from .svg import SVG_NS, render_preview


ET.register_namespace("", SVG_NS)


def _tag(name: str) -> str:
    return f"{{{SVG_NS}}}{name}"


def _fmt(value: float) -> str:
    return "0" if abs(value) < 1e-9 else f"{value:.9g}"


def _num(value: str | None, default: float) -> float:
    try:
        number = float(value) if value is not None else default
    except ValueError:
        return default
    return number if isfinite(number) else default


@dataclass(frozen=True)
class SheetPreview:
    index: int
    title: str
    svg: str
    warnings: tuple[tuple[str, int], ...]
    symbol_count: int
    wire_count: int
    width: float
    height: float

    @property
    def warning_counts(self) -> dict[str, int]:
        return dict(self.warnings)


class ProjectPreviewer:
    """Parse one project once, then render selected pages on demand."""

    def __init__(self, content: bytes):
        self.project: Project = parse_project(content)
        try:
            self._root = ET.fromstring(content.decode("utf-8-sig"))
        except (UnicodeError, ET.ParseError) as exc:
            raise ProjectFormatError(f"Projeto XML inválido: {exc}") from exc
        self._diagrams = self._root.findall("diagram")
        self._symbols: dict[str, ET.Element] = {}
        collection = self._root.find("collection")
        if collection is not None:
            self._index_collection(collection)
        self._parsed_symbols: dict[str, Element | None] = {}

    @classmethod
    def open(cls, path: str | Path) -> "ProjectPreviewer":
        file_path = Path(path)
        if file_path.stat().st_size > MAX_PROJECT_BYTES:
            raise ProjectFormatError("Projeto excede o limite de 32 MiB")
        return cls(file_path.read_bytes())

    def _index_collection(self, directory: ET.Element, prefix: tuple[str, ...] = ()) -> None:
        for item in directory:
            name = item.get("name", "")
            if item.tag == "category":
                if name:
                    self._index_collection(item, prefix + (name,))
            elif item.tag == "element" and name:
                definition = item.find("definition")
                if definition is not None:
                    self._symbols["embed://" + "/".join(prefix + (name,))] = definition

    def _symbol(self, path: str, warnings: Counter[str]) -> Element | None:
        if path not in self._parsed_symbols:
            definition = self._symbols.get(path)
            try:
                self._parsed_symbols[path] = (
                    parse_element(ET.tostring(definition, encoding="utf-8"))
                    if definition is not None else None
                )
            except ElementFormatError:
                self._parsed_symbols[path] = None
                warnings["simbolo_invalido"] += 1
        symbol = self._parsed_symbols[path]
        if symbol is None:
            warnings["simbolo_nao_resolvido"] += 1
        return symbol

    _SIMBOLOS_DE_CARIMBO = ('pagegarde', 'titleblock', 'carimbo', 'cadre', 'garde')

    def _folha_tem_carimbo(self, sheet) -> bool:
        """A folha já traz uma prancha/carimbo próprio (comum nos arquivos do QET)?"""
        for componente in sheet.components:
            nome = (componente.symbol_path or '').rsplit('/', 1)[-1].lower()
            if any(marca in nome for marca in self._SIMBOLOS_DE_CARIMBO):
                return True
        return False

    def _desenhar_carimbo(self, svg, diagram, sheet, index, width, height, margem):
        """Carimbo compacto no canto inferior direito (120 x 26 mm).

        Não é desenhado quando a folha já possui um carimbo como símbolo — é o
        caso dos projetos do QElectroTech, que trazem a prancha desenhada.
        """
        if self._folha_tem_carimbo(sheet):
            return
        largura, altura = 120.0, 26.0
        x = max(0.0, width - largura - margem)
        y = max(0.0, height - altura - margem)
        grupo = ET.SubElement(svg, _tag("g"), {"id": "carimbo"})
        ET.SubElement(grupo, _tag("rect"), {
            "x": _fmt(x), "y": _fmt(y), "width": _fmt(largura), "height": _fmt(altura),
            "fill": "#ffffff", "stroke": "#111827", "stroke-width": "0.8",
        })
        for deslocamento in (8.5, 17.0):
            ET.SubElement(grupo, _tag("line"), {
                "x1": _fmt(x), "y1": _fmt(y + deslocamento),
                "x2": _fmt(x + largura), "y2": _fmt(y + deslocamento),
                "stroke": "#111827", "stroke-width": "0.4",
            })
        ET.SubElement(grupo, _tag("line"), {
            "x1": _fmt(x + 62), "y1": _fmt(y), "x2": _fmt(x + 62), "y2": _fmt(y + altura),
            "stroke": "#111827", "stroke-width": "0.4",
        })
        projeto = getattr(self.project, 'title', '') or getattr(self.project, 'titulo', '') or ''
        numero = diagram.get('order') or str(index + 1)
        data = diagram.get('date') or ''
        if data in ('null', 'None'):
            data = ''
        props = getattr(self.project, 'properties', {}) or {}
        empresa = props.get('uhry-empresa', '') or 'FreeEletroTech'
        cliente = props.get('uhry-cliente', '') or sheet.title or f'Folha {index + 1}'
        responsavel = props.get('uhry-responsavel', '') or ''
        escala = props.get('uhry-escala', '') or '1:1'
        linhas = (
            (x + 2.5, y + 6.2, 5.2, empresa[:28]),
            (x + 64.5, y + 6.2, 5.2, cliente[:28]),
            (x + 2.5, y + 14.7, 4.2, f'{projeto or "-"}'[:34]),
            (x + 64.5, y + 14.7, 4.2, f'Folha {numero}'),
            (x + 2.5, y + 23.2, 4.0, f'{sheet.title or "-"}'[:34]),
            (x + 64.5, y + 23.2, 4.0,
             f'{data or "-"} · {escala}' + (f' · {responsavel[:14]}' if responsavel else '')),
        )
        for tx, ty, tamanho, texto in linhas:
            elemento = ET.SubElement(grupo, _tag("text"), {
                "x": _fmt(tx), "y": _fmt(ty), "font-family": "sans-serif",
                "font-size": _fmt(tamanho), "fill": "#111827", "stroke": "none",
            })
            elemento.text = texto

    def render_sheet(self, index: int, *, show_terminals: bool = False,
                     grade: bool = True, carimbo: bool = True) -> SheetPreview:
        if not (0 <= index < len(self.project.sheets)):
            raise IndexError("Folha fora do intervalo do projeto")
        diagram = self._diagrams[index]
        sheet = self.project.sheets[index]
        warnings: Counter[str] = Counter()
        cols = int(_num(diagram.get("cols"), 18))
        col_size = _num(diagram.get("colsize"), 60)
        width = _num(diagram.get("width"), cols * col_size + 20)
        height = _num(diagram.get("height"), 740)
        if not (0 < width <= 20000 and 0 < height <= 20000):
            raise ProjectFormatError("Dimensões de folha inválidas para visualização")
        if diagram.get("titleblocktemplate"):
            warnings["carimbo_ainda_nao_renderizado"] += 1
        for section in diagram:
            if section.tag not in {"elements", "conductors", "properties", "defaultconductor"}:
                if len(section) or (section.text and section.text.strip()):
                    warnings[f"secao_nao_renderizada:{section.tag}"] += 1

        svg = ET.Element(_tag("svg"), {
            "viewBox": f"0 0 {_fmt(width)} {_fmt(height)}",
            "width": _fmt(width), "height": _fmt(height),
            "xmlns:xlink": "http://www.w3.org/1999/xlink",
            "role": "img", "aria-label": sheet.title or f"Folha {index + 1}",
        })
        ET.SubElement(svg, _tag("title")).text = sheet.title or f"Folha {index + 1}"
        ET.SubElement(svg, _tag("rect"), {
            "x": "0", "y": "0", "width": _fmt(width), "height": _fmt(height),
            "fill": "#ffffff", "stroke": "#cbd5e1", "stroke-width": "1",
        })
        # ---- grade de pontos (auxílio de desenho, como no editor do QET) ----
        # Linhas pontilhadas por dasharray: leve e compatível com o Qt/Inkscape.
        if grade:
            grade_layer = ET.SubElement(svg, _tag("g"), {"id": "gradeQET"})
            passo = 10.0
            linha_y = 0.0
            while linha_y <= height + 0.1:
                ET.SubElement(grade_layer, _tag("line"), {
                    "x1": "0", "y1": _fmt(linha_y), "x2": _fmt(width), "y2": _fmt(linha_y),
                    "stroke": "#a8b6c8", "stroke-width": "0.7",
                    "stroke-dasharray": "0.7 9.3", "stroke-linecap": "round",
                })
                linha_y += passo
            linha_x = 0.0
            while linha_x <= width + 0.1:
                ET.SubElement(grade_layer, _tag("line"), {
                    "x1": _fmt(linha_x), "y1": "0", "x2": _fmt(linha_x), "y2": _fmt(height),
                    "stroke": "#a8b6c8", "stroke-width": "0.7",
                    "stroke-dasharray": "0.7 9.3", "stroke-linecap": "round",
                })
                linha_x += passo

        # ---- moldura da folha (borda, colunas/linhas e área útil pontilhada) ----
        rows = int(_num(diagram.get("rows"), 0))
        rowsize = _num(diagram.get("rowsize"), 80.0)
        if rows <= 0 or rowsize <= 0:
            rows, rowsize = max(1, round(height / 80.0)), 80.0
        margem = max(0.0, (height - rows * rowsize) / 2.0) or 10.0
        moldura = ET.SubElement(svg, _tag("g"), {"id": "moldura"})
        ET.SubElement(moldura, _tag("rect"), {
            "x": "0", "y": "0", "width": _fmt(width), "height": _fmt(height),
            "fill": "none", "stroke": "#111827", "stroke-width": "1.2",
        })
        # área útil: retângulo pontilhado, do tamanho exato da malha de colunas/linhas
        ET.SubElement(moldura, _tag("rect"), {
            "x": "0.5", "y": _fmt(margem), "width": _fmt(width - 1.0),
            "height": _fmt(rows * rowsize), "fill": "none",
            "stroke": "#475569", "stroke-width": "0.6", "stroke-dasharray": "2 2",
        })
        if (diagram.get("displaycols", "true") or "").lower() != "false":
            for i in range(cols + 1):
                x = i * col_size
                ET.SubElement(moldura, _tag("line"), {
                    "x1": _fmt(x), "y1": "0", "x2": _fmt(x), "y2": _fmt(margem),
                    "stroke": "#111827", "stroke-width": "0.5"})
                ET.SubElement(moldura, _tag("line"), {
                    "x1": _fmt(x), "y1": _fmt(height - margem), "x2": _fmt(x),
                    "y2": _fmt(height), "stroke": "#111827", "stroke-width": "0.5"})
                if i < cols:
                    rotulo = ET.SubElement(moldura, _tag("text"), {
                        "x": _fmt(x + col_size / 2), "y": _fmt(margem / 2 + 2.2),
                        "font-family": "sans-serif", "font-size": "5.5",
                        "text-anchor": "middle", "fill": "#111827", "stroke": "none"})
                    rotulo.text = str(i + 1)
                    rotulo2 = ET.SubElement(moldura, _tag("text"), {
                        "x": _fmt(x + col_size / 2), "y": _fmt(height - margem / 2 + 2.2),
                        "font-family": "sans-serif", "font-size": "5.5",
                        "text-anchor": "middle", "fill": "#111827", "stroke": "none"})
                    rotulo2.text = str(i + 1)
        if (diagram.get("displayrows", "true") or "").lower() != "false":
            for j in range(rows + 1):
                y = margem + j * rowsize
                ET.SubElement(moldura, _tag("line"), {
                    "x1": "0", "y1": _fmt(y), "x2": _fmt(margem), "y2": _fmt(y),
                    "stroke": "#111827", "stroke-width": "0.5"})
                ET.SubElement(moldura, _tag("line"), {
                    "x1": _fmt(width - margem), "y1": _fmt(y), "x2": _fmt(width),
                    "y2": _fmt(y), "stroke": "#111827", "stroke-width": "0.5"})
                if j < rows:
                    letra = ET.SubElement(moldura, _tag("text"), {
                        "x": _fmt(margem / 2), "y": _fmt(y + rowsize / 2 + 2.0),
                        "font-family": "sans-serif", "font-size": "5.5",
                        "text-anchor": "middle", "fill": "#111827", "stroke": "none"})
                    letra.text = chr(ord("A") + j)
                    letra2 = ET.SubElement(moldura, _tag("text"), {
                        "x": _fmt(width - margem / 2), "y": _fmt(y + rowsize / 2 + 2.0),
                        "font-family": "sans-serif", "font-size": "5.5",
                        "text-anchor": "middle", "fill": "#111827", "stroke": "none"})
                    letra2.text = chr(ord("A") + j)
        if carimbo:
            self._desenhar_carimbo(svg, diagram, sheet, index, width, height, margem)
        fundo_layer = ET.SubElement(svg, _tag("g"), {"id": "fundo"})
        fundo_xml = diagram.find('uhry_background')
        if fundo_xml is not None:
            imagem = fundo_xml.find('imagem')
            if imagem is not None and imagem.get('dados'):
                import base64
                formato = imagem.get('formato', 'png')
                mime = 'jpeg' if formato == 'jpg' else formato
                endereco = f"data:image/{mime};base64,{imagem.get('dados')}"
                ET.SubElement(fundo_layer, _tag("image"), {
                    "x": "0", "y": "0",
                    "width": _fmt(float(imagem.get('largura', '0') or 0)),
                    "height": _fmt(float(imagem.get('altura', '0') or 0)),
                    "preserveAspectRatio": "none",
                    "href": endereco,
                    "{http://www.w3.org/1999/xlink}href": endereco,
                })
            for traco in fundo_xml.findall('traco'):
                pontos = []
                for par in (traco.get('points') or '').split():
                    try:
                        x, y = par.split(',')
                        pontos.append(f'{_fmt(float(x))},{_fmt(float(y))}')
                    except ValueError:
                        continue
                if len(pontos) >= 2:
                    ET.SubElement(fundo_layer, _tag("polyline"), {
                        "points": ' '.join(pontos), "fill": "none",
                        "stroke": "#9ca3af", "stroke-width": "0.6",
                        "stroke-dasharray": "4 2",
                    })
        wires_layer = ET.SubElement(svg, _tag("g"), {"id": "condutores"})
        symbols_layer = ET.SubElement(svg, _tag("g"), {"id": "componentes"})

        elements_xml = diagram.findall("./elements/element")
        for component in sheet.components:
            symbol = self._symbol(component.symbol_path, warnings)
            angle = int(_num(component.orientation, 0)) % 4 * 90
            # O QET posiciona o componente pelo HOTSPOT: o desenho precisa ser
            # deslocado por (-hotspot) para coincidir com os terminais e os fios.
            hx = getattr(symbol, "hotspot_x", 0) if symbol is not None else 0
            hy = getattr(symbol, "hotspot_y", 0) if symbol is not None else 0
            parent = ET.SubElement(symbols_layer, _tag("g"), {
                "data-component": str(component.index),
                "transform": (f"translate({_fmt(component.x - hx)} {_fmt(component.y - hy)}) "
                              f"rotate({angle})"),
            })
            if symbol is None:
                ET.SubElement(parent, _tag("rect"), {"x": "-10", "y": "-10",
                    "width": "20", "height": "20", "fill": "none",
                    "stroke": "#dc2626", "stroke-dasharray": "3 2"})
                continue
            preview = render_preview(symbol, padding=0, show_terminals=show_terminals)
            warnings.update(f"primitiva_nao_suportada:{kind}" for kind in preview.unsupported)
            warnings.update(f"aproximacao_grafica:{kind}" for kind in preview.warnings)
            fragment = ET.fromstring(preview.svg)
            for group in fragment:
                if group.tag == _tag("g"):
                    for drawing in group:
                        parent.append(deepcopy(drawing))
            xml_component = elements_xml[component.index]
            for field in xml_component.findall("./dynamic_texts/dynamic_elmt_text"):
                text_element = field.find("text")
                content = "".join(text_element.itertext()).strip() if text_element is not None else ""
                if not content:
                    continue
                tx = _num(field.get("x"), 0)
                ty = _num(field.get("y"), 0)
                rotation = _num(field.get("rotation"), 0)
                font_tokens = field.get("font", "").split(",")
                font_size = _num(font_tokens[1], 7) if len(font_tokens) > 1 else 7
                font_size = min(24, max(4, abs(font_size)))
                alignment = field.get("Halignment", "AlignLeft")
                anchor = {"AlignLeft": "start", "AlignCenter": "middle",
                          "AlignRight": "end"}.get(alignment, "start")
                label = ET.SubElement(parent, _tag("text"), {
                    "transform": f"translate({_fmt(tx)} {_fmt(ty)}) rotate({_fmt(rotation)})",
                    "font-family": "sans-serif", "font-size": _fmt(font_size),
                    "text-anchor": anchor, "dominant-baseline": "hanging",
                    "fill": "#111827", "stroke": "none",
                })
                label.text = content
                warnings["alinhamento_texto_nao_validado"] += 1

        terminal_positions = {
            alias: terminal_world(component, terminal)
            for component in sheet.components
            for terminal in component.terminals
            for alias in terminal.aliases
        }
        for wire in sheet.conductors:
            start, end = (terminal_positions.get(wire.terminal1),
                          terminal_positions.get(wire.terminal2))
            if start is None or end is None:
                warnings["condutor_sem_terminal"] += 1
                continue
            points = [start]
            if wire.segments:
                px, py = start
                for seg in wire.segments:
                    if seg.orientation == "horizontal":
                        px += seg.length
                    elif seg.orientation == "vertical":
                        py += seg.length
                    else:
                        warnings["segmento_desconhecido"] += 1
                    points.append((px, py))
                if abs(px - end[0]) > 0.01 or abs(py - end[1]) > 0.01:
                    warnings["percurso_reconciliado"] += 1
                    if abs(px - end[0]) > 0.01 and abs(py - end[1]) > 0.01:
                        points.append((end[0], py))
            elif start[0] != end[0] and start[1] != end[1]:
                warnings["percurso_sem_segmentos_estimado"] += 1
                middle = (start[1] + end[1]) / 2
                points.extend(((start[0], middle), (end[0], middle)))
            points.append(end)
            ET.SubElement(wires_layer, _tag("polyline"), {
                "data-wire": str(wire.index),
                "points": " ".join(f"{_fmt(x)},{_fmt(y)}" for x, y in points),
                "fill": "none", "stroke": "#14532d", "stroke-width": "1",
                "stroke-linecap": "square", "stroke-linejoin": "miter",
            })
            if wire.label:
                # número do condutor no meio do trecho mais longo
                melhor = max(zip(points, points[1:]),
                             key=lambda par: abs(par[1][0] - par[0][0]) + abs(par[1][1] - par[0][1]))
                mx = (melhor[0][0] + melhor[1][0]) / 2
                my = (melhor[0][1] + melhor[1][1]) / 2
                # desloca o número perpendicular ao trecho para não cobrir o fio
                if abs(melhor[1][0] - melhor[0][0]) >= abs(melhor[1][1] - melhor[0][1]):
                    my -= 3.0
                else:
                    mx += 5.0
                etiqueta = ET.SubElement(wires_layer, _tag("text"), {
                    "x": _fmt(mx), "y": _fmt(my - 2.0),
                    "font-family": "sans-serif", "font-size": "6",
                    "text-anchor": "middle", "fill": "#14532d", "stroke": "none",
                })
                etiqueta.text = wire.label

        return SheetPreview(
            index=index, title=sheet.title, svg=ET.tostring(svg, encoding="unicode"),
            warnings=tuple(sorted(warnings.items())),
            symbol_count=len(sheet.components), wire_count=len(sheet.conductors),
            width=width, height=height,
        )
