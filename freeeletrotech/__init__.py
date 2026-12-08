"""FreeEletroTech — bancada de desenho elétrico para o FreeCAD.

Lê e grava projetos no formato do QElectroTech (``.qet``) e símbolos ``.elmt``.
Não incorpora arte, código-fonte nem a biblioteca de símbolos do QElectroTech:
usa a instalação local do programa.
"""

__version__ = "1.1.0"

from .qet import (
    Element,
    ElementField,
    ElementFormatError,
    Node,
    Terminal,
    load_element,
    parse_element,
)
from .project import (
    Project,
    ProjectFormatError,
    Sheet,
    load_project,
    parse_project,
)

__all__ = [
    "Element",
    "ElementField",
    "ElementFormatError",
    "Node",
    "Terminal",
    "load_element",
    "parse_element",
    "Project",
    "ProjectFormatError",
    "Sheet",
    "load_project",
    "parse_project",
]

