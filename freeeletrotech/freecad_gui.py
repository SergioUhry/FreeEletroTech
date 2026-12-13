"""FreeCAD central MDI editor for QET schematics (experimental).

The QET original is never overwritten. Connected elements are selection-only
until conductor routing can be handled faithfully.
"""
from __future__ import annotations

from pathlib import Path

from .editor import EditableProject, EditError
from .dxf import exportar_dxf
from . import __version__ as _VERSAO

_Flow = None   # carregado no __init__ do painel (Qt indisponível no import)
from .export import (ExportError, exportar_cabos, exportar_lista,
                     exportar_materiais, exportar_pdf, exportar_relatorio,
                     interpretar_folhas)
from .project import ProjectFormatError
from .schematic import ProjectPreviewer
from .project import terminal_world

_mdi_window = None
_active_panel = None


def _qt():
    try:
        from PySide import QtCore, QtGui, QtWidgets, QtSvg
    except ImportError:
        try:
            from PySide6 import QtCore, QtGui, QtWidgets, QtSvg
        except ImportError:
            from PySide2 import QtCore, QtGui, QtWidgets, QtSvg
    return QtCore, QtGui, QtWidgets, QtSvg


def _enum(QtCore, group: str, member: str):
    nested = getattr(QtCore.Qt, group, QtCore.Qt)
    return getattr(nested, member)


def _recent_path():
    try:
        import FreeCAD as App
        saved = App.ParamGet('User parameter:BaseApp/Preferences/Mod/FreeEletroTech').GetString('LastQET', '')
        if saved and Path(saved).is_file():
            return Path(saved)
    except (ImportError, OSError):
        pass
    example = Path('/usr/share/qelectrotech/examples/industrial.qet')
    return example if example.is_file() else None


def _remember_path(path: Path):
    try:
        import FreeCAD as App
        App.ParamGet('User parameter:BaseApp/Preferences/Mod/FreeEletroTech').SetString('LastQET', str(path))
    except ImportError:
        pass


