"""Command-line inspection of local QElectroTech symbol files."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
import sys

from .audit import audit_library
from .qet import ElementFormatError, load_element
from .project import ProjectFormatError, load_project, parse_project
from .schematic import ProjectPreviewer
from .svg import render_preview
from .export import ExportError, exportar_lista, exportar_pdf


def _overview(path: Path, locale: str) -> dict:
    element = load_element(path)
    return {
        "arquivo": str(path), "nome": element.name(locale), "versao_qet": element.version,
        "tipo": element.kind, "tipo_vinculo": element.link_type,
        "tamanho": {"largura": element.width, "altura": element.height},
        "referencia": {"x": element.hotspot_x, "y": element.hotspot_y},
        "uuid": element.uuid, "nomes": dict(element.names),
        "primitivas": element.primitive_counts(),
        "terminais": [vars(t) for t in element.terminals],
        "campos": [vars(f) for f in element.fields],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m freeeletrotech",
        description="Inspeciona símbolos QElectroTech (.elmt) sem abrir o FreeCAD.")
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="mostra metadados e terminais em JSON")
    inspect.add_argument("file", type=Path)
    inspect.add_argument("--lang", default="pt_BR")
    preview = sub.add_parser("preview", help="cria prévia SVG de um símbolo")
    preview.add_argument("file", type=Path)
    preview.add_argument("--output", "-o", required=True, type=Path)
    preview.add_argument("--terminals", action="store_true", help="marca os terminais em laranja")
    preview.add_argument("--placeholders", action="store_true", help="mostra etiquetas sem valor")
    audit = sub.add_parser("audit", help="audita coleção .elmt e relata compatibilidade")
    audit.add_argument("directory", type=Path)
    audit.add_argument("--output", "-o", type=Path)
    audit.add_argument("--max-files", type=int, default=0,
                       help="limite para teste rápido (0 = biblioteca inteira)")
    project_audit = sub.add_parser("project-audit", help="confere folhas, componentes e fios de .qet")
    project_audit.add_argument("file", type=Path)
    project_audit.add_argument("--output", "-o", type=Path)
    project_preview = sub.add_parser("project-preview", help="gera prévia SVG de uma folha .qet")
    project_preview.add_argument("file", type=Path)
    project_preview.add_argument("--sheet", "-s", type=int, required=True,
                                 help="índice da folha a partir de zero")
    project_preview.add_argument("--output", "-o", type=Path, required=True)
    project_preview.add_argument("--terminals", action="store_true",
                                 help="destaca os terminais para diagnóstico")
    project_pdf = sub.add_parser("project-pdf", help="exporta as folhas do .qet em PDF vetorial")
    project_pdf.add_argument("file", type=Path)
    project_pdf.add_argument("--output", "-o", required=True, type=Path)
    project_pdf.add_argument("--sheets", default="",
                             help="índices separados por vírgula (padrão: todas as folhas)")
    project_lista = sub.add_parser("project-bom", help="lista componentes por folha em CSV")
    project_lista.add_argument("file", type=Path)
    project_lista.add_argument("--output", "-o", required=True, type=Path)
    args = parser.parse_args(argv)

    try:
        if args.command == "inspect":
            print(json.dumps(_overview(args.file, args.lang), ensure_ascii=False, indent=2))
        elif args.command == "preview":
            symbol = load_element(args.file)
            result = render_preview(symbol, show_terminals=args.terminals,
                                    show_placeholders=args.placeholders)
            # x = exclusive create. Existing user work must not be overwritten.
            with args.output.open("x", encoding="utf-8") as handle:
                handle.write(result.svg)
            print(f"Prévia gravada: {args.output}")
            if result.unsupported:
                print("ATENÇÃO: elementos não renderizados: " + ", ".join(result.unsupported),
                      file=sys.stderr)
                return 2
            if result.warnings:
                print("Avisos: prévia aproximada para " + ", ".join(result.warnings),
                      file=sys.stderr)
        elif args.command == "audit":
            result = audit_library(args.directory, max_files=args.max_files)
            encoded = json.dumps(result, ensure_ascii=False, indent=2)
            if args.output is None:
                print(encoded)
            else:
                with args.output.open("x", encoding="utf-8") as handle:
                    handle.write(encoded + "\n")
                print(f"Auditoria gravada: {args.output}")
        elif args.command == "project-audit":
            result = load_project(args.file).audit()
            encoded = json.dumps(result, ensure_ascii=False, indent=2)
            if args.output is None:
                print(encoded)
            else:
                with args.output.open("x", encoding="utf-8") as handle:
                    handle.write(encoded + "\n")
                print(f"Auditoria do projeto gravada: {args.output}")
        elif args.command == "project-pdf":
            document = ProjectPreviewer.open(args.file)
            indices = ([int(v) for v in args.sheets.split(",") if v.strip()]
                       if args.sheets.strip() else None)
            destino = exportar_pdf(document, args.output, indices)
            print(f"PDF gravado: {destino}")
        elif args.command == "project-bom":
            destino, linhas = exportar_lista(Path(args.file).read_bytes(), args.output)
            print(f"Lista com {linhas} componente(s) gravada: {destino}")
        elif args.command == "project-preview":
            document = ProjectPreviewer.open(args.file)
            sheet = document.render_sheet(args.sheet, show_terminals=args.terminals)
            with args.output.open("x", encoding="utf-8") as handle:
                handle.write(sheet.svg)
            print(f"Prévia de '{sheet.title}' gravada: {args.output}")
            if sheet.warnings:
                print("ATENÇÃO: visualização experimental: " +
                      ", ".join(f"{name}={count}" for name, count in sheet.warnings),
                      file=sys.stderr)
        return 0
    except (ElementFormatError, ProjectFormatError, ExportError, OSError, ValueError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

