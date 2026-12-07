"""Inventory metadata and compatibility of an external QET symbol collection."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from .qet import ElementFormatError, load_element
from .svg import render_preview


def audit_library(root: Path, *, max_files: int = 0, max_errors: int = 40) -> dict:
    """Scan symbol definitions without modifying or copying the source assets."""
    if not root.is_dir():
        raise ValueError(f"Diretório não encontrado: {root}")
    if max_files < 0 or max_errors < 0:
        raise ValueError("Os limites de arquivos e de erros não podem ser negativos")

    primitives: Counter[str] = Counter()
    versions: Counter[str] = Counter()
    links: Counter[str] = Counter()
    unsupported: Counter[str] = Counter()
    preview_warnings: Counter[str] = Counter()
    failures: list[dict[str, str]] = []
    files_scanned = parsed = terminals = 0

    for path in sorted(root.rglob("*.elmt")):
        if max_files and files_scanned >= max_files:
            break
        files_scanned += 1
        try:
            symbol = load_element(path)
            preview = render_preview(symbol)
        except (ElementFormatError, OSError, ValueError) as exc:
            if len(failures) < max_errors:
                failures.append({"arquivo": str(path.relative_to(root)), "motivo": str(exc)})
            continue
        parsed += 1
        terminals += len(symbol.terminals)
        versions[symbol.version or "não informado"] += 1
        links[symbol.link_type or "não informado"] += 1
        primitives.update(symbol.primitive_counts())
        unsupported.update(preview.unsupported)
        preview_warnings.update(preview.warnings)

    return {
        "origem": str(root),
        "arquivos_lidos": files_scanned,
        "arquivos_validos": parsed,
        "arquivos_com_erro": files_scanned - parsed,
        "erros_mostrados": failures,
        "terminais_total": terminals,
        "versoes": dict(sorted(versions.items())),
        "tipos_de_vinculo": dict(sorted(links.items())),
        "primitivas_total": dict(sorted(primitives.items())),
        "tipos_ainda_sem_previa": dict(sorted(unsupported.items())),
        "avisos_de_aproximacao_visual": dict(sorted(preview_warnings.items())),
    }