def show_viewer(*, ask_for_file: bool = True) -> None:
    global _mdi_window
    from FreeCADGui import getMainWindow
    QtCore, QtGui, QtWidgets, QtSvg = _qt()

    class _VectorPage(QtWidgets.QGraphicsItem):
        def __init__(self, renderer, width, height):
            super().__init__()
            self.renderer = renderer
            self.rect = QtCore.QRectF(0, 0, width, height)

        def boundingRect(self):
            return self.rect

        def paint(self, painter, option, widget=None):
            self.renderer.render(painter, self.rect)

    class _ListaSimbolos(QtWidgets.QListWidget):
        """Lista que arrasta símbolos para a folha."""

        def mimeData(self, items):
            dados = QtCore.QMimeData()
            if items:
                caminho = items[0].data(QtCore.Qt.UserRole)
                if caminho:
                    dados.setUrls([QtCore.QUrl.fromLocalFile(str(caminho))])
            return dados

    class _ZoomView(QtWidgets.QGraphicsView):
        painel = None

        def mouseReleaseEvent(self, event):
            painel = getattr(self, 'painel', None)
            if painel is not None and painel._arrastando_vertice is not None:
                cena = self.mapToScene(event.position().toPoint())
                painel.concluir_arraste_vertice(cena)
                event.accept()
                return
            if painel is not None and painel._texto_arrastando is not None:
                cena = self.mapToScene(event.position().toPoint())
                painel.concluir_arraste_texto(cena)
                event.accept()
                return
            super().mouseReleaseEvent(event)
            if self.dragMode() == QtWidgets.QGraphicsView.RubberBandDrag:
                self.setDragMode(QtWidgets.QGraphicsView.NoDrag)
                if painel is not None:
                    indices = {item.index for item in self.scene().selectedItems()
                               if isinstance(item, _Hitbox)}
                    painel.selecionar_janela(indices)

        def mousePressEvent(self, event):
            painel = getattr(self, 'painel', None)
            if painel is not None and event.button() == QtCore.Qt.LeftButton:
                cena = self.mapToScene(event.position().toPoint())
                if painel.simbolo_pendente is None and not painel.modo_fio:
                    posicao_alca = painel.iniciar_arraste_texto(cena)
                    if posicao_alca is not None:
                        painel._alca_ativa = painel._alcas[posicao_alca].data(0)
                        event.accept()
                        return
                    if painel.iniciar_arraste_vertice(cena):
                        event.accept()
                        return
                    if painel.selecionar_fio_no_ponto(cena):
                        event.accept()
                        return
                if painel.simbolo_pendente is not None:
                    painel.inserir_no_ponto(cena)
                    event.accept()
                    return
                if painel.modo_fio:
                    painel.clicar_terminal(cena)
                    event.accept()
                    return
                if self.itemAt(event.position().toPoint()) is None:
                    # clique no vazio: seleção por janela (rubber band)
                    self.setDragMode(QtWidgets.QGraphicsView.RubberBandDrag)
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            painel = getattr(self, 'painel', None)
            if painel is not None and painel._arrastando_vertice is not None:
                painel.atualizar_arraste_vertice(self.mapToScene(event.position().toPoint()))
                event.accept()
                return
            if painel is not None and painel.modo_fio:
                painel.atualizar_previa_fio(self.mapToScene(event.position().toPoint()))
            super().mouseMoveEvent(event)

        def leaveEvent(self, event):
            painel = getattr(self, 'painel', None)
            if painel is not None:
                painel.limpar_previa_fio()
            super().leaveEvent(event)

        def keyPressEvent(self, event):
            painel = getattr(self, 'painel', None)
            tecla = event.key()
            if painel is not None:
                if tecla == QtCore.Qt.Key_Escape:
                    painel.simbolo_pendente = None
                    painel.terminal_origem = None
                    painel.modo_fio = False
                    painel.status.setText('Operação cancelada.')
                    event.accept()
                    return
                if tecla == QtCore.Qt.Key_Delete:
                    if not painel.excluir_condutor_selecionado():
                        painel.excluir_selecionado()
                    event.accept()
                    return
                modificadores = event.modifiers()
                if tecla == QtCore.Qt.Key_D and modificadores & QtCore.Qt.ControlModifier:
                    painel.duplicar_selecionado()
                    event.accept()
                    return
                if tecla == QtCore.Qt.Key_C and modificadores & QtCore.Qt.ControlModifier:
                    painel.copiar_selecionado()
                    event.accept()
                    return
                if tecla == QtCore.Qt.Key_V and modificadores & QtCore.Qt.ControlModifier:
                    painel.colar_componente()
                    event.accept()
                    return
                if tecla == QtCore.Qt.Key_R:
                    if painel.simbolo_pendente is not None:
                        painel.girar_simbolo_pendente()
                        event.accept()
                        return
                    if getattr(painel, '_alca_ativa', None) is not None:
                        painel.girar_texto_selecionado()
                        event.accept()
                        return
            super().keyPressEvent(event)

        def dragEnterEvent(self, event):
            painel = getattr(self, 'painel', None)
            if painel is not None and event.mimeData().hasUrls():
                event.acceptProposedAction()
                return
            super().dragEnterEvent(event)

        def dragMoveEvent(self, event):
            if event.mimeData().hasUrls():
                event.acceptProposedAction()
                return
            super().dragMoveEvent(event)

        def dropEvent(self, event):
            painel = getattr(self, 'painel', None)
            urls = event.mimeData().urls() if painel is not None else []
            if painel is not None and urls:
                caminho = Path(urls[0].toLocalFile())
                if caminho.suffix.lower() == '.qet':
                    painel.abrir_qet(caminho)
                    event.acceptProposedAction()
                    return
                cena = self.mapToScene(event.position().toPoint())
                painel.inserir_simbolo_em(caminho, cena)
                event.acceptProposedAction()
                return
            super().dropEvent(event)

        def wheelEvent(self, event):
            factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
            if 0.06 <= self.transform().m11() * factor <= 25:
                self.scale(factor, factor)
            event.accept()

        def fit_page(self):
            scene = self.scene()
            if scene is not None and not scene.sceneRect().isEmpty():
                self.fitInView(scene.sceneRect(), _enum(QtCore, 'AspectRatioMode', 'KeepAspectRatio'))

    class _Hitbox(QtWidgets.QGraphicsRectItem):
        def __init__(self, panel, index, x, y, angle, bounds, movable):
            super().__init__(*bounds)
            self.panel = panel
            self.index = index
            self.original = QtCore.QPointF(x, y)
            self.movable = movable
            self.setPos(x, y)
            self.setRotation(angle)
            self.setZValue(10 + index * 0.0001)
            self.setBrush(QtGui.QBrush(QtGui.QColor(255, 170, 0, 1)))
            self.setPen(QtGui.QPen(QtGui.QColor(255, 170, 0, 0)))
            flag = QtWidgets.QGraphicsItem
            self.setFlag(getattr(flag, 'ItemIsSelectable'), True)
            if movable:
                self.setFlag(getattr(flag, 'ItemIsMovable'), True)
            self.setAcceptHoverEvents(True)

        def set_highlight(self, selected):
            if selected:
                pen = QtGui.QPen(QtGui.QColor('#f59e0b'))
                pen.setWidthF(1.4)
                pen.setCosmetic(True)
                self.setPen(pen)
                self.setBrush(QtGui.QBrush(QtGui.QColor(245, 158, 11, 25)))
            else:
                self.setPen(QtGui.QPen(QtGui.QColor(255, 170, 0, 0)))
                self.setBrush(QtGui.QBrush(QtGui.QColor(255, 170, 0, 1)))

        def mousePressEvent(self, event):
            try:
                mods = event.modifiers()
                aditivo = bool(mods & (QtCore.Qt.ControlModifier | QtCore.Qt.ShiftModifier))
                self.panel.select_component(self.index, aditivo=aditivo)
                super().mousePressEvent(event)
            except (EditError, RuntimeError):
                # item obsoleto após atualizar a folha: ignora o clique
                event.ignore()

        def mouseReleaseEvent(self, event):
            super().mouseReleaseEvent(event)
            if self.movable:
                moved = self.pos() - self.original
                if abs(moved.x()) > 0.001 or abs(moved.y()) > 0.001:
                    grupo = getattr(self.panel, 'selected_indices', set())
                    if len(grupo) > 1 and self.index in grupo:
                        self.panel.mover_grupo(moved.x(), moved.y())
                    else:
                        self.panel.move_component(self.index, self.pos().x(), self.pos().y())

        def mouseDoubleClickEvent(self, event):
            self.panel.select_component(self.index)
            self.panel.edit_text()
            event.accept()

    def _find_mdi_area(main_window):
        """Use FreeCAD's document workspace instead of a narrow side dock."""
        central = main_window.centralWidget()
        if isinstance(central, QtWidgets.QMdiArea):
            return central
        # Some versions wrap their QMdiArea in another central widget.
        area = main_window.findChild(QtWidgets.QMdiArea)
        if area is None:
            raise RuntimeError('Área de documentos do FreeCAD (QMdiArea) não encontrada')
        return area

    class _PageWindow(QtWidgets.QMdiSubWindow):
        """Document-like MDI window; protect unsaved QET edits on closing."""

        def closeEvent(self, event):
            # O widget interno da janela é o contêiner da vista, não o painel:
            # busca o painel pela referência guardada, sem supor atributos.
            painel = getattr(self.widget(), 'painel_qet', None)
            editor = getattr(painel, 'editor', None)
            if editor is not None and getattr(editor, 'dirty', False):
                answer = QtWidgets.QMessageBox.question(
                    self, 'FreeEletroTech — alterações não salvas',
                    'Há alterações não salvas no esquema. Fechar sem salvar?',
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No,
                )
                if answer != QtWidgets.QMessageBox.Yes:
                    event.ignore()
                    return
            super().closeEvent(event)

    class _Panel(QtWidgets.QWidget):
        def __init__(self, parent=None, scene=None, view=None):
            super().__init__(parent)
            self._view_externo = view is not None
            self.project: ProjectPreviewer | None = None
            self.editor: EditableProject | None = None
            self.path: Path | None = None
            self.selected_index: int | None = None
            self.hitboxes = {}
            self.renderer = None
            self.biblioteca = None
            self._recentes = []
            self.simbolo_pendente = None
            self.orientacao_pendente = 0
            self.grade_mm = 10.0
            self._favoritos_cache = None
            self.snap_terminais = True
            self.terminal_origem = None
            self.modo_fio = False
            self.selected_wire = None
            self.selected_indices = set()
            self._vertices = []
            self._arrastando_vertice = None
            self._texto_arrastando = None
            self._alcas = []
            self._alca_ativa = None
            self._previa_fio = None
            self._marcadores = []
            self._scene = scene if scene is not None else QtWidgets.QGraphicsScene(self)

            # O painel vive num dock que o usuário redimensiona (ou ancora embaixo).
            # O conteúdo fica numa área de rolagem para nada ser cortado quando o
            # dock estreita; a folha é retangular e o desenho precisa da largura.
            from .flowlayout import FlowLayout as _FlowLayout
            global _Flow
            _Flow = _FlowLayout

            self._conteudo = QtWidgets.QWidget()
            outer = QtWidgets.QVBoxLayout(self._conteudo)
            outer.setContentsMargins(6, 6, 6, 6)
            outer.setSpacing(5)
            _rolagem = QtWidgets.QScrollArea(self)
            _rolagem.setWidgetResizable(True)
            _rolagem.setFrameShape(QtWidgets.QFrame.NoFrame)
            _rolagem.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
            _rolagem.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAsNeeded)
            _rolagem.setWidget(self._conteudo)
            _raiz = QtWidgets.QVBoxLayout(self)
            _raiz.setContentsMargins(0, 0, 0, 0)
            _raiz.setSpacing(0)
            _raiz.addWidget(_rolagem)
            self.setMinimumWidth(280)

            controls = _Flow()
            self.novo_button = QtWidgets.QPushButton('Novo projeto')
            self.novo_button.setToolTip('Cria um projeto QET novo, com uma folha em branco')
            self.novo_button.clicked.connect(self.novo_projeto)
            controls.addWidget(self.novo_button)
            self.open_button = QtWidgets.QPushButton('Abrir .qet…')
            self.open_button.setToolTip('Abre um projeto QET existente')
            self.open_button.clicked.connect(self.choose_file)
            controls.addWidget(self.open_button)
            self.page_box = QtWidgets.QComboBox()
            self.page_box.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.page_box.setMinimumContentsLength(12)
            self.page_box.setEnabled(False)
            self.page_box.setMinimumWidth(180)
            self.page_box.currentIndexChanged.connect(self.select_sheet)
            controls.addWidget(self.page_box)
            self.fit_button = QtWidgets.QPushButton('Enquadrar')
            self.fit_button.clicked.connect(lambda: self.view.fit_page())
            controls.addWidget(self.fit_button)
            outer.addLayout(controls)

            edit_controls = _Flow()
            self.component_box = QtWidgets.QComboBox()
            self.component_box.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.component_box.setMinimumContentsLength(10)
            self.component_box.setMinimumWidth(130)
            self.component_box.setEnabled(False)
            self.component_box.currentIndexChanged.connect(self.select_component)
            edit_controls.addWidget(self.component_box)
            self.text_button = QtWidgets.QPushButton('Editar texto')
            self.text_button.clicked.connect(self.edit_text)
            edit_controls.addWidget(self.text_button)
            self.position_button = QtWidgets.QPushButton('Posição X/Y…')
            self.position_button.clicked.connect(self.edit_position)
            edit_controls.addWidget(self.position_button)
            self.rotate_button = QtWidgets.QPushButton('Girar 90°')
            self.rotate_button.clicked.connect(self.rotate_component)
            edit_controls.addWidget(self.rotate_button)
            self.undo_button = QtWidgets.QPushButton('Desfazer')
            self.undo_button.clicked.connect(self.undo)
            edit_controls.addWidget(self.undo_button)
            self.redo_button = QtWidgets.QPushButton('Refazer')
            self.redo_button.clicked.connect(self.redo)
            edit_controls.addWidget(self.redo_button)
            self.botao_salvar = QtWidgets.QPushButton('Salvar')
            self.botao_salvar.setToolTip('Grava sobre o arquivo aberto (guarda .bak da versão anterior)')
            self.botao_salvar.clicked.connect(self.salvar_projeto)
            edit_controls.addWidget(self.botao_salvar)
            self.save_button = QtWidgets.QPushButton('Salvar cópia…')
            self.save_button.clicked.connect(self.save_copy)
            edit_controls.addWidget(self.save_button)
            outer.addLayout(edit_controls)

            self.file_label = QtWidgets.QLabel('Nenhum projeto carregado')
            self.file_label.setWordWrap(True)
            outer.addWidget(self.file_label)

            caixa_biblioteca = QtWidgets.QGroupBox('Biblioteca QElectroTech', self)
            vb = QtWidgets.QVBoxLayout(caixa_biblioteca)
            self.combo_categoria = QtWidgets.QComboBox()
            self.combo_categoria.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.combo_categoria.setMinimumContentsLength(12)
            self.combo_categoria.addItem('Todas as categorias', '')
            self.combo_categoria.currentIndexChanged.connect(self.filtrar_categoria)
            vb.addWidget(self.combo_categoria)
            self.campo_busca = QtWidgets.QLineEdit()
            self.campo_busca.setPlaceholderText('Pesquisar símbolo… (ex.: contator, disjuntor)')
            self.campo_busca.returnPressed.connect(
                lambda: self.pesquisar_biblioteca(self.campo_busca.text()))
            vb.addWidget(self.campo_busca)
            self.lista_biblioteca = _ListaSimbolos()
            self.lista_biblioteca.setDragEnabled(True)
            self.lista_biblioteca.setDragDropMode(QtWidgets.QAbstractItemView.DragOnly)
            self.lista_biblioteca.setMinimumWidth(150)
            vb.addWidget(self.lista_biblioteca, 1)
            self.combo_variante = QtWidgets.QComboBox()
            self.combo_variante.setSizeAdjustPolicy(
                QtWidgets.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            self.combo_variante.setMinimumContentsLength(10)
            self.combo_variante.setToolTip('Variante do símbolo (cor do sinaleiro, contato NA/NF…)')
            self.combo_variante.setEnabled(False)
            self.combo_variante.currentIndexChanged.connect(self.trocar_variante)
            vb.addWidget(QtWidgets.QLabel('Variante:'))
            vb.addWidget(self.combo_variante)
            linha_fav = QtWidgets.QHBoxLayout()
            self.botao_favorito = QtWidgets.QPushButton('☆ Favoritar')
            self.botao_favorito.setToolTip('Marca/desmarca o símbolo como favorito')
            self.botao_favorito.clicked.connect(self.alternar_favorito)
            linha_fav.addWidget(self.botao_favorito)
            vb.addLayout(linha_fav)
            linha_bib_botoes = _Flow()
            self.botao_novo_simbolo = QtWidgets.QPushButton('Novo símbolo…')
            self.botao_novo_simbolo.setToolTip('Cria um símbolo .elmt na sua coleção')
            self.botao_novo_simbolo.clicked.connect(
                lambda: self.abrir_editor_de_simbolo())
            linha_bib_botoes.addWidget(self.botao_novo_simbolo)
            self.botao_editar_simbolo = QtWidgets.QPushButton('Editar símbolo…')
            self.botao_editar_simbolo.setToolTip('Abre o símbolo escolhido para editar e salvar como novo')
            self.botao_editar_simbolo.clicked.connect(self.editar_simbolo_escolhido)
            linha_bib_botoes.addWidget(self.botao_editar_simbolo)
            vb.addLayout(linha_bib_botoes)
            self.rotulo_contagem = QtWidgets.QLabel('')
            vb.addWidget(self.rotulo_contagem)
            self.previa_simbolo = QtWidgets.QLabel('Selecione um símbolo')
            self.previa_simbolo.setAlignment(QtCore.Qt.AlignCenter)
            self.previa_simbolo.setMinimumHeight(70)
            self.previa_simbolo.setStyleSheet('background:#ffffff;border:1px solid #cbd5e1')
            vb.addWidget(self.previa_simbolo)
            self.lista_biblioteca.currentItemChanged.connect(self.mostrar_previa)
            grupo_projeto = QtWidgets.QGroupBox('Projeto e folhas')
            linha_proj = QtWidgets.QVBoxLayout(grupo_projeto)
            self.rotulo_folhas = QtWidgets.QLabel('Folhas do projeto:')
            linha_proj.addWidget(self.rotulo_folhas)
            linha_folhas = _Flow()
            self.botao_nova_folha = QtWidgets.QPushButton('Nova folha')
            self.botao_nova_folha.clicked.connect(self.nova_folha)
            linha_folhas.addWidget(self.botao_nova_folha)
            self.botao_duplicar_folha = QtWidgets.QPushButton('Duplicar')
            self.botao_duplicar_folha.setToolTip('Duplica a folha atual (novos UUIDs)')
            self.botao_duplicar_folha.clicked.connect(self.duplicar_folha)
            linha_folhas.addWidget(self.botao_duplicar_folha)
            self.botao_subir_folha = QtWidgets.QPushButton('▲')
            self.botao_subir_folha.setToolTip('Move a folha para cima')
            self.botao_subir_folha.setFixedWidth(28)
            self.botao_subir_folha.clicked.connect(lambda: self.mover_folha(-1))
            linha_folhas.addWidget(self.botao_subir_folha)
            self.botao_descer_folha = QtWidgets.QPushButton('▼')
            self.botao_descer_folha.setToolTip('Move a folha para baixo')
            self.botao_descer_folha.setFixedWidth(28)
            self.botao_descer_folha.clicked.connect(lambda: self.mover_folha(1))
            linha_folhas.addWidget(self.botao_descer_folha)
            self.botao_renomear_folha = QtWidgets.QPushButton('Renomear')
            self.botao_renomear_folha.clicked.connect(self.renomear_folha)
            linha_folhas.addWidget(self.botao_renomear_folha)
            linha_proj.addLayout(linha_folhas)
            self.botao_excluir_folha = QtWidgets.QPushButton('Excluir folha')
            self.botao_excluir_folha.clicked.connect(self.excluir_folha)
            linha_proj.addWidget(self.botao_excluir_folha)

            linha_carimbo = QtWidgets.QGridLayout()
            self.campo_empresa = QtWidgets.QLineEdit()
            self.campo_empresa.setPlaceholderText('Empresa')
            self.campo_cliente = QtWidgets.QLineEdit()
            self.campo_cliente.setPlaceholderText('Cliente')
            self.campo_responsavel = QtWidgets.QLineEdit()
            self.campo_responsavel.setPlaceholderText('Responsável')
            self.campo_escala = QtWidgets.QLineEdit()
            self.campo_escala.setPlaceholderText('Escala (ex.: 1:50)')
            linha_carimbo.addWidget(QtWidgets.QLabel('Empresa:'), 0, 0)
            linha_carimbo.addWidget(self.campo_empresa, 0, 1)
            linha_carimbo.addWidget(QtWidgets.QLabel('Cliente:'), 1, 0)
            linha_carimbo.addWidget(self.campo_cliente, 1, 1)
            linha_carimbo.addWidget(QtWidgets.QLabel('Responsável:'), 2, 0)
            linha_carimbo.addWidget(self.campo_responsavel, 2, 1)
            linha_carimbo.addWidget(QtWidgets.QLabel('Escala:'), 3, 0)
            linha_carimbo.addWidget(self.campo_escala, 3, 1)
            self.botao_carimbo = QtWidgets.QPushButton('Aplicar carimbo')
            self.botao_carimbo.clicked.connect(self.aplicar_carimbo)
            linha_carimbo.addWidget(self.botao_carimbo, 4, 0, 1, 2)
            linha_proj.addLayout(linha_carimbo)

            grupo_desenho = QtWidgets.QGroupBox('Desenho')
            coluna_desenho = QtWidgets.QVBoxLayout(grupo_desenho)
            linha_bib = _Flow()
            self.botao_inserir = QtWidgets.QPushButton('Inserir símbolo')
            self.botao_inserir.clicked.connect(self.preparar_insercao)
            linha_bib.addWidget(self.botao_inserir)
            self.botao_inserir.setToolTip('Insere o símbolo escolhido: clique depois na folha')
            self.botao_fio = QtWidgets.QPushButton('Condutor')
            self.botao_fio.setCheckable(True)
            self.botao_fio.toggled.connect(self.alternar_modo_fio)
            linha_bib.addWidget(self.botao_fio)
            self.botao_fio.setToolTip('Liga dois terminais: clique na origem e no destino (Esc encerra)')
            coluna_desenho.addLayout(linha_bib)
            linha_snap = _Flow()
            linha_snap.addWidget(QtWidgets.QLabel('Grade:'))
            self.combo_grade = QtWidgets.QComboBox()
            for texto, valor in (('1 mm', 1.0), ('2,5 mm', 2.5), ('5 mm', 5.0),
                                 ('10 mm', 10.0), ('20 mm', 20.0)):
                self.combo_grade.addItem(texto, valor)
            self.combo_grade.setCurrentIndex(3)
            self.combo_grade.currentIndexChanged.connect(self.mudar_grade)
            linha_snap.addWidget(self.combo_grade)
            self.caixa_snap = QtWidgets.QCheckBox('Snap a terminais')
            self.caixa_snap.setChecked(True)
            self.caixa_snap.stateChanged.connect(self.mudar_snap)
            linha_snap.addWidget(self.caixa_snap)
            coluna_desenho.addLayout(linha_snap)
            vb.addWidget(grupo_desenho)
            grupo_edicao = QtWidgets.QGroupBox('Edição')
            linha_ed = _Flow(grupo_edicao)      # o layout pertence ao grupo
            linha_ed.setSpacing(4)

            def _na_grade(botao):
                linha_ed.addWidget(botao)

            self.botao_excluir = QtWidgets.QPushButton('Excluir')
            self.botao_excluir.clicked.connect(self.excluir_selecionado)
            _na_grade(self.botao_excluir)
            self.botao_duplicar = QtWidgets.QPushButton('Duplicar')
            self.botao_duplicar.clicked.connect(self.duplicar_selecionado)
            _na_grade(self.botao_duplicar)
            self.botao_copiar = QtWidgets.QPushButton('Copiar')
            self.botao_copiar.clicked.connect(self.copiar_selecionado)
            _na_grade(self.botao_copiar)
            self.botao_colar = QtWidgets.QPushButton('Colar')
            self.botao_colar.clicked.connect(self.colar_componente)
            _na_grade(self.botao_colar)
            self.botao_alinhar = QtWidgets.QToolButton()
            self.botao_alinhar.setText('Alinhar')
            self.botao_alinhar.setPopupMode(QtWidgets.QToolButton.InstantPopup)
            menu_alinhar = QtWidgets.QMenu(self.botao_alinhar)
            for rotulo, modo in (('Esquerda', 'esquerda'), ('Direita', 'direita'),
                                 ('Topo', 'topo'), ('Base', 'base'),
                                 ('Centro horizontal', 'centro_h'),
                                 ('Centro vertical', 'centro_v')):
                acao = menu_alinhar.addAction(rotulo)
                acao.triggered.connect(lambda _c=False, m=modo: self.alinhar_selecao(m))
            self.botao_alinhar.setMenu(menu_alinhar)
            _na_grade(self.botao_alinhar)
            self.botao_distribuir = QtWidgets.QToolButton()
            self.botao_distribuir.setText('Distribuir')
            self.botao_distribuir.setPopupMode(QtWidgets.QToolButton.InstantPopup)
            menu_distribuir = QtWidgets.QMenu(self.botao_distribuir)
            for rotulo, eixo in (('Horizontal', 'horizontal'), ('Vertical', 'vertical')):
                acao = menu_distribuir.addAction(rotulo)
                acao.triggered.connect(lambda _c=False, e=eixo: self.distribuir_selecao(e))
            self.botao_distribuir.setMenu(menu_distribuir)
            _na_grade(self.botao_distribuir)
            self.botao_vincular = QtWidgets.QPushButton('Vincular')
            self.botao_vincular.setToolTip('Cria referência cruzada entre os dois componentes '
                                           'selecionados (ex.: bobina e contato auxiliar)')
            self.botao_vincular.clicked.connect(self.vincular_selecionados)
            _na_grade(self.botao_vincular)
            self.botao_desvincular = QtWidgets.QPushButton('Desvincular')
            self.botao_desvincular.clicked.connect(self.desvincular_selecionado)
            _na_grade(self.botao_desvincular)
            self.botao_renumerar = QtWidgets.QPushButton('Renumerar')
            self.botao_renumerar.setToolTip('Renumera as identificações por tipo: -Q1, -F1, '
                                            '-K1, -K1.1…')
            self.botao_renumerar.clicked.connect(self.renumerar_componentes)
            _na_grade(self.botao_renumerar)
            self.botao_renumerar_cabos = QtWidgets.QPushButton('Renumerar cabos')
            self.botao_renumerar_cabos.setToolTip('Renomeia os cabos em sequência (W1, W2…)')
            self.botao_renumerar_cabos.clicked.connect(self.renumerar_cabos)
            _na_grade(self.botao_renumerar_cabos)
            self.botao_numerar = QtWidgets.QPushButton('Numerar fios')
            self.botao_numerar.setToolTip('Numera os condutores da folha que ainda estão sem número')
            self.botao_numerar.clicked.connect(self.numerar_fios)
            _na_grade(self.botao_numerar)
            vb.addWidget(grupo_edicao)

            grupo_verificacao = QtWidgets.QGroupBox('Verificação elétrica')
            linha_ver = QtWidgets.QHBoxLayout(grupo_verificacao)
            self.botao_verificar = QtWidgets.QPushButton('Verificar projeto')
            self.botao_verificar.clicked.connect(self.verificar_projeto)
            linha_ver.addWidget(self.botao_verificar)
            self.botao_verificar_folha = QtWidgets.QPushButton('Esta folha')
            self.botao_verificar_folha.clicked.connect(self.verificar_folha)
            linha_ver.addWidget(self.botao_verificar_folha)
            vb.addWidget(grupo_verificacao)
            self.lista_problemas = QtWidgets.QListWidget()
            self.lista_problemas.setMinimumWidth(140)
            self.lista_problemas.setMaximumHeight(130)
            self.lista_problemas.itemDoubleClicked.connect(self.ir_para_problema)
            vb.addWidget(self.lista_problemas)
            self.rotulo_verificacao = QtWidgets.QLabel('Nenhuma verificação executada')
            self.rotulo_verificacao.setWordWrap(True)
            vb.addWidget(self.rotulo_verificacao)

            grupo_fundo = QtWidgets.QGroupBox('Fundo de folha')
            linha_fundo = _Flow(grupo_fundo)
            self.botao_fundo = QtWidgets.QPushButton('Importar DXF…')
            self.botao_fundo.setToolTip('Usa um DXF (planta/leiaute) como referência da folha')
            self.botao_fundo.clicked.connect(self.importar_fundo_dxf)
            linha_fundo.addWidget(self.botao_fundo)
            self.botao_fundo_pdf = QtWidgets.QPushButton('Planta (PDF)…')
            self.botao_fundo_pdf.setToolTip(
                'Converte a 1ª página de um PDF (planta) em imagem de fundo')
            self.botao_fundo_pdf.clicked.connect(self.importar_fundo_pdf)
            linha_fundo.addWidget(self.botao_fundo_pdf)
            self.botao_fundo_techdraw = QtWidgets.QPushButton('Do TechDraw…')
            self.botao_fundo_techdraw.setToolTip(
                'Usa uma vista de página do TechDraw (.FCStd) como fundo da folha')
            self.botao_fundo_techdraw.clicked.connect(self.importar_fundo_techdraw)
            linha_fundo.addWidget(self.botao_fundo_techdraw)
            self.botao_fundo_imagem = QtWidgets.QPushButton('Planta (imagem)…')
            self.botao_fundo_imagem.setToolTip(
                'Usa uma imagem da planta (PNG/JPG) como fundo para desenhar o elétrico')
            self.botao_fundo_imagem.clicked.connect(self.importar_fundo_imagem)
            linha_fundo.addWidget(self.botao_fundo_imagem)
            self.botao_sem_fundo = QtWidgets.QPushButton('Remover fundo')
            self.botao_sem_fundo.clicked.connect(self.remover_fundo)
            linha_fundo.addWidget(self.botao_sem_fundo)
            vb.addWidget(grupo_fundo)
            grupo_comp = QtWidgets.QGroupBox('Componentes')
            coluna_comp = QtWidgets.QVBoxLayout(grupo_comp)
            self.filtro_componentes = QtWidgets.QLineEdit()
            self.filtro_componentes.setPlaceholderText('Filtrar por identificação, símbolo ou folha…')
            self.filtro_componentes.textChanged.connect(lambda _t: self.listar_componentes())
            coluna_comp.addWidget(self.filtro_componentes)
            self.tabela_componentes = QtWidgets.QTableWidget(0, 4)
            self.tabela_componentes.setHorizontalHeaderLabels(
                ['Folha', 'Identificação', 'Símbolo', 'Referências'])
            self.tabela_componentes.horizontalHeader().setStretchLastSection(True)
            self.tabela_componentes.setMinimumWidth(140)
            self.tabela_componentes.setSelectionBehavior(
                QtWidgets.QAbstractItemView.SelectRows)
            self.tabela_componentes.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            self.tabela_componentes.setMaximumHeight(120)
            self.tabela_componentes.cellDoubleClicked.connect(self.ir_para_componente)
            coluna_comp.addWidget(self.tabela_componentes)
            vb.addWidget(grupo_comp)
            grupo_fios = QtWidgets.QGroupBox('Condutores')
            coluna_fios = QtWidgets.QVBoxLayout(grupo_fios)
            self.filtro_fios = QtWidgets.QLineEdit()
            self.filtro_fios.setPlaceholderText('Filtrar por nº, cabo, seção ou folha…')
            self.filtro_fios.textChanged.connect(lambda _t: self.listar_condutores())
            coluna_fios.addWidget(self.filtro_fios)
            self.tabela_fios = QtWidgets.QTableWidget(0, 5)
            self.tabela_fios.setHorizontalHeaderLabels(
                ['Folha', 'Nº', 'Cabo', 'Seção', 'De → Para'])
            self.tabela_fios.horizontalHeader().setStretchLastSection(True)
            self.tabela_fios.setMinimumWidth(140)
            self.tabela_fios.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
            self.tabela_fios.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            self.tabela_fios.setMaximumHeight(130)
            self.tabela_fios.cellDoubleClicked.connect(self.ir_para_condutor)
            coluna_fios.addWidget(self.tabela_fios)
            vb.addWidget(grupo_fios)
            grupo_export = QtWidgets.QGroupBox('Exportar')
            linha_export = _Flow(grupo_export)
            self.botao_pdf = QtWidgets.QPushButton('PDF…')
            self.botao_pdf.setToolTip('Exporta as folhas em PDF (escolhe intervalo e escala)')
            self.botao_pdf.clicked.connect(self.exportar_pdf_escolhendo)
            linha_export.addWidget(self.botao_pdf)
            self.botao_dxf = QtWidgets.QPushButton('DXF…')
            self.botao_dxf.setToolTip('Exporta as folhas em DXF (para QCAD/LibreCAD)')
            self.botao_dxf.clicked.connect(self.exportar_dxf_escolhendo)
            linha_export.addWidget(self.botao_dxf)
            self.botao_comparar = QtWidgets.QPushButton('Comparar…')
            self.botao_comparar.setToolTip('Compara o projeto atual com outra versão .qet')
            self.botao_comparar.clicked.connect(self.comparar_versoes)
            linha_export.addWidget(self.botao_comparar)
            self.botao_prancha = QtWidgets.QPushButton('Prancha…')
            self.botao_prancha.setToolTip('Monta a prancha no TechDraw (imprimir ou salvar .FCStd)')
            self.botao_prancha.clicked.connect(self.montar_prancha)
            linha_export.addWidget(self.botao_prancha)
            self.botao_relatorio = QtWidgets.QPushButton('Relatório HTML…')
            self.botao_relatorio.setToolTip('Relatório com desenho, materiais, cabos e verificação')
            self.botao_relatorio.clicked.connect(self.exportar_relatorio_escolhendo)
            linha_export.addWidget(self.botao_relatorio)
            self.botao_materiais = QtWidgets.QPushButton('Materiais CSV…')
            self.botao_materiais.setToolTip('Lista consolidada: componentes, cabos e condutores')
            self.botao_materiais.clicked.connect(self.exportar_materiais_escolhendo)
            linha_export.addWidget(self.botao_materiais)
            self.botao_cabos = QtWidgets.QPushButton('Cabos CSV…')
            self.botao_cabos.setToolTip('Lista de cabos: fios, seção, cor e pontas')
            self.botao_cabos.clicked.connect(self.exportar_cabos_escolhendo)
            linha_export.addWidget(self.botao_cabos)
            self.botao_lista = QtWidgets.QPushButton('Lista CSV…')
            self.botao_lista.clicked.connect(self.exportar_lista_escolhendo)
            linha_export.addWidget(self.botao_lista)
            vb.addWidget(grupo_export)
            grupo_prop = QtWidgets.QGroupBox('Propriedades')
            grade = QtWidgets.QGridLayout(grupo_prop)
            self.rotulo_simbolo = QtWidgets.QLabel('—')
            self.rotulo_simbolo.setWordWrap(True)
            grade.addWidget(QtWidgets.QLabel('Símbolo:'), 0, 0)
            grade.addWidget(self.rotulo_simbolo, 0, 1, 1, 3)
            self.campo_ident = QtWidgets.QLineEdit()
            grade.addWidget(QtWidgets.QLabel('Identificação:'), 1, 0)
            grade.addWidget(self.campo_ident, 1, 1, 1, 3)
            self.campo_pos_x = QtWidgets.QDoubleSpinBox()
            self.campo_pos_x.setRange(-20000, 20000)
            self.campo_pos_x.setDecimals(1)
            self.campo_pos_y = QtWidgets.QDoubleSpinBox()
            self.campo_pos_y.setRange(-20000, 20000)
            self.campo_pos_y.setDecimals(1)
            grade.addWidget(QtWidgets.QLabel('X:'), 2, 0)
            grade.addWidget(self.campo_pos_x, 2, 1)
            grade.addWidget(QtWidgets.QLabel('Y:'), 2, 2)
            grade.addWidget(self.campo_pos_y, 2, 3)
            self.combo_rotacao = QtWidgets.QComboBox()
            for angulo, valor in (('0°', 0), ('90°', 1), ('180°', 2), ('270°', 3)):
                self.combo_rotacao.addItem(angulo, valor)
            grade.addWidget(QtWidgets.QLabel('Rotação:'), 3, 0)
            grade.addWidget(self.combo_rotacao, 3, 1)
            self.campo_numero_fio = QtWidgets.QLineEdit()
            self.campo_numero_fio.setPlaceholderText('ex.: 1, 2, L1')
            self.campo_numero_fio.setToolTip('Número/identificação do condutor selecionado')
            self.campo_numero_fio.editingFinished.connect(self.aplicar_numero_fio)
            grade.addWidget(QtWidgets.QLabel('Nº do fio:'), 6, 0)
            grade.addWidget(self.campo_numero_fio, 6, 1, 1, 3)
            self.campo_cabo = QtWidgets.QLineEdit()
            self.campo_cabo.setPlaceholderText('ex.: W1')
            self.campo_cabo.setToolTip('Cabo ao qual o condutor pertence (agrupa fios)')
            self.campo_cabo.editingFinished.connect(self.aplicar_cabo)
            self.campo_secao = QtWidgets.QLineEdit()
            self.campo_secao.setPlaceholderText('ex.: 1.5')
            self.campo_secao.setToolTip('Seção do condutor em mm²')
            self.campo_secao.editingFinished.connect(self.aplicar_secao)
            grade.addWidget(QtWidgets.QLabel('Cabo:'), 7, 0)
            grade.addWidget(self.campo_cabo, 7, 1)
            grade.addWidget(QtWidgets.QLabel('Seção:'), 7, 2)
            grade.addWidget(self.campo_secao, 7, 3)
            self.botao_aplicar = QtWidgets.QPushButton('Aplicar')
            self.botao_aplicar.clicked.connect(self.aplicar_propriedades)
            grade.addWidget(self.botao_aplicar, 3, 2, 1, 2)
            self.lista_textos = QtWidgets.QListWidget()
            self.lista_textos.setMaximumHeight(70)
            self.lista_textos.setMinimumWidth(120)
            self.lista_textos.itemDoubleClicked.connect(lambda _i: self.editar_texto_escolhido())
            self.lista_textos.currentRowChanged.connect(self._mostrar_fonte_do_texto)
            self.campo_fonte = QtWidgets.QDoubleSpinBox()
            self.campo_fonte.setRange(4, 40)
            self.campo_fonte.setDecimals(1)
            self.campo_fonte.setSingleStep(0.5)
            self.campo_fonte.setValue(7)
            self.campo_fonte.setToolTip('Tamanho da fonte do texto escolhido na lista')
            self.campo_fonte.editingFinished.connect(self.aplicar_tamanho_fonte)
            grade.addWidget(QtWidgets.QLabel('Textos:'), 4, 0)
            grade.addWidget(self.lista_textos, 4, 1, 1, 2)
            grade.addWidget(self.campo_fonte, 4, 3)
            self.tabela_atributos = QtWidgets.QTableWidget(0, 2)
            self.tabela_atributos.setHorizontalHeaderLabels(['Atributo', 'Valor'])
            self.tabela_atributos.horizontalHeader().setStretchLastSection(True)
            self.tabela_atributos.setMaximumHeight(90)
            self.tabela_atributos.setMinimumWidth(140)
            self.tabela_atributos.itemChanged.connect(self.atributo_alterado)
            grade.addWidget(QtWidgets.QLabel('Atributos:'), 5, 0)
            grade.addWidget(self.tabela_atributos, 5, 1, 1, 3)
            vb.addWidget(grupo_prop)
            vb.addWidget(grupo_projeto)
            if not self._view_externo:
                caixa_biblioteca.setMaximumWidth(320)

            self.caixa_grade = QtWidgets.QCheckBox('Grade pontilhada')
            self.caixa_grade.setChecked(True)
            self.caixa_grade.toggled.connect(lambda _v: self.select_sheet(
                self.page_box.currentIndex(), preserve_zoom=True))
            vb.addWidget(self.caixa_grade)

            self.view = view if view is not None else _ZoomView(self)
            self.view.painel = self
            self.view.setAcceptDrops(True)
            self.view.setDragMode(QtWidgets.QGraphicsView.NoDrag)
            self.view.setScene(self._scene)
            no_drag = getattr(QtWidgets.QGraphicsView, 'NoDrag', None)
            if no_drag is None:
                no_drag = QtWidgets.QGraphicsView.DragMode.NoDrag
            self.view.setDragMode(no_drag)
            antialias = getattr(QtGui.QPainter, 'Antialiasing', None)
            if antialias is None:
                antialias = QtGui.QPainter.RenderHint.Antialiasing
            self.view.setRenderHint(antialias, True)
            self.view.setBackgroundBrush(QtGui.QBrush(QtGui.QColor('#e8edf2')))
            self._rolagem = rolagem = QtWidgets.QScrollArea()
            rolagem.setWidgetResizable(True)
            rolagem.setMinimumWidth(0 if self._view_externo else 300)
            rolagem.setWidget(caixa_biblioteca)

            corpo = QtWidgets.QHBoxLayout()
            corpo.addWidget(rolagem, 1)
            if not self._view_externo:
                corpo.addWidget(self.view, 1)
            outer.addLayout(corpo, 1)

            self.status = QtWidgets.QLabel(f'FreeEletroTech v{_VERSAO} · originais protegidos')
            self.status.setWordWrap(True)
            if not self._view_externo:
                outer.addWidget(self.status)
            self._update_buttons()
            try:
                self.popular_categorias()
                self.pesquisar_biblioteca('')
            except Exception:
                pass

        def _update_document_title(self):
            title = f'FreeEletroTech v{_VERSAO} — Editor QET'
            if self.path is not None:
                title = f'{self.path.name} — FreeEletroTech'
                if self.page_box.currentIndex() >= 0:
                    title += f' — {self.page_box.currentIndex() + 1:02d}'
                if self.editor is not None and self.editor.dirty:
                    title += ' *'
            host = self.parentWidget()
            if isinstance(host, QtWidgets.QMdiSubWindow):
                host.setWindowTitle(title)

        def selecionar_janela(self, indices):
            """Seleção múltipla por janela (rubber band)."""
            indices = {int(i) for i in indices}
            self.selected_indices = indices
            self.selected_index = sorted(indices)[0] if indices else None
            self._destacar_selecao()
            if indices:
                self.status.setText(f'{len(indices)} componente(s) selecionado(s) pela janela '
                                    '— arraste ou use Alinhar/Distribuir.')
            self._update_buttons()

        def _preencher_problemas(self, problemas):
            cores = {'erro': '#b91c1c', 'aviso': '#b45309', 'info': '#0369a1'}
            self.lista_problemas.clear()
            for problema in problemas:
                item = QtWidgets.QListWidgetItem(problema.texto)
                item.setForeground(QtGui.QBrush(QtGui.QColor(
                    cores.get(problema.severidade, '#111827'))))
                item.setData(QtCore.Qt.UserRole,
                             (problema.folha, problema.componente, problema.condutor))
                self.lista_problemas.addItem(item)
            from .inspection import resumo
            contagem = resumo(problemas)
            self.rotulo_verificacao.setText(
                f"{contagem.get('erro', 0)} erro(s) · {contagem.get('aviso', 0)} aviso(s) · "
                f"{contagem.get('info', 0)} informação(ões) — duplo clique para localizar")

        def verificar_projeto(self):
            if self.editor is None:
                self.status.setText('Abra um projeto primeiro.')
                return
            try:
                problemas = self.editor.electrical_report()
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Verificação', str(exc))
                return
            self._preencher_problemas(problemas)
            self.status.setText(f'Verificação concluída: {len(problemas)} item(ns).')

        def verificar_folha(self):
            if self.editor is None:
                return
            try:
                problemas = self.editor.electrical_report(self.page_box.currentIndex())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Verificação', str(exc))
                return
            self._preencher_problemas(problemas)
            self.status.setText(f'Folha {self.page_box.currentIndex() + 1}: '
                                f'{len(problemas)} item(ns).')

        def ir_para_problema(self, item):
            dados = item.data(QtCore.Qt.UserRole)
            if not dados:
                return
            folha, componente, condutor = dados
            if 0 <= folha < self.page_box.count() and folha != self.page_box.currentIndex():
                self.page_box.setCurrentIndex(folha)
            if componente is not None:
                self.select_component(componente)
                caixa = self.hitboxes.get(componente)
                if caixa is not None:
                    self.view.centerOn(caixa)
            elif condutor is not None:
                self.selected_wire = condutor
                self._desenhar_vertices()
                pontos = self._geometria_fio(condutor)
                if pontos:
                    self.view.centerOn(QtCore.QPointF(*pontos[len(pontos) // 2]))
            self.status.setText(item.text())

        def _alcas_texto_visiveis(self):
            return [item for item in getattr(self, '_alcas', [])]

        def _desenhar_alcas_texto(self):
            for item in list(getattr(self, '_alcas', [])):
                try:
                    if item.scene() is not None:
                        self._scene.removeItem(item)
                except RuntimeError:
                    pass
            self._alcas = []
            if self.editor is None or self.selected_index is None:
                return
            try:
                itens = self.editor.text_geometry(self.page_box.currentIndex(),
                                                  self.selected_index)
                info = self.editor.component_info(self.page_box.currentIndex(),
                                                  self.selected_index)
            except Exception:
                return
            simbolo = None
            if self.project is not None:
                from .qet import load_element
                for candidato in self.project.project.sheets[self.page_box.currentIndex()].components:
                    if candidato.index == self.selected_index:
                        try:
                            simbolo = load_element(candidato.symbol_path)
                        except Exception:
                            simbolo = None
                        break
            hx = getattr(simbolo, 'hotspot_x', 0)
            hy = getattr(simbolo, 'hotspot_y', 0)
            giros = info['orientacao'] % 4
            base_x, base_y = info['x'] - hx, info['y'] - hy
            caneta = QtGui.QPen(QtGui.QColor('#7c3aed'))
            caneta.setCosmetic(True)
            caneta.setWidthF(1.2)
            for item in itens:
                lx, ly = item['x'], item['y']
                for _ in range(giros):
                    lx, ly = -ly, lx
                alca = QtWidgets.QGraphicsRectItem(base_x + lx - 3, base_y + ly - 3, 6, 6)
                alca.setPen(caneta)
                alca.setBrush(QtGui.QBrush(QtGui.QColor(196, 181, 253)))
                alca.setZValue(70)
                alca.setToolTip(item['texto'])
                alca.setAcceptedMouseButtons(QtCore.Qt.NoButton)
                alca.setData(0, item['indice'])
                self._scene.addItem(alca)
                self._alcas.append(alca)

        def iniciar_arraste_texto(self, cena, tolerancia=6.0):
            if not getattr(self, '_alcas', None) or self.selected_index is None:
                return None
            for posicao, alca in enumerate(self._alcas):
                centro = alca.rect().center()
                if ((cena.x() - centro.x()) ** 2 + (cena.y() - centro.y()) ** 2) ** 0.5 <= tolerancia:
                    self._texto_arrastando = (posicao, cena.x(), cena.y())
                    return posicao
            return None

        def concluir_arraste_texto(self, cena):
            dados = getattr(self, '_texto_arrastando', None)
            self._texto_arrastando = None
            if dados is None:
                return False
            posicao, x0, y0 = dados
            dx, dy = cena.x() - x0, cena.y() - y0
            indice_campo = self._alcas[posicao].data(0) if posicao < len(self._alcas) else None
            if indice_campo is None:
                return False
            try:
                self.editor.move_text(self.page_box.currentIndex(), self.selected_index,
                                      int(indice_campo), round(dx / self.grade_mm) * self.grade_mm,
                                      round(dy / self.grade_mm) * self.grade_mm)
            except Exception as exc:
                self.status.setText(str(exc))
                return False
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self._desenhar_alcas_texto()
            self.status.setText('Texto reposicionado.')
            return True

        def girar_texto_selecionado(self):
            if self.editor is None or self.selected_index is None:
                return False
            alca = getattr(self, '_alca_ativa', None)
            if alca is None:
                return False
            try:
                self.editor.rotate_text(self.page_box.currentIndex(), self.selected_index, alca)
            except Exception as exc:
                self.status.setText(str(exc))
                return False
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self._desenhar_alcas_texto()
            self.status.setText('Texto girado 90°.')
            return True

        def _destacar_selecao(self):
            try:
                self._desenhar_alcas_texto()
            except RuntimeError:
                pass
            for indice, caixa in getattr(self, 'hitboxes', {}).items():
                caixa.set_highlight(indice == self.selected_index or
                                    indice in self.selected_indices)

        def mover_grupo(self, dx, dy):
            if self.editor is None or not self.selected_indices:
                return
            try:
                self.editor.move_components(self.page_box.currentIndex(),
                                            sorted(self.selected_indices), dx, dy)
            except Exception as exc:
                self.status.setText(str(exc))
                return
            guardados = set(self.selected_indices)
            self.dirty_hint()
            self._refresh()
            self.selected_indices = guardados
            self._destacar_selecao()
            self.status.setText(f'{len(guardados)} componente(s) movido(s).')

        def alinhar_selecao(self, modo):
            if self.editor is None or len(self.selected_indices) < 2:
                self.status.setText('Selecione dois ou mais componentes (Ctrl+clique).')
                return
            try:
                self.editor.align_components(self.page_box.currentIndex(),
                                             sorted(self.selected_indices), modo)
            except Exception as exc:
                self.status.setText(str(exc))
                return
            guardados = set(self.selected_indices)
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.selected_indices = guardados
            self._destacar_selecao()
            self.status.setText(f'Alinhamento aplicado ({modo}).')

        def distribuir_selecao(self, eixo):
            if self.editor is None or len(self.selected_indices) < 3:
                self.status.setText('Selecione três ou mais componentes para distribuir.')
                return
            try:
                self.editor.distribute_components(self.page_box.currentIndex(),
                                                  sorted(self.selected_indices), eixo)
            except Exception as exc:
                self.status.setText(str(exc))
                return
            guardados = set(self.selected_indices)
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.selected_indices = guardados
            self._destacar_selecao()
            self.status.setText(f'Distribuição aplicada ({eixo}).')

        def exportar_pdf_escolhendo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            total = len(self.editor.project.sheets)
            dialogo = QtWidgets.QDialog(self)
            dialogo.setWindowTitle('Exportar PDF')
            formulario = QtWidgets.QFormLayout(dialogo)
            campo_folhas = QtWidgets.QLineEdit('todas')
            campo_folhas.setPlaceholderText('todas, ou 1-3,5')
            formulario.addRow(f'Folhas (1 a {total}):', campo_folhas)
            combo_escala = QtWidgets.QComboBox()
            for rotulo, fator in (('1:1 (tamanho real)', 1.0), ('1:2', 0.5),
                                  ('1:5', 0.2), ('1:10', 0.1)):
                combo_escala.addItem(rotulo, fator)
            formulario.addRow('Escala de impressão:', combo_escala)
            botoes = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            botoes.accepted.connect(dialogo.accept)
            botoes.rejected.connect(dialogo.reject)
            formulario.addRow(botoes)
            if dialogo.exec() != QtWidgets.QDialog.Accepted:
                return
            try:
                indices = interpretar_folhas(campo_folhas.text(), total)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Exportar PDF', str(exc))
                return
            sugestao = str(Path.home() / 'Downloads' /
                           (self.editor.project.title or 'projeto') + '.pdf')
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar PDF', sugestao, 'PDF (*.pdf)')
            if not caminho:
                return
            try:
                destino = exportar_pdf(ProjectPreviewer(self.editor.data),
                                       caminho, indices=indices,
                                       escala=float(combo_escala.currentData()))
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Exportar PDF', str(exc))
                return
            self.status.setText(f'PDF gerado: {destino}')

        def exportar_lista_escolhendo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            sugestao = str(Path.home() / 'Downloads' /
                           (self.editor.project.title or 'projeto') + '_lista.csv')
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar lista', sugestao, 'CSV (*.csv)')
            if not caminho:
                return
            try:
                destino = exportar_lista(ProjectPreviewer(self.editor.data),
                                         caminho)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Lista CSV', str(exc))
                return
            self.status.setText(f'Lista gerada: {destino}')

        def aplicar_numero_fio(self):
            if self.editor is None or self.selected_wire is None:
                return
            numero = self.campo_numero_fio.text().strip()
            folha = self.page_box.currentIndex()
            if numero == self.editor.conductor_number(folha, self.selected_wire):
                return
            try:
                self.editor.set_conductor_number(folha, self.selected_wire, numero)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Número do fio', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'Condutor identificado como “{numero}”.' if numero
                                else 'Identificação do condutor removida.')

        def renumerar_componentes(self):
            if self.editor is None:
                return
            resposta = QtWidgets.QMessageBox.question(
                self, 'Renumerar',
                'Renumerar as identificações desta folha por tipo?\n'
                'Contatos auxiliares mantêm o número do elemento vinculado.',
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
            if resposta != QtWidgets.QMessageBox.Yes:
                return
            try:
                quantos = self.editor.renumber_components(self.page_box.currentIndex())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Renumerar', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'{quantos} identificação(ões) renumerada(s).'
                                if quantos else 'Já estavam numeradas por tipo.')

        def aplicar_tamanho_fonte(self):
            if self.editor is None or self.selected_index is None:
                return
            linha = self.lista_textos.currentRow()
            if linha < 0:
                self.status.setText('Escolha um texto na lista para mudar a fonte.')
                return
            try:
                self.editor.set_text_size(self.page_box.currentIndex(),
                                          self.selected_index, linha,
                                          self.campo_fonte.value())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Fonte', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'Fonte do texto {linha + 1}: '
                                f'{self.campo_fonte.value():g}')

        def renumerar_cabos(self):
            if self.editor is None:
                return
            resposta = QtWidgets.QMessageBox.question(
                self, 'Renumerar cabos',
                'Renomear os cabos em sequência (W1, W2…)?\n'
                'Os agrupamentos de fios são mantidos.',
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
            if resposta != QtWidgets.QMessageBox.Yes:
                return
            try:
                quantos = self.editor.renumber_cables()
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Renumerar cabos', str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self.status.setText(f'{quantos} cabo(s) renomeado(s).'
                                if quantos else 'Os cabos já estão em sequência.')

        def aplicar_cabo(self):
            if self.editor is None or self.selected_wire is None:
                return
            folha = self.page_box.currentIndex()
            cabo = self.campo_cabo.text().strip()
            if cabo == self.editor.conductor_cable(folha, self.selected_wire):
                return
            try:
                self.editor.set_conductor_cable(folha, self.selected_wire, cabo)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Cabo', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'Condutor no cabo “{cabo}”.' if cabo
                                else 'Condutor removido do cabo.')

        def aplicar_secao(self):
            if self.editor is None or self.selected_wire is None:
                return
            folha = self.page_box.currentIndex()
            secao = self.campo_secao.text().strip()
            if secao == self.editor.conductor_section(folha, self.selected_wire):
                return
            try:
                self.editor.set_conductor_section(folha, self.selected_wire, secao)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Seção', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'Seção {secao} mm².' if secao else 'Seção removida.')

        def importar_fundo_dxf(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            caminho, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'DXF de fundo', str(Path.home() / 'Downloads'), 'DXF (*.dxf)')
            if not caminho:
                return
            try:
                from .dxf_reader import ler_dxf, limites
                tracos = ler_dxf(caminho)
                if not tracos:
                    raise ValueError('O DXF não tem linhas/polilinhas')
                xmin, ymin, xmax, ymax = limites(tracos)
                resposta = QtWidgets.QMessageBox.question(
                    self, 'Fundo de folha',
                    f'{len(tracos)} traço(s), extensão {xmax - xmin:.0f} × '
                    f'{ymax - ymin:.0f} mm.\n\n'
                    'Ajustar para caber na folha? (Não = manter coordenadas originais)',
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No
                    | QtWidgets.QMessageBox.Cancel)
                if resposta == QtWidgets.QMessageBox.Cancel:
                    return
                if resposta == QtWidgets.QMessageBox.Yes:
                    largura = max(xmax - xmin, 1.0)
                    altura = max(ymax - ymin, 1.0)
                    folha = self.project.sheets[self.page_box.currentIndex()]
                    escala = min(1000.0 / largura, 660.0 / altura)
                    tracos = [[((x - xmin) * escala + 50, (y - ymin) * escala + 40)
                               for x, y in traco] for traco in tracos]
                quantos = self.editor.set_background(self.page_box.currentIndex(), tracos)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Fundo de folha', str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self.status.setText(f'Fundo com {quantos} traço(s) importado de '
                                f'{Path(caminho).name}.')

        def importar_fundo_pdf(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            import shutil as _shutil
            import subprocess as _sub
            import tempfile as _temp
            if _shutil.which('pdftoppm') is None:
                QtWidgets.QMessageBox.information(
                    self, 'Planta (PDF)', 'pdftoppm não está instalado.')
                return
            caminho, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'Planta em PDF', str(Path.home() / 'Downloads'), 'PDF (*.pdf)')
            if not caminho:
                return
            pagina, ok = QtWidgets.QInputDialog.getInt(
                self, 'Planta (PDF)', 'Página do PDF:', 1, 1, 99)
            if not ok:
                return
            try:
                with _temp.TemporaryDirectory() as pasta:
                    base = Path(pasta) / 'planta'
                    _sub.run(['pdftoppm', '-r', '200', '-png', '-f', str(pagina),
                              '-l', str(pagina), caminho, str(base)],
                             check=True, capture_output=True)
                    saidas = sorted(Path(pasta).glob('planta*.png'))
                    if not saidas:
                        raise ValueError('Não consegui converter o PDF')
                    dados = saidas[0].read_bytes()
                from PySide6 import QtGui as _QtGui
                imagem = _QtGui.QImage()
                if not imagem.loadFromData(dados):
                    raise ValueError('Imagem convertida inválida')
                largura_mm = 1000.0
                altura_mm = largura_mm * imagem.height() / max(imagem.width(), 1)
                folha = self.project.sheets[self.page_box.currentIndex()]
                limite = max(600.0, float(getattr(folha, 'height', 740) or 740) - 80)
                if altura_mm > limite:
                    escala = limite / altura_mm
                    largura_mm *= escala
                    altura_mm *= escala
                self.editor.set_background_image(self.page_box.currentIndex(), dados,
                                                 'png', largura_mm, altura_mm)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Planta (PDF)', str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self.status.setText(f'Planta do PDF (página {pagina}) no fundo, '
                                f'{largura_mm:.0f} × {altura_mm:.0f} mm.')

        def importar_fundo_techdraw(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            from . import techdraw_bg
            if not techdraw_bg.disponivel():
                QtWidgets.QMessageBox.information(
                    self, 'Fundo do TechDraw', 'TechDraw indisponível neste FreeCAD.')
                return
            caminho, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'Arquivo com a página do TechDraw',
                str(Path.home() / 'Downloads'), 'FreeCAD (*.FCStd)')
            if not caminho:
                return
            try:
                vistas = techdraw_bg.vistas_do_arquivo(caminho)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Fundo do TechDraw', str(exc))
                return
            escolhida = None
            if len(vistas) > 1:
                escolhida, ok = QtWidgets.QInputDialog.getItem(
                    self, 'Vista do TechDraw', 'Escolha a vista:', vistas, 0, False)
                if not ok:
                    return
            elif vistas:
                escolhida = vistas[0]
            try:
                tracos, descricao = techdraw_bg.tracos_do_arquivo(caminho, escolhida)
                if not tracos:
                    raise ValueError(f'{descricao}: sem geometria para usar como fundo')
                from .dxf_reader import limites
                xmin, ymin, xmax, ymax = limites(tracos)
                largura = max(xmax - xmin, 1.0)
                altura = max(ymax - ymin, 1.0)
                escala = min(1000.0 / largura, 660.0 / altura)
                ajustados = [[((x - xmin) * escala + 50, (y - ymin) * escala + 40)
                              for x, y in traco] for traco in tracos]
                quantos = self.editor.set_background(self.page_box.currentIndex(),
                                                     ajustados)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Fundo do TechDraw', str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self.status.setText(f'Fundo: vista “{descricao}” com {quantos} traço(s), '
                                f'escala 1:{1 / escala:.0f}.')

        def importar_fundo_imagem(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            caminho, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'Planta (imagem)', str(Path.home() / 'Downloads'),
                'Imagens (*.png *.jpg *.jpeg *.bmp *.webp)')
            if not caminho:
                return
            try:
                dados = Path(caminho).read_bytes()
                formato = Path(caminho).suffix.lstrip('.').lower()
                from PySide6 import QtGui as _QtGui
                imagem = _QtGui.QImage()
                if not imagem.loadFromData(dados):
                    raise ValueError('Não consegui ler a imagem')
                largura_mm = 1000.0
                altura_mm = largura_mm * imagem.height() / max(imagem.width(), 1)
                folha = self.project.sheets[self.page_box.currentIndex()]
                limite = max(600.0, float(getattr(folha, 'height', 740) or 740) - 80)
                if altura_mm > limite:
                    escala = limite / altura_mm
                    largura_mm *= escala
                    altura_mm *= escala
                self.editor.set_background_image(self.page_box.currentIndex(), dados,
                                                 formato, largura_mm, altura_mm)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Planta', str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self.status.setText(f'Planta {Path(caminho).name} usada como fundo '
                                f'({largura_mm:.0f} × {altura_mm:.0f} mm).')

        def remover_fundo(self):
            if self.editor is None:
                return
            removido = self.editor.clear_background(self.page_box.currentIndex())
            self.dirty_hint()
            self._refresh()
            self.status.setText('Fundo removido.' if removido
                                else 'Esta folha não tem fundo.')

        def listar_componentes(self):
            if self.editor is None:
                self.tabela_componentes.setRowCount(0)
                return
            filtro = (self.filtro_componentes.text() or '').strip().lower()
            linhas = []
            for folha in self.editor.project.sheets:
                for componente in folha.components:
                    identificacao = componente.textos[0] if componente.textos else ''
                    simbolo = componente.symbol_path.rsplit('/', 1)[-1]
                    vinculos = len(componente.linked_uuids)
                    dados = (str(folha.index + 1), identificacao, simbolo,
                             f'{vinculos} vínculo(s)' if vinculos else '—')
                    if filtro and not any(filtro in campo.lower() for campo in dados):
                        continue
                    linhas.append((folha.index, componente.index, dados))
            self.tabela_componentes.blockSignals(True)
            self.tabela_componentes.setRowCount(0)
            for indice_folha, indice_componente, dados in linhas:
                linha = self.tabela_componentes.rowCount()
                self.tabela_componentes.insertRow(linha)
                for coluna, valor in enumerate(dados):
                    item = QtWidgets.QTableWidgetItem(valor)
                    if coluna == 0:
                        item.setData(QtCore.Qt.UserRole, (indice_folha, indice_componente))
                    self.tabela_componentes.setItem(linha, coluna, item)
            self.tabela_componentes.blockSignals(False)

        def ir_para_componente(self, linha, _coluna=0):
            if self.editor is None or linha < 0:
                return
            item = self.tabela_componentes.item(linha, 0)
            dados = item.data(QtCore.Qt.UserRole) if item is not None else None
            if not dados:
                return
            folha, componente = dados
            if self.page_box.currentIndex() != folha:
                self.page_box.setCurrentIndex(folha)
                self.page_box.blockSignals(True)
                self.page_box.setCurrentIndex(folha)
                self.page_box.blockSignals(False)
                self.project = ProjectPreviewer(self.editor.data)
                self.select_sheet(folha)
            self.select_component(componente)
            self.status.setText(
                f'Componente {componente + 1} da folha {folha + 1:02d} selecionado.')

        def listar_condutores(self):
            if self.editor is None:
                self.tabela_fios.setRowCount(0)
                return
            filtro = (self.filtro_fios.text() or '').strip().lower()
            linhas = []
            for folha in self.editor.project.sheets:
                for fio in folha.conductors:
                    atributos = dict(fio.attributes)
                    dados = (str(folha.index + 1), fio.label or '',
                             atributos.get('cable', '') or '',
                             atributos.get('conductor_section', '') or '',
                             f'{fio.terminal1} → {fio.terminal2}')
                    if filtro and not any(filtro in campo.lower() for campo in dados):
                        continue
                    linhas.append((folha.index, fio.index, dados))
            self.tabela_fios.blockSignals(True)
            self.tabela_fios.setRowCount(0)
            for indice_folha, indice_fio, dados in linhas:
                linha = self.tabela_fios.rowCount()
                self.tabela_fios.insertRow(linha)
                for coluna, valor in enumerate(dados):
                    item = QtWidgets.QTableWidgetItem(valor)
                    if coluna == 0:
                        item.setData(QtCore.Qt.UserRole, (indice_folha, indice_fio))
                    self.tabela_fios.setItem(linha, coluna, item)
            self.tabela_fios.blockSignals(False)

        def ir_para_condutor(self, linha, _coluna=0):
            if self.editor is None or linha < 0:
                return
            item = self.tabela_fios.item(linha, 0)
            if item is None:
                return
            dados = item.data(QtCore.Qt.UserRole)
            if not dados:
                return
            folha, fio = dados
            if self.page_box.currentIndex() != folha:
                self.page_box.setCurrentIndex(folha)
            self.selected_index = None
            self.selected_wire = fio
            self._refresh()
            self.status.setText(f'Condutor {fio + 1} da folha {folha + 1:02d} selecionado.')

        def exportar_dxf_escolhendo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            total = len(self.editor.project.sheets)
            texto, ok = QtWidgets.QInputDialog.getText(
                self, 'Exportar DXF', f'Folhas (1 a {total}; use 1-3,5 ou todas):',
                text='todas')
            if not ok:
                return
            try:
                indices = interpretar_folhas(texto, total)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Exportar DXF', str(exc))
                return
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar DXF',
                str(Path.home() / 'Downloads' /
                    ((self.editor.project.title or 'projeto') + '.dxf')),
                'DXF (*.dxf)')
            if not caminho:
                return
            try:
                destino, entidades = exportar_dxf(self.project, caminho, indices=indices)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Exportar DXF', str(exc))
                return
            self.status.setText(f'DXF com {len(indices)} folha(s), {entidades} entidade(s) '
                                f'→ {destino}')

        def comparar_versoes(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            caminho, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'Comparar com a versão…',
                str(Path.home() / 'Downloads'), 'Projeto QET (*.qet)')
            if not caminho:
                return
            try:
                dados_b = Path(caminho).read_bytes()
                outro = EditableProject(dados_b)
                from .diff import comparar
                diferenca = comparar(self.editor.data, dados_b,
                                     editor_a=self.editor, editor_b=outro)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Comparar', str(exc))
                return
            janela = QtWidgets.QDialog(self)
            janela.setWindowTitle(f'Diferenças: {Path(caminho).name}')
            janela.resize(760, 480)
            caixa = QtWidgets.QVBoxLayout(janela)
            resumo = diferenca.por_tipo()
            caixa.addWidget(QtWidgets.QLabel(
                f'{len(diferenca.mudancas)} mudança(s) — '
                + ' · '.join(f'{tipo}: {qtd}' for tipo, qtd in sorted(resumo.items()))
                if not diferenca.vazio() else 'Nenhuma diferença encontrada.'))
            texto = QtWidgets.QPlainTextEdit(diferenca.texto())
            texto.setReadOnly(True)
            caixa.addWidget(texto, 1)
            botoes = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.Close)
            botoes.rejected.connect(janela.reject)
            botoes.accepted.connect(janela.accept)
            caixa.addWidget(botoes)
            janela.exec()
            self.status.setText(
                f'Comparação com {Path(caminho).name}: {len(diferenca.mudancas)} mudança(s).')

        def montar_prancha(self):
            from . import printsheet
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            if not printsheet.disponivel():
                QtWidgets.QMessageBox.information(
                    self, 'Prancha', 'Este FreeCAD não tem o TechDraw com símbolo SVG.')
                return
            total = len(self.editor.project.sheets)
            dialogo = QtWidgets.QDialog(self)
            dialogo.setWindowTitle('Prancha do TechDraw')
            formulario = QtWidgets.QFormLayout(dialogo)
            campo_folhas = QtWidgets.QLineEdit('todas')
            campo_folhas.setPlaceholderText('todas, ou 1-3,5')
            formulario.addRow(f'Folhas (1 a {total}):', campo_folhas)
            combo_escala = QtWidgets.QComboBox()
            for rotulo, fator in (('1:1', 1.0), ('1:2', 0.5), ('1:5', 0.2), ('1:10', 0.1)):
                combo_escala.addItem(rotulo, fator)
            formulario.addRow('Escala:', combo_escala)
            botoes = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            botoes.accepted.connect(dialogo.accept)
            botoes.rejected.connect(dialogo.reject)
            formulario.addRow(botoes)
            if dialogo.exec() != QtWidgets.QDialog.Accepted:
                return
            try:
                indices = interpretar_folhas(campo_folhas.text(), total)
                escala = float(combo_escala.currentData())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Prancha', str(exc))
                return
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar prancha',
                str(Path.home() / 'Downloads' /
                    ((self.editor.project.title or 'projeto') + '_prancha.FCStd')),
                'FreeCAD (*.FCStd)')
            if not caminho:
                return
            try:
                destino = printsheet.montar(self.project, indices, escala=escala,
                                            caminho=caminho)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Prancha', str(exc))
                return
            try:
                import FreeCADGui
                FreeCADGui.open(str(destino))
            except Exception:
                pass
            self.status.setText(
                f'Prancha com {len(indices)} folha(s) → {destino} '
                '(no TechDraw: Ctrl+P imprime)')

        def exportar_relatorio_escolhendo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            sugestao = str(Path.home() / 'Downloads' /
                           ((self.editor.project.title or 'projeto') + '_relatorio.html'))
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar relatório', sugestao, 'HTML (*.html)')
            if not caminho:
                return
            try:
                destino, fios = exportar_relatorio(self.project, caminho, editor=self.editor)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Relatório', str(exc))
                return
            self.status.setText(f'Relatório gerado ({fios} condutores): {destino}')

        def exportar_materiais_escolhendo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            sugestao = str(Path.home() / 'Downloads' /
                           ((self.editor.project.title or 'projeto') + '_materiais.csv'))
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar lista de materiais', sugestao, 'CSV (*.csv)')
            if not caminho:
                return
            try:
                destino, linhas = exportar_materiais(self.editor.data, caminho,
                                                     editor=self.editor)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Lista de materiais', str(exc))
                return
            self.status.setText(f'{linhas} linha(s) → {destino}')

        def exportar_cabos_escolhendo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            resumo = self.editor.cable_summary()
            if not resumo:
                self.status.setText('Nenhum condutor tem cabo definido ainda.')
                return
            sugestao = str(Path.home() / 'Downloads' /
                           ((self.editor.project.title or 'projeto') + '_cabos.csv'))
            caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar lista de cabos', sugestao, 'CSV (*.csv)')
            if not caminho:
                return
            try:
                destino, linhas = exportar_cabos(self.project, caminho, editor=self.editor)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Lista de cabos', str(exc))
                return
            self.status.setText(f'{len(resumo)} cabo(s), {linhas} fio(s) → {destino}')

        def numerar_fios(self):
            if self.editor is None:
                return
            dialogo = QtWidgets.QDialog(self)
            dialogo.setWindowTitle('Numerar fios')
            formulario = QtWidgets.QFormLayout(dialogo)
            campo_formula = QtWidgets.QLineEdit()
            campo_formula.setPlaceholderText('{seq}  ·  F{seq}  ·  {cabo}-{seq:02}  ·  {folio}.{seq}')
            campo_formula.setToolTip('{seq} sequencial · {seq:02} com zeros · {cabo} · {folio} · {secao}')
            formulario.addRow('Fórmula:', campo_formula)
            campo_prefixo = QtWidgets.QLineEdit()
            campo_prefixo.setPlaceholderText('ex.: F (usado sem fórmula)')
            formulario.addRow('Prefixo:', campo_prefixo)
            campo_inicio = QtWidgets.QSpinBox()
            campo_inicio.setRange(1, 9999)
            campo_inicio.setValue(1)
            formulario.addRow('Começar em:', campo_inicio)
            campo_largura = QtWidgets.QSpinBox()
            campo_largura.setRange(0, 6)
            campo_largura.setValue(0)
            campo_largura.setSpecialValueText('sem zeros')
            formulario.addRow('Zeros à esquerda:', campo_largura)
            botoes = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
            botoes.accepted.connect(dialogo.accept)
            botoes.rejected.connect(dialogo.reject)
            formulario.addRow(botoes)
            if dialogo.exec() != QtWidgets.QDialog.Accepted:
                return
            try:
                quantos = self.editor.number_conductors(
                    self.page_box.currentIndex(), inicio=campo_inicio.value(),
                    prefixo=campo_prefixo.text(), largura=campo_largura.value(),
                    formula=campo_formula.text())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Numerar fios', str(exc))
                return
            if not quantos:
                self.status.setText('Todos os condutores desta folha já estão numerados.')
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'{quantos} condutor(es) numerado(s).')

        def vincular_selecionados(self):
            if self.editor is None:
                return
            indices = sorted(getattr(self, 'selected_indices', set()))
            if len(indices) != 2:
                self.status.setText('Selecione exatamente dois componentes (Ctrl+clique) '
                                    'para criar a referência cruzada.')
                return
            folha = self.page_box.currentIndex()
            try:
                self.editor.link_elements(folha, indices[0], folha, indices[1])
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Vincular', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText('Referência cruzada criada entre os dois componentes.')

        def desvincular_selecionado(self):
            if self.editor is None or self.selected_index is None:
                return
            try:
                removidos = self.editor.unlink_elements(self.page_box.currentIndex(),
                                                        self.selected_index)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Desvincular', str(exc))
                return
            if not removidos:
                self.status.setText('Este componente não tem referências cruzadas.')
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText(f'{removidos} referência(s) cruzada(s) removida(s).')

        def _sincronizar_propriedades(self):
            """Preenche o painel de propriedades com o componente selecionado."""
            self.lista_textos.clear()
            self.tabela_atributos.blockSignals(True)
            self.tabela_atributos.setRowCount(0)
            self.tabela_atributos.blockSignals(False)
            if self.editor is None or self.selected_index is None:
                self.rotulo_simbolo.setText('—')
                return
            try:
                info = self.editor.component_info(self.page_box.currentIndex(),
                                                  self.selected_index)
            except (EditError, IndexError):
                self.rotulo_simbolo.setText('—')
                return
            self.rotulo_simbolo.setText(info['simbolo'])
            try:
                vinculos = len(self.editor.links_of(self.page_box.currentIndex(),
                                                    self.selected_index))
            except Exception:
                vinculos = 0
            self.rotulo_simbolo.setToolTip(f'{vinculos} referência(s) cruzada(s)')
            self.campo_ident.setText(info['identificacao'])
            self.campo_pos_x.setValue(info['x'])
            self.campo_pos_y.setValue(info['y'])
            self.combo_rotacao.blockSignals(True)
            self.combo_rotacao.setCurrentIndex(info['orientacao'])
            self.combo_rotacao.blockSignals(False)
            for texto in info['textos']:
                self.lista_textos.addItem(texto)
            self.tabela_atributos.blockSignals(True)
            self.tabela_atributos.setRowCount(len(info['atributos']))
            for linha, (nome, valor) in enumerate(info['atributos']):
                self.tabela_atributos.setItem(linha, 0, QtWidgets.QTableWidgetItem(nome))
                self.tabela_atributos.setItem(linha, 1, QtWidgets.QTableWidgetItem(valor))
            self.tabela_atributos.blockSignals(False)

        def aplicar_propriedades(self):
            if self.editor is None or self.selected_index is None:
                self.status.setText('Selecione um componente primeiro.')
                return
            folha = self.page_box.currentIndex()
            indice = self.selected_index
            alteracoes = 0
            try:
                info = self.editor.component_info(folha, indice)
                if self.campo_ident.text() != info['identificacao']:
                    self.editor.set_identification(folha, indice, self.campo_ident.text())
                    alteracoes += 1
                nova_orientacao = self.combo_rotacao.currentData()
                if nova_orientacao != info['orientacao']:
                    self.editor.set_orientation(folha, indice, nova_orientacao)
                    alteracoes += 1
                if (abs(self.campo_pos_x.value() - info['x']) > 1e-6 or
                        abs(self.campo_pos_y.value() - info['y']) > 1e-6):
                    self.editor.set_position(folha, indice, self.campo_pos_x.value(),
                                             self.campo_pos_y.value())
                    alteracoes += 1
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Propriedades', str(exc))
                return
            if alteracoes:
                self.dirty_hint()
                self._refresh(selected=indice)
                self.status.setText(f'{alteracoes} propriedade(s) aplicada(s).')
            else:
                self.status.setText('Nada a aplicar.')

        def editar_texto_escolhido(self):
            if self.editor is None or self.selected_index is None:
                return
            linha = self.lista_textos.currentRow()
            if linha < 0:
                return
            atual = self.lista_textos.item(linha).text()
            novo, ok = QtWidgets.QInputDialog.getText(self, 'Editar texto', 'Texto:', text=atual)
            if not ok or novo == atual:
                return
            try:
                self.editor.set_text(self.page_box.currentIndex(), self.selected_index,
                                     linha, novo)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Editar texto', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=self.selected_index)
            self.status.setText('Texto atualizado.')

        def atributo_alterado(self, item):
            if self.editor is None or self.selected_index is None or item.column() != 1:
                return
            nome_item = self.tabela_atributos.item(item.row(), 0)
            if nome_item is None or not nome_item.text():
                return
            try:
                self.editor.set_information(self.page_box.currentIndex(), self.selected_index,
                                            nome_item.text(), item.text())
            except Exception as exc:
                self.status.setText(str(exc))
                return
            self.dirty_hint()
            self.status.setText(f'Atributo "{nome_item.text()}" atualizado.')

        def _update_buttons(self):
            valid = self.editor is not None and self.selected_index is not None
            try:
                fields = (self.editor.text_fields(self.page_box.currentIndex(), self.selected_index)
                          if valid else [])
            except (EditError, IndexError):
                fields = []
                valid = False
            self.text_button.setEnabled(bool(fields))
            movable = valid  # fios são reconectados automaticamente ao mover/girar
            self.rotate_button.setEnabled(bool(movable))
            self.position_button.setEnabled(bool(movable))
            self.redo_button.setEnabled(bool(self.editor and self.editor.can_redo))
            self.undo_button.setEnabled(bool(self.editor and self.editor.can_undo))
            self.save_button.setEnabled(bool(self.editor and self.editor.dirty))

        def choose_file(self):
            default = self.path or _recent_path() or Path.home()
            path, _ = QtWidgets.QFileDialog.getOpenFileName(
                self, 'Abrir projeto do QElectroTech', str(default),
                'Projetos QElectroTech (*.qet)')
            if path:
                self.open_file(Path(path))

        def open_file(self, path: Path):
            if self.editor and self.editor.dirty:
                answer = QtWidgets.QMessageBox.question(
                    self, 'Alterações não salvas',
                    'Há alterações não salvas. Descartar e abrir outro projeto?',
                    QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                    QtWidgets.QMessageBox.No)
                if answer != QtWidgets.QMessageBox.Yes:
                    return
            try:
                candidate = EditableProject.open(path)
                previewer = ProjectPreviewer(candidate.data)
            except (OSError, ProjectFormatError, ValueError) as exc:
                QtWidgets.QMessageBox.warning(self, 'FreeEletroTech', str(exc))
                return
            self.editor = candidate
            self.project = previewer
            self.path = path
            _remember_path(path)
            self.file_label.setText(f'Projeto: {path.name} · {len(previewer.project.sheets)} folha(s) · original protegido')
            self.page_box.blockSignals(True)
            self.page_box.clear()
            for sheet in previewer.project.sheets:
                self.page_box.addItem(f'{sheet.index + 1:02d} — {sheet.title or "Sem título"}')
            self.page_box.setEnabled(bool(previewer.project.sheets))
            self.page_box.blockSignals(False)
            if previewer.project.sheets:
                self.page_box.setCurrentIndex(0)
                self.select_sheet(0)
            else:
                self._scene.clear()
                self.status.setText('Projeto sem folhas.')
            self._update_buttons()
            self._update_document_title()
            self._sincronizar_propriedades()
            try:
                self.popular_categorias()
                self.pesquisar_biblioteca('')
            except Exception:
                import traceback
                import FreeCAD as _App
                _App.Console.PrintError('FreeEletroTech: falha ao carregar a biblioteca\n'
                                        + traceback.format_exc())

        def _refresh(self, selected=None):
            self._atualizar_rotulos_historico()
            if self.editor is None:
                return
            self.project = ProjectPreviewer(self.editor.data)
            self.select_sheet(self.page_box.currentIndex(), preserve_zoom=True, selected=selected)
            try:
                self.listar_componentes()
                self.listar_condutores()
            except Exception:
                pass
            nome = self.path.name if self.path else 'novo projeto'
            self.file_label.setText(f'Projeto: {nome} · '
                                    f'{len(self.project.project.sheets)} folha(s) · '
                                    f'{"ALTERADO (não salvo)" if self.editor.dirty else "original protegido"}')
            self._update_document_title()

        def select_sheet(self, index, preserve_zoom=False, selected=None):
            if self.project is None or index < 0:
                return
            try:
                grade = getattr(self, 'caixa_grade', None) is None or self.caixa_grade.isChecked()
                page = self.project.render_sheet(index, grade=grade)
                candidate = QtSvg.QSvgRenderer(QtCore.QByteArray(page.svg.encode('utf-8')))
                if not candidate.isValid():
                    raise ValueError('O Qt não conseguiu renderizar a folha')
            except (IndexError, ProjectFormatError, ValueError) as exc:
                self.status.setText(f'Falha na prévia: {exc}')
                return
            self.renderer = candidate
            # mantém o seletor de folhas sincronizado com a folha exibida:
            # sem isso, mover/rotacionar editava a folha 0 enquanto outra era mostrada
            self.page_box.blockSignals(True)
            self.page_box.setCurrentIndex(index)
            self.page_box.blockSignals(False)
            self._scene.clear()
            self._scene.addItem(_VectorPage(candidate, page.width, page.height))
            self._scene.setSceneRect(0, 0, page.width, page.height)
            self.hitboxes.clear()
            sheet = self.project.project.sheets[index]
            self.component_box.blockSignals(True)
            self.component_box.clear()
            self.component_box.addItem('Selecione um componente…')
            for component in sheet.components:
                warnings = __import__('collections').Counter()
                symbol = self.project._symbol(component.symbol_path, warnings)
                if symbol is not None:
                    # Symbol's local QET coordinates are anchored at the hotspot.
                    bounds = (-symbol.hotspot_x - 4, -symbol.hotspot_y - 4,
                              max(symbol.width, 8) + 8, max(symbol.height, 8) + 8)
                    name = symbol.name()
                else:
                    bounds = (-14, -14, 28, 28)
                    name = 'Símbolo não resolvido'
                movable = True
                box = _Hitbox(self, component.index, component.x, component.y,
                              int(float(component.orientation or 0)) % 4 * 90,
                              bounds, movable)
                self._scene.addItem(box)
                self.hitboxes[component.index] = box
                self.component_box.addItem(f'{component.index + 1:02d} — {name}')
            self.component_box.setEnabled(bool(sheet.components))
            self.component_box.blockSignals(False)
            self.selected_index = None
            if selected is not None and selected in self.hitboxes:
                self.select_component(selected)
            if not preserve_zoom:
                QtCore.QTimer.singleShot(0, self.view.fit_page)
            notes = ', '.join(f'{key}: {count}' for key, count in page.warnings)
            self.status.setText(
                f'Folha {index + 1}/{len(self.project.project.sheets)} · '
                f'{page.symbol_count} componentes · {page.wire_count} fios. '
                'Clique para selecionar; arraste para mover (fios acompanham). '
                + (f'Prévia aproximada — {notes}' if notes else 'Conferir fidelidade no QET.')
            )
            self._update_buttons()
            self._update_document_title()
            self._sincronizar_propriedades()
            try:
                if getattr(self, 'modo_fio', False):
                    self._marcar_terminais()
            except RuntimeError:
                pass

        def select_component(self, index, aditivo=False):
            # Combo index 0 means no selection, while canvas passes component index.
            if self.sender() is self.component_box:
                index -= 1
                aditivo = False
            if self.editor is None:
                return
            try:
                total = len(self.editor.project.sheets[self.page_box.currentIndex()].components)
            except (EditError, IndexError):
                return
            if not (0 <= index < total):
                self.selected_index = None
                self.selected_indices = set()
                self._destacar_selecao()
                return
            if index not in self.hitboxes:
                self.selected_index = None
                self.selected_indices = set()
                self.component_box.blockSignals(True)
                self.component_box.setCurrentIndex(0)
                self.component_box.blockSignals(False)
            else:
                if aditivo:
                    if index in self.selected_indices:
                        self.selected_indices.discard(index)
                    else:
                        self.selected_indices.add(index)
                    if self.selected_indices:
                        self.selected_index = index
                        if index not in self.selected_indices:
                            self.selected_index = sorted(self.selected_indices)[0]
                    else:
                        self.selected_index = None
                else:
                    self.selected_index = index
                    self.selected_indices = {index}
                self.component_box.blockSignals(True)
                self.component_box.setCurrentIndex(
                    (self.selected_index + 1) if self.selected_index is not None else 0)
                self.component_box.blockSignals(False)
                self.component_box.blockSignals(True)
                self.component_box.setCurrentIndex(index + 1)
                self.component_box.blockSignals(False)
                try:
                    conectado = self.editor.component_has_wires(self.page_box.currentIndex(), index)
                except (EditError, IndexError):
                    conectado = False
                if conectado:
                    self.status.setText(f'Componente {index + 1} conectado: arraste para mover — '
                                        'os fios são reconectados automaticamente.')
                else:
                    self.status.setText(f'Componente {index + 1} selecionado: arraste para mover, '
                                        'ou use Posição X/Y / Editar texto / Girar 90°.')
            self._destacar_selecao()
            if len(self.selected_indices) > 1:
                self.status.setText(f'{len(self.selected_indices)} componentes selecionados — '
                                    'arraste para mover em grupo; Alinhar/Distribuir disponíveis.')
            self._update_buttons()

        # ---------- biblioteca e inserção ----------
        def _biblioteca(self):
            if self.biblioteca is None:
                from .library import Biblioteca
                self.biblioteca = Biblioteca()
            return self.biblioteca

        def _icone_simbolo(self, simbolo, tamanho=28):
            chave = str(simbolo.caminho)
            cache = getattr(self, '_cache_icones', None)
            if cache is None:
                cache = self._cache_icones = {}
            if chave in cache:
                return cache[chave]
            try:
                svg = self._biblioteca().previa_svg(simbolo).encode('utf-8')
                renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg))
                pm = QtGui.QPixmap(tamanho, tamanho)
                pm.fill(QtCore.Qt.transparent)
                painter = QtGui.QPainter(pm)
                renderer.render(painter)
                painter.end()
                icone = QtGui.QIcon(pm)
            except Exception:
                icone = QtGui.QIcon()
            cache[chave] = icone
            return icone

        def filtrar_categoria(self, *_args):
            self.pesquisar_biblioteca(self.campo_busca.text())

        def pesquisar_biblioteca(self, termo):
            biblioteca = self._biblioteca()
            if not biblioteca.simbolos:
                self.lista_biblioteca.clear()
                self.rotulo_contagem.setText('Biblioteca do QElectroTech não encontrada em '
                                             '/usr/share/qelectrotech/elements')
                return
            categoria = self.combo_categoria.currentData()
            if categoria == '__recentes__':
                recentes = set(self._recentes)
                simbolos = [s for s in biblioteca.simbolos if str(s.caminho) in recentes]
            elif categoria == '__favoritos__':
                favoritos = set(self._favoritos().caminhos())
                simbolos = [s for s in biblioteca.simbolos if str(s.caminho) in favoritos]
            elif categoria == '__usuario__':
                usuario = Path.home() / '.local' / 'share' / 'qelectrotech' / 'elements'
                simbolos = [s for s in biblioteca.simbolos
                            if usuario in s.caminho.parents or usuario in s.caminho.parents]
            elif categoria and not (termo or '').strip():
                simbolos = biblioteca.por_categoria(categoria, limite=300)
            else:
                simbolos = biblioteca.pesquisar(termo, limite=200)
            self.lista_biblioteca.blockSignals(True)
            self.lista_biblioteca.clear()
            for posicao, simbolo in enumerate(simbolos):
                icone = self._icone_simbolo(simbolo) if posicao < 80 else QtGui.QIcon()
                marca = '★ ' if str(simbolo.caminho) in self._favoritos() else ''
                item = QtWidgets.QListWidgetItem(icone, f'{marca}{simbolo.rotulo}')
                item.setToolTip(f'{simbolo.rotulo}\n{simbolo.categoria}/{simbolo.nome}')
                item.setData(QtCore.Qt.UserRole, str(simbolo.caminho))
                self.lista_biblioteca.addItem(item)
            self.lista_biblioteca.blockSignals(False)
            total = len(simbolos)
            self.rotulo_contagem.setText(f'{total} símbolo(s) — escolha e clique em Inserir')
            barra = getattr(getattr(self, '_rolagem', None), 'verticalScrollBar', None)
            if barra is not None:
                barra().setValue(0)
            self.status.setText(f'Biblioteca: {total} símbolo(s) listados.')
            if total:
                self.lista_biblioteca.setCurrentRow(0)

        def popular_categorias(self):
            biblioteca = self._biblioteca()
            atual = self.combo_categoria.currentData()
            self.combo_categoria.blockSignals(True)
            self.combo_categoria.clear()
            self.combo_categoria.addItem('Todas as categorias', '')
            if self._recentes:
                self.combo_categoria.addItem('★ Recentes', '__recentes__')
            usuario = Path.home() / '.local' / 'share' / 'qelectrotech' / 'elements'
            if usuario.is_dir() and any(usuario.rglob('*.elmt')):
                self.combo_categoria.addItem('★ Minha coleção', '__usuario__')
            if len(self._favoritos()) > 0:
                self.combo_categoria.addItem('★ Favoritos', '__favoritos__')
            for categoria in biblioteca.categorias():
                self.combo_categoria.addItem(categoria.replace('/', ' › '), categoria)
            indice = self.combo_categoria.findData(atual)
            self.combo_categoria.setCurrentIndex(max(0, indice))
            self.combo_categoria.blockSignals(False)


        def editar_simbolo_escolhido(self):
            atual = self.lista_biblioteca.currentItem()
            if atual is None:
                self.status.setText('Escolha um símbolo na lista para editar.')
                return
            self.abrir_editor_de_simbolo(Path(atual.data(QtCore.Qt.UserRole)))

        def abrir_editor_de_simbolo(self, caminho=None):
            """Diálogo de criação/edição de símbolo (grava na coleção do usuário)."""
            from .symbols import (PASTA_USUARIO, Primitiva, SimboloNovo,
                                  TerminalSimbolo, abrir as abrir_simbolo)
            base = None
            if caminho is not None:
                try:
                    base = abrir_simbolo(caminho)
                except Exception as exc:
                    QtWidgets.QMessageBox.warning(self, 'Editar símbolo', str(exc))
                    return

            dialogo = QtWidgets.QDialog(self)
            dialogo.setWindowTitle('Editar símbolo' if base else 'Novo símbolo')
            dialogo.resize(720, 560)
            principal = QtWidgets.QVBoxLayout(dialogo)

            dados = QtWidgets.QGridLayout()
            campo_nome = QtWidgets.QLineEdit(base.nome if base else 'meu_simbolo')
            campo_rotulo = QtWidgets.QLineEdit(base.rotulo if base else 'Meu símbolo')
            campo_categoria = QtWidgets.QLineEdit(base.categoria if base else 'uhry')
            campo_largura = QtWidgets.QDoubleSpinBox()
            campo_largura.setRange(2, 400); campo_largura.setValue(base.largura if base else 40)
            campo_altura = QtWidgets.QDoubleSpinBox()
            campo_altura.setRange(2, 400); campo_altura.setValue(base.altura if base else 40)
            campo_hx = QtWidgets.QDoubleSpinBox(); campo_hx.setRange(-400, 400)
            campo_hx.setValue(base.hotspot_x if base else 20)
            campo_hy = QtWidgets.QDoubleSpinBox(); campo_hy.setRange(-400, 400)
            campo_hy.setValue(base.hotspot_y if base else 20)
            dados.addWidget(QtWidgets.QLabel('Nome do arquivo:'), 0, 0)
            dados.addWidget(campo_nome, 0, 1)
            dados.addWidget(QtWidgets.QLabel('Rótulo:'), 0, 2)
            dados.addWidget(campo_rotulo, 0, 3)
            dados.addWidget(QtWidgets.QLabel('Categoria:'), 1, 0)
            dados.addWidget(campo_categoria, 1, 1)
            dados.addWidget(QtWidgets.QLabel('Largura × altura:'), 1, 2)
            par = QtWidgets.QHBoxLayout()
            par.addWidget(campo_largura); par.addWidget(campo_altura)
            dados.addLayout(par, 1, 3)
            dados.addWidget(QtWidgets.QLabel('Hotspot X/Y:'), 2, 0)
            par2 = QtWidgets.QHBoxLayout()
            par2.addWidget(campo_hx); par2.addWidget(campo_hy)
            dados.addLayout(par2, 2, 1)
            principal.addLayout(dados)

            abas = QtWidgets.QTabWidget()
            tabela_primitivas = QtWidgets.QTableWidget(0, 5)
            tabela_primitivas.setHorizontalHeaderLabels(['Tipo', 'X', 'Y', 'X2/Diâm.', 'Y2'])
            tabela_terminais = QtWidgets.QTableWidget(0, 3)
            tabela_terminais.setHorizontalHeaderLabels(['X', 'Y', 'Orientação'])
            for tabela in (tabela_primitivas, tabela_terminais):
                tabela.horizontalHeader().setStretchLastSection(True)
            if base:
                for primitiva in base.primitivas:
                    linha = tabela_primitivas.rowCount()
                    tabela_primitivas.insertRow(linha)
                    for coluna, valor in enumerate((primitiva.tipo, primitiva.x, primitiva.y,
                                                    primitiva.x2, primitiva.y2)):
                        tabela_primitivas.setItem(linha, coluna,
                                                  QtWidgets.QTableWidgetItem(str(valor)))
                for terminal in base.terminais:
                    linha = tabela_terminais.rowCount()
                    tabela_terminais.insertRow(linha)
                    for coluna, valor in enumerate((terminal.x, terminal.y,
                                                    terminal.orientacao)):
                        tabela_terminais.setItem(linha, coluna,
                                                 QtWidgets.QTableWidgetItem(str(valor)))
            abas.addTab(tabela_primitivas, 'Primitivas')
            abas.addTab(tabela_terminais, 'Terminais')
            principal.addWidget(abas, 1)

            linha_ferramentas = QtWidgets.QHBoxLayout()
            from .symbolcanvas import CanvasSimbolo
            canvas = CanvasSimbolo()
            combo_ferramenta = QtWidgets.QComboBox()
            for rotulo, chave in (('Selecionar / mover', 'selecionar'), ('Linha', 'linha'),
                                  ('Retângulo', 'retangulo'), ('Círculo', 'circulo'),
                                  ('Terminal', 'terminal')):
                combo_ferramenta.addItem(rotulo, chave)
            combo_ferramenta.currentIndexChanged.connect(
                lambda _i: canvas.definir_ferramenta(combo_ferramenta.currentData()))
            linha_ferramentas.addWidget(QtWidgets.QLabel('Ferramenta:'))
            linha_ferramentas.addWidget(combo_ferramenta)
            botao_remover_canvas = QtWidgets.QPushButton('Remover selecionado')
            linha_ferramentas.addWidget(botao_remover_canvas)
            principal.addLayout(linha_ferramentas)
            principal.addWidget(canvas, 1)

            linha_botoes = QtWidgets.QHBoxLayout()
            botao_add_primitiva = QtWidgets.QPushButton('+ Primitiva')
            botao_add_terminal = QtWidgets.QPushButton('+ Terminal')
            botao_remover = QtWidgets.QPushButton('− Remover linha')
            botao_previa = QtWidgets.QPushButton('Prévia')
            previa = QtWidgets.QLabel('Prévia')
            previa.setMinimumSize(160, 120)
            previa.setAlignment(QtCore.Qt.AlignCenter)
            previa.setStyleSheet('background:#fff;border:1px solid #cbd5e1')
            for botao in (botao_add_primitiva, botao_add_terminal, botao_remover, botao_previa):
                linha_botoes.addWidget(botao)
            principal.addLayout(linha_botoes)
            principal.addWidget(previa, 0, QtCore.Qt.AlignHCenter)

            def adicionar_primitiva():
                linha = tabela_primitivas.rowCount()
                tabela_primitivas.insertRow(linha)
                for coluna, valor in enumerate(('line', '0', '0', '0', '0')):
                    tabela_primitivas.setItem(linha, coluna,
                                              QtWidgets.QTableWidgetItem(valor))

            def adicionar_terminal():
                linha = tabela_terminais.rowCount()
                tabela_terminais.insertRow(linha)
                for coluna, valor in enumerate(('0', '0', 'n')):
                    tabela_terminais.setItem(linha, coluna,
                                             QtWidgets.QTableWidgetItem(valor))

            def remover_linha():
                if abas.currentIndex() == 0 and tabela_primitivas.rowCount():
                    tabela_primitivas.removeRow(tabela_primitivas.currentRow()
                                                if tabela_primitivas.currentRow() >= 0 else 0)
                elif abas.currentIndex() == 1 and tabela_terminais.rowCount():
                    tabela_terminais.removeRow(tabela_terminais.currentRow()
                                               if tabela_terminais.currentRow() >= 0 else 0)

            def construir():
                simbolo = SimboloNovo(
                    nome=campo_nome.text().strip(), rotulo=campo_rotulo.text().strip(),
                    categoria=campo_categoria.text().strip() or 'uhry',
                    largura=campo_largura.value(), altura=campo_altura.value(),
                    hotspot_x=campo_hx.value(), hotspot_y=campo_hy.value(),
                    primitivas=[], terminais=[])
                for linha in range(tabela_primitivas.rowCount()):
                    valores = []
                    for coluna in range(5):
                        item = tabela_primitivas.item(linha, coluna)
                        valores.append(item.text().strip() if item else '')
                    try:
                        simbolo.primitivas.append(Primitiva(
                            valores[0] or 'line', float(valores[1] or 0),
                            float(valores[2] or 0), float(valores[3] or 0),
                            float(valores[4] or 0)))
                    except ValueError:
                        continue
                for linha in range(tabela_terminais.rowCount()):
                    valores = []
                    for coluna in range(3):
                        item = tabela_terminais.item(linha, coluna)
                        valores.append(item.text().strip() if item else '')
                    try:
                        simbolo.terminais.append(TerminalSimbolo(
                            float(valores[0] or 0), float(valores[1] or 0),
                            valores[2] or 'n'))
                    except ValueError:
                        continue
                return simbolo

            def mostrar_previa():
                try:
                    simbolo = construir()
                    from .qet import parse_element
                    from .svg import render_preview
                    elemento = parse_element(simbolo.para_xml())
                    renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(
                        render_preview(elemento).svg.encode('utf-8')))
                    pm = QtGui.QPixmap(200, 150)
                    pm.fill(QtCore.Qt.white)
                    painter = QtGui.QPainter(pm)
                    renderer.render(painter)
                    painter.end()
                    previa.setPixmap(pm)
                except Exception as exc:
                    previa.setText(str(exc)[:80])

            def tabelas_para_canvas():
                try:
                    canvas.definir_simbolo(construir())
                except Exception:
                    pass

            def canvas_para_tabelas():
                simbolo = canvas.simbolo
                if simbolo is None:
                    return
                tabela_primitivas.blockSignals(True)
                tabela_terminais.blockSignals(True)
                tabela_primitivas.setRowCount(0)
                tabela_terminais.setRowCount(0)
                for primitiva in simbolo.primitivas:
                    linha = tabela_primitivas.rowCount()
                    tabela_primitivas.insertRow(linha)
                    for coluna, valor in enumerate((primitiva.tipo, primitiva.x, primitiva.y,
                                                    primitiva.x2, primitiva.y2)):
                        tabela_primitivas.setItem(linha, coluna,
                                                  QtWidgets.QTableWidgetItem(str(valor)))
                for terminal in simbolo.terminais:
                    linha = tabela_terminais.rowCount()
                    tabela_terminais.insertRow(linha)
                    for coluna, valor in enumerate((terminal.x, terminal.y,
                                                    terminal.orientacao)):
                        tabela_terminais.setItem(linha, coluna,
                                                 QtWidgets.QTableWidgetItem(str(valor)))
                tabela_primitivas.blockSignals(False)
                tabela_terminais.blockSignals(False)

            canvas.mudou.connect(canvas_para_tabelas)
            botao_remover_canvas.clicked.connect(lambda: canvas.remover_selecionado())
            abas.currentChanged.connect(lambda _i: canvas_para_tabelas())
            for tabela in (tabela_primitivas, tabela_terminais):
                tabela.itemChanged.connect(lambda _i: tabelas_para_canvas())
            botao_add_primitiva.clicked.connect(adicionar_primitiva)
            botao_add_terminal.clicked.connect(adicionar_terminal)
            botao_remover.clicked.connect(remover_linha)
            botao_previa.clicked.connect(mostrar_previa)

            confirmar = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Save | QtWidgets.QDialogButtonBox.Cancel)
            confirmar.accepted.connect(dialogo.accept)
            confirmar.rejected.connect(dialogo.reject)
            principal.addWidget(confirmar)

            if base is None:
                adicionar_terminal()
                adicionar_terminal()
                adicionar_primitiva()
            mostrar_previa()
            try:
                canvas.definir_simbolo(construir())
            except Exception:
                pass
            if dialogo.exec() != QtWidgets.QDialog.Accepted:
                return
            try:
                simbolo = construir()
                destino = simbolo.salvar()
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Salvar símbolo', str(exc))
                return
            self._biblioteca().recarregar()
            self.status.setText(f'Símbolo gravado em {destino}')
            self.pesquisar_biblioteca(simbolo.nome)

        def _favoritos(self):
            if self._favoritos_cache is None:
                from .favorites import Favoritos
                self._favoritos_cache = Favoritos()
            return self._favoritos_cache

        def alternar_favorito(self):
            atual = self.lista_biblioteca.currentItem()
            if atual is None:
                self.status.setText('Escolha um símbolo na lista para favoritar.')
                return
            caminho = Path(atual.data(QtCore.Qt.UserRole))
            favorito = self._favoritos().alternar(caminho)
            self.botao_favorito.setText('★ Favorito' if favorito else '☆ Favoritar')
            self.status.setText(
                f'{caminho.stem} marcado como favorito.' if favorito
                else f'{caminho.stem} removido dos favoritos.')
            self.popular_categorias()

        def atualizar_botao_favorito(self, simbolo):
            if simbolo is None:
                self.botao_favorito.setText('☆ Favoritar')
                return
            marcado = str(simbolo.caminho) in self._favoritos()
            self.botao_favorito.setText('★ Favorito' if marcado else '☆ Favoritar')

        def _mostrar_fonte_do_texto(self, linha):
            if self.editor is None or self.selected_index is None or linha < 0:
                return
            try:
                self.campo_fonte.setValue(
                    self.editor.text_size(self.page_box.currentIndex(),
                                          self.selected_index, linha))
            except Exception:
                pass

        def _preencher_variantes(self, simbolo):
            self.combo_variante.blockSignals(True)
            self.combo_variante.clear()
            variantes = self.biblioteca.variantes(simbolo) if simbolo is not None else []
            for rotulo, outro in variantes:
                self.combo_variante.addItem(rotulo, str(outro.caminho))
                if outro.caminho == simbolo.caminho:
                    self.combo_variante.setCurrentIndex(self.combo_variante.count() - 1)
            self.combo_variante.blockSignals(False)
            self.combo_variante.setEnabled(len(variantes) > 1)

        def trocar_variante(self, _indice=None):
            caminho = self.combo_variante.currentData()
            if not caminho:
                return
            self.simbolo_pendente = Path(caminho)
            self.orientacao_pendente = 0
            self.grade_mm = 10.0
            self._favoritos_cache = None
            self.snap_terminais = True
            self.status.setText(f'{Path(caminho).stem} · clique na folha '
                                '(R gira · Esc cancela)')

        def mostrar_previa(self, atual, anterior=None):
            if atual is None:
                self.previa_simbolo.setText('Selecione um símbolo')
                return
            caminho = Path(atual.data(QtCore.Qt.UserRole))
            from .library import Simbolo
            simbolo = next((s for s in self._biblioteca().simbolos if s.caminho == caminho), None)
            if simbolo is None:
                return
            self._preencher_variantes(simbolo)
            self.atualizar_botao_favorito(simbolo)
            try:
                svg = self._biblioteca().previa_svg(simbolo).encode('utf-8')
                renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg))
                pm = QtGui.QPixmap(240, 110)
                pm.fill(QtCore.Qt.white)
                painter = QtGui.QPainter(pm)
                renderer.render(painter)
                painter.end()
                self.previa_simbolo.setPixmap(pm)
            except Exception:
                self.previa_simbolo.setText('Sem prévia')

        def girar_simbolo_pendente(self):
            if self.simbolo_pendente is None:
                return
            self.orientacao_pendente = (self.orientacao_pendente + 1) % 4
            angulos = {0: '0°', 1: '90°', 2: '180°', 3: '270°'}
            self.status.setText(f'{self.simbolo_pendente.stem} · rotação '
                                f'{angulos[self.orientacao_pendente]} · clique na folha '
                                '(R gira · Esc cancela)')

        def preparar_insercao(self):
            item = self.lista_biblioteca.currentItem()
            if item is None:
                self.status.setText('Escolha um símbolo da biblioteca.')
                return
            self.simbolo_pendente = Path(item.data(QtCore.Qt.UserRole))
            self.orientacao_pendente = 0
            self.grade_mm = 10.0
            self._favoritos_cache = None
            self.snap_terminais = True
            self.status.setText(f'Clique na folha para inserir {self.simbolo_pendente.stem} · '
                                'R gira · Esc cancela')

        def mudar_grade(self, _indice=None):
            self.grade_mm = float(self.combo_grade.currentData() or 10.0)
            self.status.setText(f'Grade de {self.grade_mm:g} mm.')

        def mudar_snap(self, estado):
            self.snap_terminais = bool(estado)
            self.status.setText('Snap a terminais ligado.' if self.snap_terminais
                                else 'Snap a terminais desligado (só grade).')

        def _snap(self, cena):
            """Ajusta o ponto à grade configurada e, se ligado, ao terminal mais próximo."""
            grade = float(getattr(self, 'grade_mm', 10.0) or 10.0)
            x = round(cena.x() / grade) * grade
            y = round(cena.y() / grade) * grade
            if getattr(self, 'snap_terminais', True) and self.editor is not None:
                from .project import terminal_world
                tolerancia = max(grade * 0.9, 4.0)
                melhor = None
                folha = self.editor.project.sheets[self.page_box.currentIndex()]
                for componente in folha.components:
                    for terminal in componente.terminals:
                        tx, ty = terminal_world(componente, terminal)
                        distancia = ((tx - cena.x()) ** 2 + (ty - cena.y()) ** 2) ** 0.5
                        if distancia <= tolerancia and (melhor is None or distancia < melhor[0]):
                            melhor = (distancia, tx, ty)
                if melhor is not None:
                    return melhor[1], melhor[2]
            return x, y

        def inserir_simbolo_em(self, caminho, cena, identificacao=''):
            """Insere um símbolo solto (drag & drop) na posição da folha."""
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return None
            x, y = self._snap(cena)
            try:
                indice = self.editor.add_component(self.page_box.currentIndex(),
                                                   caminho, x, y,
                                                   orientation=self.orientacao_pendente,
                                                   identificacao=identificacao)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Inserir símbolo', str(exc))
                return None
            self._recentes.insert(0, str(Path(caminho)))
            self._recentes = list(dict.fromkeys(self._recentes))[:12]
            self.dirty_hint()
            self._refresh(selected=indice)
            self.status.setText(f'{Path(caminho).stem} inserido em {x:.0f},{y:.0f}.')
            return indice

        def inserir_no_ponto(self, cena):
            if self.simbolo_pendente is None or self.editor is None:
                return
            x, y = self._snap(cena)
            try:
                indice = self.editor.add_component(self.page_box.currentIndex(),
                                                   self.simbolo_pendente, x, y,
                                                   orientation=self.orientacao_pendente)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Inserir símbolo', str(exc))
                return
            self.simbolo_pendente = None
            self.orientacao_pendente = 0
            self.grade_mm = 10.0
            self._favoritos_cache = None
            self.snap_terminais = True
            self.dirty_hint()
            self._refresh(selected=indice)
            self.status.setText(f'Símbolo inserido em {x:.0f},{y:.0f} — arraste para ajustar.')

        def dirty_hint(self):
            if self.editor is not None:
                self.editor.dirty = True
                self._update_document_title()
                self._update_buttons()

        # ---------- condutores ----------
        def alternar_modo_fio(self, ativo=None):
            self.modo_fio = bool(ativo) if ativo is not None else not self.modo_fio
            self.terminal_origem = None
            self._marcar_terminais()
            if self.modo_fio:
                self.status.setText('Condutor: clique no terminal de origem e depois no destino. '
                                    'Clicar sobre um fio existente cria um ponto de derivação. '
                                    'Esc cancela.')
            else:
                self.status.setText('Ferramenta de condutor desligada.')

        def _marcar_terminais(self):
            """Desenha círculos nos terminais para orientar o clique."""
            for item in list(getattr(self, '_marcadores', [])):
                try:
                    if item.scene() is not None:
                        self._scene.removeItem(item)
                except RuntimeError:
                    pass
            self._marcadores = []
            if not self.modo_fio or self.project is None:
                return
            cor = QtGui.QColor('#0ea5e9')
            for componente in self.project.project.sheets[self.page_box.currentIndex()].components:
                for terminal in componente.terminals:
                    x, y = terminal_world(componente, terminal)
                    marcador = QtWidgets.QGraphicsEllipseItem(x - 2.5, y - 2.5, 5, 5)
                    caneta = QtGui.QPen(cor)
                    caneta.setCosmetic(True)
                    caneta.setWidthF(1.2)
                    marcador.setPen(caneta)
                    marcador.setBrush(QtGui.QBrush(QtGui.QColor(14, 165, 233, 120)))
                    marcador.setZValue(50)
                    marcador.setAcceptedMouseButtons(QtCore.Qt.NoButton)
                    self._scene.addItem(marcador)
                    self._marcadores.append(marcador)

        def clicar_terminal(self, cena):
            folha = self.page_box.currentIndex()
            alvo = self._terminal_mais_proximo(folha, cena)
            if alvo is None:
                # sem terminal: se houver um fio sob o cursor, cria derivação (T)
                fio = self._fio_perto(cena, tolerancia=12.0)
                if fio is not None and self.terminal_origem is not None:
                    try:
                        self.editor.add_derivation(folha, fio, (cena.x(), cena.y()),
                                                   self.terminal_origem)
                    except Exception as exc:
                        self.status.setText(str(exc))
                        return
                    self.terminal_origem = None
                    self.dirty_hint()
                    self._refresh()
                    self._marcar_terminais()
                    self.status.setText('Ponto de derivação criado (T). Continue clicando '
                                        'ou Esc para encerrar.')
                    return
                self.status.setText('Nenhum terminal ou condutor próximo do clique.')
                return
            if self.terminal_origem is None:
                self.terminal_origem = alvo
                self.status.setText(f'Terminal de origem: {alvo} — clique no destino.')
                self.atualizar_previa_fio(cena) if cena is not None else None
                return
            if alvo == self.terminal_origem:
                self.status.setText('Escolha um terminal diferente.')
                return
            try:
                self.editor.add_conductor(folha, self.terminal_origem, alvo)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Condutor', str(exc))
                self.terminal_origem = None
                return
            self.terminal_origem = None
            self.dirty_hint()
            self._refresh()
            self._marcar_terminais()
            self.status.setText('Condutor criado. Clique em outro terminal para continuar '
                                '(Esc encerra).')

        def atualizar_previa_fio(self, cena):
            """Linha elástica do terminal de origem até o cursor."""
            if self.terminal_origem is None or self.editor is None:
                self.limpar_previa_fio()
                return
            origem = self.editor_posicao_terminal(self.page_box.currentIndex(), self.terminal_origem)
            if origem is None:
                return
            if self._previa_fio is None:
                caneta = QtGui.QPen(QtGui.QColor('#0284c7'))
                caneta.setCosmetic(True)
                caneta.setWidthF(1.6)
                caneta.setStyle(QtCore.Qt.DashLine)
                self._previa_fio = QtWidgets.QGraphicsLineItem()
                self._previa_fio.setPen(caneta)
                self._previa_fio.setZValue(40)
                self._previa_fio.setAcceptedMouseButtons(QtCore.Qt.NoButton)
                self._scene.addItem(self._previa_fio)
            self._previa_fio.setLine(origem[0], origem[1], cena.x(), cena.y())

        def limpar_previa_fio(self):
            if getattr(self, '_previa_fio', None) is not None:
                try:
                    if self._previa_fio.scene() is not None:
                        self._scene.removeItem(self._previa_fio)
                except RuntimeError:
                    pass
                self._previa_fio = None

        def editor_posicao_terminal(self, folha, terminal_id):
            if self.editor is None:
                return None
            for componente in self.editor.project.sheets[folha].components:
                for terminal in componente.terminals:
                    if terminal.id == terminal_id:
                        return terminal_world(componente, terminal)
            return None

        def _terminal_mais_proximo(self, folha, cena, tolerancia=40.0):
            if self.editor is None:
                return None
            pagina = self.editor.project.sheets[folha]
            melhor, distancia = None, tolerancia
            for componente in pagina.components:
                for terminal in componente.terminals:
                    px, py = terminal_world(componente, terminal)
                    d = ((cena.x() - px) ** 2 + (cena.y() - py) ** 2) ** 0.5
                    if d < distancia:
                        melhor, distancia = terminal.id, d
            if melhor is not None:
                return melhor
            # clique sobre o corpo do símbolo: usa o terminal mais próximo dele
            for componente in pagina.components:
                dx = abs(cena.x() - componente.x)
                dy = abs(cena.y() - componente.y)
                if dx <= 60 and dy <= 60 and componente.terminals:
                    candidato = min(
                        componente.terminals,
                        key=lambda t: ((cena.x() - terminal_world(componente, t)[0]) ** 2 +
                                       (cena.y() - terminal_world(componente, t)[1]) ** 2))
                    return candidato.id
            return None

        # ---------- edição ----------
        def excluir_selecionado(self):
            if self.editor is None or self.selected_index is None:
                return
            folha = self.page_box.currentIndex()
            try:
                self.editor.delete_component(folha, self.selected_index)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Excluir', str(exc))
                return
            self.dirty_hint()
            self.selected_index = None
            self._refresh()

        def _novo_editor(self, dados: bytes, titulo_arquivo: str = ''):
            self.editor = EditableProject(dados)
            self.project = ProjectPreviewer(self.editor.data)
            self.path = None
            self.page_box.blockSignals(True)
            self.page_box.clear()
            for folha in self.project.project.sheets:
                self.page_box.addItem(f'{folha.index + 1:02d} — {folha.title or "Sem título"}')
            self.page_box.setEnabled(bool(self.project.project.sheets))
            self.page_box.blockSignals(False)
            if self.project.project.sheets:
                self.page_box.setCurrentIndex(0)
                self.select_sheet(0)
            self._update_buttons()
            self._update_document_title()
            self._sincronizar_propriedades()

        def aplicar_carimbo(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            try:
                self.editor.set_titleblock(self.campo_empresa.text().strip(),
                                           self.campo_cliente.text().strip(),
                                           self.campo_responsavel.text().strip(),
                                           self.campo_escala.text().strip() or None)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Carimbo', str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self.status.setText('Carimbo atualizado.')

        def _carregar_carimbo(self):
            if self.editor is None:
                return
            props = self.editor.properties()
            self.campo_empresa.setText(props.get('uhry-empresa', ''))
            self.campo_cliente.setText(props.get('uhry-cliente', ''))
            self.campo_responsavel.setText(props.get('uhry-responsavel', ''))
            self.campo_escala.setText(props.get('uhry-escala', ''))

        def novo_projeto(self):
            titulo, ok = QtWidgets.QInputDialog.getText(
                self, 'Novo projeto', 'Título do projeto:', text='Novo projeto')
            if not ok or not titulo.strip():
                return
            try:
                self._novo_editor(EditableProject.novo_projeto(titulo.strip()))
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Novo projeto', str(exc))
                return
            self.status.setText('Projeto novo criado — use Salvar cópia para gravar o .qet.')

        def nova_folha(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            titulo, ok = QtWidgets.QInputDialog.getText(
                self, 'Nova folha', 'Título da folha:', text=f'Folha {self.page_box.count() + 1}')
            if not ok:
                return
            try:
                indice = self.editor.add_sheet(titulo.strip())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Nova folha', str(exc))
                return
            self.dirty_hint()
            self.path = self.path
            self.project = ProjectPreviewer(self.editor.data)
            self.page_box.blockSignals(True)
            self.page_box.addItem(f'{indice + 1:02d} — {titulo or "Sem título"}')
            self.page_box.blockSignals(False)
            self.page_box.setCurrentIndex(indice)
            self.status.setText('Folha criada.')

        def mover_folha(self, passo):
            if self.editor is None:
                return
            atual = self.page_box.currentIndex()
            destino = atual + int(passo)
            try:
                novo = self.editor.move_sheet(atual, destino)
            except Exception as exc:
                self.status.setText(str(exc))
                return
            if novo == atual:
                self.status.setText('A folha já está na ponta.')
                return
            self.dirty_hint()
            self.project = ProjectPreviewer(self.editor.data)
            self.page_box.blockSignals(True)
            self.page_box.clear()
            for folha in self.project.project.sheets:
                self.page_box.addItem(f'{folha.index + 1:02d} — {folha.title or "Sem título"}')
            self.page_box.blockSignals(False)
            self.page_box.setCurrentIndex(novo)
            self._refresh()
            self.status.setText(f'Folha movida para a posição {novo + 1}.')

        def duplicar_folha(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            indice = self.page_box.currentIndex()
            try:
                novo = self.editor.duplicate_sheet(indice)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Duplicar folha', str(exc))
                return
            self.dirty_hint()
            self.project = ProjectPreviewer(self.editor.data)
            titulo = self.project.project.sheets[novo].title or 'Sem título'
            self.page_box.blockSignals(True)
            self.page_box.addItem(f'{novo + 1:02d} — {titulo}')
            self.page_box.blockSignals(False)
            self.page_box.setCurrentIndex(novo)
            self.status.setText('Folha duplicada.')

        def renomear_folha(self):
            if self.editor is None:
                return
            indice = self.page_box.currentIndex()
            atual = self.project.project.sheets[indice].title or ''
            titulo, ok = QtWidgets.QInputDialog.getText(
                self, 'Renomear folha', 'Novo título:', text=atual)
            if not ok or not titulo.strip():
                return
            try:
                self.editor.rename_sheet(indice, titulo.strip())
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Renomear folha', str(exc))
                return
            self.dirty_hint()
            self.page_box.setItemText(indice, f'{indice + 1:02d} — {titulo.strip()}')
            self._refresh()

        def excluir_folha(self):
            if self.editor is None:
                return
            if self.page_box.count() <= 1:
                self.status.setText('O projeto precisa manter pelo menos uma folha.')
                return
            indice = self.page_box.currentIndex()
            resposta = QtWidgets.QMessageBox.question(
                self, 'Excluir folha', f'Excluir a folha {indice + 1}?',
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
                QtWidgets.QMessageBox.No)
            if resposta != QtWidgets.QMessageBox.Yes:
                return
            try:
                self.editor.delete_sheet(indice)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Excluir folha', str(exc))
                return
            self.dirty_hint()
            self.project = ProjectPreviewer(self.editor.data)
            self.page_box.blockSignals(True)
            self.page_box.removeItem(indice)
            self.page_box.blockSignals(False)
            self.page_box.setCurrentIndex(0)
            self.status.setText('Folha excluída.')

        # ---------- condutores: seleção e vértices ----------
        def _geometria_fio(self, indice):
            try:
                return self.editor.conductor_points(self.page_box.currentIndex(), indice)
            except Exception:
                return None

        def _fio_perto(self, cena, tolerancia=6.0):
            if self.editor is None:
                return None
            folha = self.page_box.currentIndex()
            total = len(self.editor.project.sheets[folha].conductors)
            melhor, distancia = None, tolerancia
            for indice in range(total):
                pontos = self._geometria_fio(indice)
                if not pontos:
                    continue
                for (x1, y1), (x2, y2) in zip(pontos, pontos[1:]):
                    dx, dy = x2 - x1, y2 - y1
                    comprimento = (dx * dx + dy * dy) ** 0.5 or 1e-9
                    t = ((cena.x() - x1) * dx + (cena.y() - y1) * dy) / (comprimento ** 2)
                    t = max(0.0, min(1.0, t))
                    px, py = x1 + t * dx, y1 + t * dy
                    d = ((cena.x() - px) ** 2 + (cena.y() - py) ** 2) ** 0.5
                    if d < distancia:
                        melhor, distancia = indice, d
            return melhor

        def selecionar_fio_no_ponto(self, cena):
            indice = self._fio_perto(cena)
            if indice is None:
                self.selected_wire = None
                self._desenhar_vertices()
                return False
            self.selected_wire = indice
            self.selected_index = None
            try:
                folha_atual = self.page_box.currentIndex()
                self.campo_numero_fio.setText(
                    self.editor.conductor_number(folha_atual, indice))
                self.campo_cabo.setText(self.editor.conductor_cable(folha_atual, indice))
                self.campo_secao.setText(self.editor.conductor_section(folha_atual, indice))
            except Exception:
                pass
            self._desenhar_vertices()
            self.status.setText(f'Condutor {indice + 1} selecionado — arraste os quadrados '
                                'para ajustar o caminho, Delete remove.')
            return True

        def _desenhar_vertices(self):
            for item in list(getattr(self, '_vertices', [])):
                try:
                    if item.scene() is not None:
                        self._scene.removeItem(item)
                except RuntimeError:
                    pass
            self._vertices = []
            if self.selected_wire is None:
                return
            pontos = self._geometria_fio(self.selected_wire)
            if not pontos:
                return
            caneta = QtGui.QPen(QtGui.QColor('#dc2626'))
            caneta.setCosmetic(True)
            caneta.setWidthF(1.2)
            for posicao, (x, y) in enumerate(pontos):
                if posicao in (0, len(pontos) - 1):
                    continue
                quadrado = QtWidgets.QGraphicsRectItem(x - 2, y - 2, 4, 4)
                quadrado.setPen(caneta)
                quadrado.setBrush(QtGui.QBrush(QtGui.QColor('#fecaca')))
                quadrado.setZValue(60)
                quadrado.setAcceptedMouseButtons(QtCore.Qt.NoButton)
                self._scene.addItem(quadrado)
                self._vertices.append(quadrado)

        def iniciar_arraste_vertice(self, cena, tolerancia=6.0):
            if self.selected_wire is None:
                return False
            pontos = self._geometria_fio(self.selected_wire)
            if not pontos:
                return False
            for posicao in range(1, len(pontos) - 1):
                x, y = pontos[posicao]
                if ((cena.x() - x) ** 2 + (cena.y() - y) ** 2) ** 0.5 <= tolerancia:
                    self._arrastando_vertice = posicao
                    return True
            return False

        def atualizar_arraste_vertice(self, cena):
            posicao = self._arrastando_vertice
            if posicao is None or not self._vertices:
                return
            alvo = self._vertices[posicao - 1] if posicao - 1 < len(self._vertices) else None
            if alvo is not None:
                alvo.setRect(cena.x() - 2, cena.y() - 2, 4, 4)

        def concluir_arraste_vertice(self, cena):
            posicao = self._arrastando_vertice
            self._arrastando_vertice = None
            self._texto_arrastando = None
            self._alcas = []
            self._alca_ativa = None
            if posicao is None or self.selected_wire is None:
                return
            try:
                self.editor.move_conductor_point(self.page_box.currentIndex(),
                                                 self.selected_wire, posicao,
                                                 *self._snap(cena))
            except Exception as exc:
                self.status.setText(str(exc))
                return
            self.dirty_hint()
            self._refresh()
            self._desenhar_vertices()
            self.status.setText('Caminho do condutor ajustado.')

        def excluir_condutor_selecionado(self):
            if self.selected_wire is None or self.editor is None:
                return False
            try:
                self.editor.delete_conductor(self.page_box.currentIndex(), self.selected_wire)
            except Exception as exc:
                self.status.setText(str(exc))
                return False
            self.selected_wire = None
            self.dirty_hint()
            self._refresh()
            self.status.setText('Condutor excluído — Desfazer restaura.')
            return True

        def copiar_selecionado(self):
            if self.editor is None or self.selected_index is None:
                self.status.setText('Selecione um componente para copiar.')
                return
            try:
                self._area_transferencia = self.editor.copy_component(
                    self.page_box.currentIndex(), self.selected_index)
                self.status.setText('Componente copiado — use Colar.')
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Copiar', str(exc))

        def colar_componente(self):
            if self.editor is None or not getattr(self, '_area_transferencia', ''):
                self.status.setText('Nada para colar.')
                return
            try:
                novo = self.editor.paste_component(self.page_box.currentIndex(),
                                                   self._area_transferencia, 40, 40)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Colar', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=novo)
            self.status.setText('Componente colado.')

        def duplicar_selecionado(self):
            if self.editor is None or self.selected_index is None:
                return
            folha = self.page_box.currentIndex()
            try:
                novo = self.editor.duplicate_component(folha, self.selected_index, 40, 40)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Duplicar', str(exc))
                return
            self.dirty_hint()
            self._refresh(selected=novo)

        def move_component(self, index, x, y):
            try:
                self.editor.move_component(self.page_box.currentIndex(), index, x, y)
            except EditError as exc:
                QtWidgets.QMessageBox.information(self, 'Movimento bloqueado', str(exc))
            self._refresh(selected=index)

        def edit_position(self):
            """Exact X/Y editing without touching connected conductors."""
            if self.editor is None or self.selected_index is None:
                return
            sheet_index = self.page_box.currentIndex()
            component_index = self.selected_index
            old_x, old_y = self.editor.component_position(sheet_index, component_index)
            dialog = QtWidgets.QDialog(self)
            dialog.setWindowTitle(f'Posição do componente {component_index + 1}')
            layout = QtWidgets.QFormLayout(dialog)
            spinboxes = []
            for caption, value in (('X (unidades QET):', old_x), ('Y (unidades QET):', old_y)):
                spin = QtWidgets.QDoubleSpinBox(dialog)
                spin.setRange(-20000, 20000)
                spin.setDecimals(2)
                spin.setSingleStep(10)
                spin.setValue(value)
                layout.addRow(caption, spin)
                spinboxes.append(spin)
            buttons = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel, dialog)
            buttons.accepted.connect(dialog.accept)
            buttons.rejected.connect(dialog.reject)
            layout.addRow(buttons)
            accepted = getattr(QtWidgets.QDialog, 'Accepted', None)
            if accepted is None:
                accepted = QtWidgets.QDialog.DialogCode.Accepted
            if dialog.exec() != accepted:
                return
            try:
                self.editor.move_component(sheet_index, component_index,
                                           spinboxes[0].value(), spinboxes[1].value())
            except EditError as exc:
                QtWidgets.QMessageBox.warning(self, 'Movimento bloqueado', str(exc))
                return
            self._refresh(selected=component_index)

        def rotate_component(self):
            if self.selected_index is None:
                return
            try:
                self.editor.rotate_component(self.page_box.currentIndex(), self.selected_index)
            except EditError as exc:
                QtWidgets.QMessageBox.information(self, 'Rotação bloqueada', str(exc))
            self._refresh(selected=self.selected_index)

        def edit_text(self):
            if self.editor is None or self.selected_index is None:
                return
            fields = self.editor.text_fields(self.page_box.currentIndex(), self.selected_index)
            if not fields:
                self.status.setText('Este componente não possui textos dinâmicos editáveis.')
                return
            choices = [f'{i + 1:02d} — {value[:70] or "(vazio)"}'
                       for i, value in enumerate(fields)]
            if len(fields) == 1:
                field_index = 0
            else:
                chosen, ok = QtWidgets.QInputDialog.getItem(
                    self, 'Selecionar texto', 'Campo do componente:', choices, 0, False)
                if not ok:
                    return
                field_index = choices.index(chosen)
            value, ok = QtWidgets.QInputDialog.getMultiLineText(
                self, 'Editar texto', 'Novo texto:', fields[field_index])
            if not ok:
                return
            try:
                self.editor.set_text(self.page_box.currentIndex(), self.selected_index,
                                     field_index, value)
            except EditError as exc:
                QtWidgets.QMessageBox.warning(self, 'Edição bloqueada', str(exc))
                return
            self._refresh(selected=self.selected_index)

        def _atualizar_rotulos_historico(self):
            try:
                desfazer = self.editor.undo_label if self.editor is not None and self.editor.can_undo else ''
                refazer = self.editor.redo_label if self.editor is not None and self.editor.can_redo else ''
            except Exception:
                desfazer = refazer = ''
            self.undo_button.setText(f'Desfazer ({desfazer})' if desfazer else 'Desfazer')
            self.redo_button.setText(f'Refazer ({refazer})' if refazer else 'Refazer')
            self.undo_button.setEnabled(bool(desfazer))
            self.redo_button.setEnabled(bool(refazer))
            self.undo_button.setToolTip(f'Desfazer: {desfazer}' if desfazer else 'Nada para desfazer')
            self.redo_button.setToolTip(f'Refazer: {refazer}' if refazer else 'Nada para refazer')

        def undo(self):
            if self.editor is None or not self.editor.can_undo:
                return
            try:
                self.editor.undo()
            except EditError as exc:
                QtWidgets.QMessageBox.warning(self, 'Desfazer', str(exc))
                return
            self._refresh(selected=self.selected_index)
            self._atualizar_rotulos_historico()

        def redo(self):
            if self.editor is None or not self.editor.can_redo:
                return
            try:
                self.editor.redo()
            except EditError as exc:
                QtWidgets.QMessageBox.warning(self, 'Refazer', str(exc))
                return
            self._refresh(selected=self.selected_index)
            self._atualizar_rotulos_historico()

        def abrir_qet(self, caminho):
            """Abre um .qet arrastado para a janela (ou escolhido no botão)."""
            caminho = Path(caminho)
            if not caminho.is_file() or caminho.suffix.lower() != '.qet':
                self.status.setText(f'Não é um arquivo .qet: {caminho.name}')
                return
            try:
                editor = EditableProject.open(caminho)
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Abrir projeto', str(exc))
                return
            self.editor = editor
            self.editor.path = caminho
            self.project = ProjectPreviewer(editor.data)
            self.path = caminho
            _remember_path(caminho)
            self.selected_index = None
            self.selected_indices = set()
            self.selected_wire = None
            self.modo_fio = False
            self.simbolo_pendente = None
            self.terminal_origem = None
            self.file_label.setText(
                f'Projeto: {caminho.name} · {len(self.project.project.sheets)} folha(s)')
            self.page_box.blockSignals(True)
            self.page_box.clear()
            for folha in self.project.project.sheets:
                self.page_box.addItem(
                    f'{folha.index + 1:02d} — {folha.title or "Sem título"}')
            self.page_box.setEnabled(bool(self.project.project.sheets))
            self.page_box.blockSignals(False)
            if self.project.project.sheets:
                self.page_box.setCurrentIndex(0)
                self.select_sheet(0)
            self._update_buttons()
            self._update_document_title()
            self._refresh()
            self.status.setText(f'Projeto aberto: {caminho.name}')

        def salvar_projeto(self):
            if self.editor is None:
                self.status.setText('Abra ou crie um projeto primeiro.')
                return
            alvo = getattr(self.editor, 'path', None) or self.editor.source
            if alvo is None:
                self.save_copy()
                return
            resposta = QtWidgets.QMessageBox.question(
                self, 'Salvar',
                f'Sobrescrever “{Path(alvo).name}”?\n'
                'A versão anterior fica guardada como .bak.',
                QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No)
            if resposta != QtWidgets.QMessageBox.Yes:
                return
            try:
                destino = self.editor.save()
            except Exception as exc:
                QtWidgets.QMessageBox.warning(self, 'Salvar', str(exc))
                return
            self.status.setText(f'Projeto salvo em {destino}')

        def save_copy(self):
            if self.editor is None:
                self.status.setText('Crie ou abra um projeto primeiro.')
                return
            if self.path is None:
                # projeto novo: primeira gravação escolhe pasta e nome
                pasta = Path.home() / 'Downloads'
                if not pasta.is_dir():
                    pasta = Path.home()
                titulo = (self.editor.properties().get('uhry-empresa') or 'projeto').strip() or 'projeto'
                default = pasta / 'projeto_novo.qet'
            else:
                destination_folder = ((Path.home() / 'Downloads')
                                      if str(self.path).startswith('/usr/share/')
                                      else self.path.parent)
                if not destination_folder.is_dir():
                    destination_folder = Path.home()
                default = destination_folder / (self.path.stem + '_editado.qet')
            count = 2
            while default.exists():
                default = destination_folder / f'{self.path.stem}_editado_{count}.qet'
                count += 1
            path, _ = QtWidgets.QFileDialog.getSaveFileName(
                self, 'Salvar uma NOVA cópia QET (não sobrescreve)', str(default),
                'Projetos QElectroTech (*.qet)')
            if not path:
                return
            try:
                output = self.editor.save_copy(path)
                if self.path is None:      # primeiro salvamento do projeto novo
                    self.path = Path(output)
                    self.file_label.setText(f'Projeto: {self.path.name} · '
                                            f'{len(self.project.project.sheets)} folha(s) · '
                                            'salvo')
                    self._update_document_title()
            except (OSError, EditError, ProjectFormatError) as exc:
                QtWidgets.QMessageBox.warning(self, 'Não foi possível salvar', str(exc))
                return
            QtWidgets.QMessageBox.information(
                self, 'Cópia criada', f'Cópia salva em:\n{output}\n\n'
                'O arquivo original não foi modificado. '\
                'Abra a cópia no QElectroTech para conferir o esquema.')
            self.status.setText(f'Cópia salva: {output.name}. Original preservado.')
            self._update_buttons()
            self._update_document_title()
            self._sincronizar_propriedades()

    main = getMainWindow()
    mdi = _find_mdi_area(main)
    if _mdi_window is None:
        # QMdiSubWindow is owned by the FreeCAD central document area. This is
        # deliberately NOT a TechDraw::DrawPage or an FCStd document: QET edits
        # remain within the original QET model and are saved as a separate copy.
        # A configuração (biblioteca, propriedades, verificação) vai para um dock
        # na mesma área da janela "Tarefas"; a área de desenho fica só com a folha.
        cena = QtWidgets.QGraphicsScene()
        view = _ZoomView(cena)
        panel = _Panel(scene=cena, view=view)
        view.painel = panel
        globals()['_active_panel'] = panel

        area_desenho = QtWidgets.QWidget()
        area_desenho.painel_qet = panel
        layout_desenho = QtWidgets.QVBoxLayout(area_desenho)
        layout_desenho.setContentsMargins(0, 0, 0, 0)
        layout_desenho.setSpacing(2)
        layout_desenho.addWidget(view, 1)
        layout_desenho.addWidget(panel.status)

        window = _PageWindow(mdi)
        window.setWidget(area_desenho)
        window.setObjectName('FreeEletroTech_QETDocument')
        window.setWindowTitle(f'FreeEletroTech v{_VERSAO} — Editor QET')
        window.setAttribute(_enum(QtCore, 'WidgetAttribute', 'WA_DeleteOnClose'), False)
        mdi.addSubWindow(window)

        def clear_reference(*_args):
            global _mdi_window
            _mdi_window = None

        window.destroyed.connect(clear_reference)
        _mdi_window = window

        dock = QtWidgets.QDockWidget('FreeEletroTech', main)
        dock.setObjectName('FreeEletroTech_Configuracoes')
        dock.setWidget(panel)
        dock.setMinimumWidth(300)
        dock.setSizePolicy(QtWidgets.QSizePolicy.Preferred, QtWidgets.QSizePolicy.Expanding)
        recursos = getattr(QtWidgets.QDockWidget, 'DockWidgetFeature', QtWidgets.QDockWidget)
        dock.setFeatures(recursos.DockWidgetMovable | recursos.DockWidgetFloatable
                         | recursos.DockWidgetClosable)
        _areas = (getattr(QtCore.Qt, 'LeftDockWidgetArea', 0x1)
                  | getattr(QtCore.Qt, 'RightDockWidgetArea', 0x2)
                  | getattr(QtCore.Qt, 'BottomDockWidgetArea', 0x8))
        dock.setAllowedAreas(_areas)
        main.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)
        try:
            dock.setMinimumHeight(180)
        except Exception:
            pass
        # Junta com a janela de Tarefas, como aba vizinha.
        for existente in main.findChildren(QtWidgets.QDockWidget):
            titulo = (existente.windowTitle() or '').lower()
            if existente is not dock and ('tarefa' in titulo or 'task' in titulo):
                main.tabifyDockWidget(existente, dock)
                dock.raise_()
                break
        panel.dock = dock
        # garante que a aba da bancada fique na frente, junto de Tarefas
        QtCore.QTimer.singleShot(300, dock.raise_)
        QtCore.QTimer.singleShot(1200, dock.raise_)
        recent = _recent_path()
        if recent:
            panel.open_file(recent)
        elif ask_for_file:
            panel.choose_file()
        # As with a TechDraw page, give the schematic the whole drawing area.
        window.showMaximized()
    else:
        if _mdi_window not in mdi.subWindowList():
            mdi.addSubWindow(_mdi_window)
        _mdi_window.show()
    mdi.setActiveSubWindow(_mdi_window)
    _mdi_window.raise_()
    _active_panel.view.setFocus()
    # Fit after the editor has actually been laid out in the central area.
    QtCore.QTimer.singleShot(0, _active_panel.view.fit_page)


def _painel_ativo():
    if _active_panel is None:
        raise ExportError('Abra o editor QET antes de exportar')
    return _active_panel


def export_active_pdf() -> None:
    """Exporta as folhas do projeto aberto em PDF vetorial."""
    QtCore, QtGui, QtWidgets, QtSvg = _qt()
    from FreeCADGui import getMainWindow
    try:
        painel = _painel_ativo()
    except ExportError as exc:
        QtWidgets.QMessageBox.information(getMainWindow(), 'Exportar PDF', str(exc))
        return
    sugestao = str(Path.home() / 'folhas_qet.pdf')
    caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
        getMainWindow(), 'Salvar PDF com as folhas', sugestao, 'PDF (*.pdf)')
    if not caminho:
        return
    try:
        destino = exportar_pdf(painel.project, caminho)
    except (ExportError, OSError, ValueError) as exc:
        QtWidgets.QMessageBox.warning(getMainWindow(), 'Falha ao exportar', str(exc))
        return
    QtWidgets.QMessageBox.information(getMainWindow(), 'PDF gerado', str(destino))


def export_active_csv() -> None:
    """Exporta a lista de componentes do projeto aberto em CSV."""
    QtCore, QtGui, QtWidgets, QtSvg = _qt()
    from FreeCADGui import getMainWindow
    try:
        painel = _painel_ativo()
    except ExportError as exc:
        QtWidgets.QMessageBox.information(getMainWindow(), 'Lista de componentes', str(exc))
        return
    sugestao = str(Path.home() / 'componentes_qet.csv')
    caminho, _ = QtWidgets.QFileDialog.getSaveFileName(
        getMainWindow(), 'Salvar lista de componentes', sugestao, 'CSV (*.csv)')
    if not caminho:
        return
    try:
        destino, linhas = exportar_lista(painel.editor.data, caminho)
    except (ExportError, OSError, ValueError) as exc:
        QtWidgets.QMessageBox.warning(getMainWindow(), 'Falha ao exportar', str(exc))
        return
    QtWidgets.QMessageBox.information(getMainWindow(), 'Lista gerada',
                                      f'{linhas} componentes\n{destino}')


def register_commands(icon_path: str) -> None:
    import FreeCADGui as Gui

    class OpenQETCommand:
        def GetResources(self):
            return {
                'Pixmap': icon_path,
                'MenuText': 'Editor de esquemas QET',
                'ToolTip': 'Editar textos, posição X/Y e orientação de componentes sem fios; desfazer/refazer e salvar cópia QET',
            }

        def Activated(self):
            show_viewer()

        def IsActive(self):
            return True

    class ExportPdfCommand:
        def GetResources(self):
            return {'Pixmap': icon_path,
                    'MenuText': 'Exportar folhas em PDF',
                    'ToolTip': 'Gera PDF vetorial das folhas do projeto QET aberto'}

        def Activated(self):
            export_active_pdf()

        def IsActive(self):
            return True

    class ExportCsvCommand:
        def GetResources(self):
            return {'Pixmap': icon_path,
                    'MenuText': 'Lista de componentes (CSV)',
                    'ToolTip': 'Gera CSV com folha, símbolo e identificação dos componentes'}

        def Activated(self):
            export_active_csv()

        def IsActive(self):
            return True

    Gui.addCommand('FreeEletroTech_AbrirQET', OpenQETCommand())
    if True:
        Gui.addCommand('FreeEletroTech_ExportarPDF', ExportPdfCommand())
        Gui.addCommand('FreeEletroTech_ExportarCSV', ExportCsvCommand())
