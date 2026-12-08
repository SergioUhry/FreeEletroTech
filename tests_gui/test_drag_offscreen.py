"""Teste de interação gráfica real (Qt offscreen) sobre a bancada FreeEletroTech.

Exercita o mesmo caminho de eventos do editor: QGraphicsView -> QGraphicsItem ->
_Panel.move_component -> EditableProject (com reroteação dos condutores).

Uso (a partir da pasta da bancada):
    QT_QPA_PLATFORM=offscreen freecadcmd tests_gui/test_drag_offscreen.py

O resultado é gravado em /tmp/guitest_diag.txt e o código de saída é 0 quando
o arraste e as conexões estão corretos.
"""
from __future__ import annotations

import sys
import types
from pathlib import Path

LOG = open('/tmp/guitest_diag.txt', 'w', buffering=1)


def log(*partes):
    print(*partes, file=LOG)


MOD = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MOD))


def _exemplo(nome: str = 'industrial.qet') -> Path | None:
    """Acha um projeto de exemplo do QElectroTech em qualquer instalação.

    Cobre pacote do sistema, Flatpak (host em /run/host) e uma pasta indicada
    por QET_EXEMPLOS.
    """
    import os
    raizes = []
    if os.environ.get('QET_EXEMPLOS'):
        raizes.append(Path(os.environ['QET_EXEMPLOS']))
    try:
        from freeeletrotech.library import bibliotecas_possiveis
        raizes.extend(raiz.parent / 'examples' for raiz in bibliotecas_possiveis())
    except Exception:
        pass
    raizes.extend([Path('/usr/share/qelectrotech/examples'),
                   Path('/run/host/usr/share/qelectrotech/examples'),
                   Path('/app/share/qelectrotech/examples')])
    for raiz in raizes:
        candidato = raiz / nome
        if candidato.is_file():
            return candidato
    return None


REFERENCIA = _exemplo()

from PySide6 import QtCore, QtGui, QtWidgets, QtTest  # noqa: E402


class _ParamFalso:
    def GetString(self, *_a, **_k):
        return ''

    def SetString(self, *_a, **_k):
        return None


def _instalar_falsos() -> QtWidgets.QMainWindow:
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    janela = QtWidgets.QMainWindow()
    janela.setCentralWidget(QtWidgets.QMdiArea())
    janela.resize(1200, 800)
    janela.show()

    falso_gui = types.ModuleType('FreeCADGui')
    falso_gui.getMainWindow = lambda: janela
    sys.modules['FreeCADGui'] = falso_gui

    if 'FreeCAD' not in sys.modules:
        falso_app = types.ModuleType('FreeCAD')
        falso_app.ParamGet = lambda *_a, **_k: _ParamFalso()
        sys.modules['FreeCAD'] = falso_app
    return janela


def _evento(tipo, pos, botoes, botao):
    return QtGui.QMouseEvent(tipo, QtCore.QPointF(pos), QtCore.QPointF(pos),
                             botao, botoes, QtCore.Qt.NoModifier)


def _arrastar(view, de, para, passos=8):
    """Arraste com eventos de mouse reais (QTest), no mesmo caminho do usuário.

    Enviar QMouseEvent direto ao viewport não funciona nesta combinação
    Qt6/FreeCAD: o QGraphicsView depende do estado montado pelo QTest.
    """
    vp = view.viewport()
    QtTest.QTest.mousePress(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, de)
    QtWidgets.QApplication.processEvents()
    for i in range(1, passos + 1):
        atual = QtCore.QPoint(de.x() + (para.x() - de.x()) * i // passos,
                              de.y() + (para.y() - de.y()) * i // passos)
        QtTest.QTest.mouseMove(vp, atual, 10)
        QtWidgets.QApplication.processEvents()
    QtTest.QTest.mouseRelease(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, para)
    QtWidgets.QApplication.processEvents()


EVIDENCIAS = Path(__file__).resolve().parent / 'evidencias'


def _capturar(painel, nome):
    EVIDENCIAS.mkdir(exist_ok=True)
    caminho = EVIDENCIAS / nome
    imagem = painel.grab()
    imagem.save(str(caminho))
    log('   [evidencia]', caminho)


def main() -> int:
    log('[1] inicio')
    if REFERENCIA is None or not REFERENCIA.is_file():
        log('IGNORADO: industrial.qet nao encontrado')
        return 0
    _instalar_falsos()
    log('[2] falsos instalados')
    from freeeletrotech import freecad_gui
    log('[3] modulo carregado de', freecad_gui.__file__)

    freecad_gui.show_viewer(ask_for_file=False)
    QtWidgets.QApplication.processEvents()
    painel = getattr(freecad_gui, '_active_panel', None)
    log('[4] painel:', type(painel).__name__ if painel else None)
    if painel is None:
        return 1

    painel.open_file(REFERENCIA)
    QtWidgets.QApplication.processEvents()
    log('[5a] biblioteca ao abrir:', painel.lista_biblioteca.count(),
        '| categorias:', painel.combo_categoria.count())
    folha = 8
    painel.select_sheet(folha)
    QtWidgets.QApplication.processEvents()
    sincronizado = painel.page_box.currentIndex() == folha
    log('[5b] combo de folhas sincronizado:', sincronizado)
    log('[5] folha', folha, 'aberta; componentes:', len(painel.hitboxes))

    alvo = None
    for comp in painel.project.project.sheets[folha].components:
        if painel.editor.component_has_wires(folha, comp.index):
            alvo = comp
            break
    if alvo is None:
        log('sem componente conectado')
        return 1
    painel.select_component(alvo.index)
    QtWidgets.QApplication.processEvents()

    caixa = painel.hitboxes[alvo.index]
    _capturar(painel, '01_antes_do_arraste.png')
    log('[6] alvo', alvo.index, 'pos', (alvo.x, alvo.y), 'item pos', caixa.pos(),
        'flags movivel:', bool(caixa.flags() & QtWidgets.QGraphicsItem.ItemIsMovable))
    antes = (alvo.x, alvo.y)
    centro = painel.view.mapFromScene(QtCore.QPointF(caixa.pos().x(), caixa.pos().y()))
    destino = QtCore.QPoint(centro.x() + 40, centro.y() + 30)
    log('[7] arrastando de', centro, 'para', destino)
    _arrastar(painel.view, centro, destino)

    _capturar(painel, '02_depois_do_arraste.png')
    depois = painel.editor.component_position(folha, alvo.index)
    log('[8] posicao no modelo:', antes, '->', depois)
    moveu = abs(depois[0] - antes[0]) > 0.5 or abs(depois[1] - antes[1]) > 0.5
    log('ARRASTE:', 'OK' if moveu else 'FALHOU')
    if not moveu:
        return 2

    _capturar(painel, '03_apos_arraste.png')
    painel.undo()
    QtWidgets.QApplication.processEvents()
    voltou = painel.editor.component_position(folha, alvo.index)
    log('desfazer:', 'OK' if abs(voltou[0] - antes[0]) < 1e-6 else 'FALHOU', voltou)
    _capturar(painel, '04_apos_desfazer.png')
    painel.redo()
    QtWidgets.QApplication.processEvents()
    refeito = painel.editor.component_position(folha, alvo.index)
    log('refazer:', 'OK' if abs(refeito[0] - depois[0]) < 1e-6 else 'FALHOU', refeito)

    _capturar(painel, '05_apos_refazer.png')

    # ---------- biblioteca e inserção pela interface ----------
    painel.pesquisar_biblioteca('moteur')
    total_bib = painel.lista_biblioteca.count()
    log('[9] símbolos encontrados na busca:', total_bib)
    if total_bib:
        painel.lista_biblioteca.setCurrentRow(0)
        painel.preparar_insercao()
        antes_comp = len(painel.editor.project.sheets[folha].components)
        alvo_cena = painel.view.mapFromScene(QtCore.QPointF(200, 300))
        QtTest.QTest.mouseClick(painel.view.viewport(), QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, alvo_cena)
        QtWidgets.QApplication.processEvents()
        depois_comp = len(painel.editor.project.sheets[folha].components)
        log('[10] inserção: componentes', antes_comp, '->', depois_comp,
            '| pendente:', painel.simbolo_pendente)
        _capturar(painel, '06_apos_inserir.png')

    # ---------- condutor entre dois terminais ----------
    painel.alternar_modo_fio(True)
    folha_obj = painel.editor.project.sheets[folha]
    comps = [c for c in folha_obj.components if c.terminals]
    _capturar(painel, '08_modo_condutor.png')
    log('[11a] marcadores de terminal:', len(getattr(painel, '_marcadores', [])))
    origem_demo = None
    for componente in painel.editor.project.sheets[folha].components:
        if componente.terminals:
            origem_demo = componente.terminals[0].id
            break
    painel.terminal_origem = origem_demo
    painel.atualizar_previa_fio(QtCore.QPointF(300, 300))
    log('[11b] prévia elástica do fio ativa:', painel._previa_fio is not None)
    painel.terminal_origem = None
    painel.limpar_previa_fio()
    if len(comps) >= 2:
        def corpo(c):
            # clique no CORPO do símbolo (não no terminal): deve encaixar no terminal
            return painel.view.mapFromScene(QtCore.QPointF(c.x, c.y))
        QtTest.QTest.mouseClick(painel.view.viewport(), QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, corpo(comps[0]))
        QtTest.QTest.mouseClick(painel.view.viewport(), QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, corpo(comps[1]))
        QtWidgets.QApplication.processEvents()
        depois_fios = len(painel.editor.project.sheets[folha].conductors)
        log('[11] condutores no modelo:', depois_fios)
        _capturar(painel, '07_condutor.png')
    painel.alternar_modo_fio(False)

    # ---------- copiar e colar ----------
    if painel.hitboxes:
        indice_qualquer = sorted(painel.hitboxes)[0]
        painel.select_component(indice_qualquer)
        antes_colar = len(painel.editor.project.sheets[folha].components)
        painel.copiar_selecionado()
        painel.colar_componente()
        QtWidgets.QApplication.processEvents()
        depois_colar = len(painel.editor.project.sheets[folha].components)
        log('[12] copiar/colar:', antes_colar, '->', depois_colar)
        _capturar(painel, '09_apos_colar.png')

    # ---------- derivação (T) pela ferramenta Condutor ----------
    pagina_der = painel.editor.project.sheets[folha]
    if pagina_der.conductors:
        pontos_der = painel.editor.conductor_points(folha, 0)
        meio_der = pontos_der[len(pontos_der) // 2]
        candidato = None
        for comp in pagina_der.components:
            if comp.terminals:
                candidato = comp.terminals[0].id
                break
        painel.alternar_modo_fio(True)
        painel.terminal_origem = candidato
        antes_der = len(pagina_der.conductors)
        painel.clicar_terminal(QtCore.QPointF(meio_der[0], meio_der[1]))
        QtWidgets.QApplication.processEvents()
        depois_der = len(painel.editor.project.sheets[folha].conductors)
        painel.alternar_modo_fio(False)
        log('[27] derivação:', antes_der, '->', depois_der,
            '| componentes:', len(painel.editor.project.sheets[folha].components))
        _capturar(painel, '16_derivacao.png')

    # ---------- selecionar e excluir condutor pela interface ----------
    pagina = painel.editor.project.sheets[folha]
    if pagina.conductors:
        pontos = painel.editor.conductor_points(folha, 0)
        meio = pontos[len(pontos) // 2]
        alvo_fio = painel.view.mapFromScene(QtCore.QPointF(meio[0], meio[1]))
        antes_fios = len(pagina.conductors)
        QtTest.QTest.mouseClick(painel.view.viewport(), QtCore.Qt.LeftButton,
                                QtCore.Qt.NoModifier, alvo_fio)
        QtWidgets.QApplication.processEvents()
        log('[15] condutor selecionado:', painel.selected_wire)
        if painel.selected_wire is not None:
            painel.excluir_condutor_selecionado()
            QtWidgets.QApplication.processEvents()
            depois_fios = len(painel.editor.project.sheets[folha].conductors)
            log('[16] condutor excluído:', antes_fios, '->', depois_fios)
            painel.editor.undo()
            painel._refresh()
            QtWidgets.QApplication.processEvents()
            log('[17] desfazer exclusão:', len(painel.editor.project.sheets[folha].conductors))
        _capturar(painel, '11_condutor_selecionado.png')

    # ---------- seleção múltipla, alinhar e distribuir ----------
    indices = sorted(painel.hitboxes)[:3]
    if len(indices) >= 2:
        painel.select_component(indices[0])
        painel.select_component(indices[1], aditivo=True)
        log('[20] seleção múltipla:', sorted(painel.selected_indices))
        dois = indices[:2]
        y_antes = [painel.editor.component_info(folha, i)['y'] for i in dois]
        painel.alinhar_selecao('topo')
        y_depois = [painel.editor.component_info(folha, i)['y'] for i in dois]
        log('[21] alinhar topo:', y_antes, '->', y_depois)
        if len(indices) >= 3:
            painel.select_component(indices[2], aditivo=True)
            painel.distribuir_selecao('horizontal')
            xs = sorted(painel.editor.component_info(folha, i)['x'] for i in indices)
            log('[22] distribuir:', xs)
        painel.select_component(indices[0])
        painel.select_component(indices[1], aditivo=True)
        antes_x = painel.editor.component_info(folha, indices[0])['x']
        painel.mover_grupo(20, 0)
        depois_x = painel.editor.component_info(folha, indices[0])['x']
        log('[23] mover grupo:', antes_x, '->', depois_x)
        _capturar(painel, '13_selecao_multipla.png')

    # ---------- painel de propriedades ----------
    painel.select_component(sorted(painel.hitboxes)[0])
    QtWidgets.QApplication.processEvents()
    info_antes = painel.editor.component_info(folha, painel.selected_index)
    log('[18] propriedades carregadas:', info_antes['simbolo'],
        '| ident:', repr(info_antes['identificacao']), '| x,y:',
        (info_antes['x'], info_antes['y']))
    painel.campo_ident.setText('-K9')
    alvo_x = round(info_antes['x'] + 30, 1)
    painel.campo_pos_x.setValue(alvo_x)
    painel.combo_rotacao.setCurrentIndex((info_antes['orientacao'] + 1) % 4)
    painel.aplicar_propriedades()
    QtWidgets.QApplication.processEvents()
    info_depois = painel.editor.component_info(folha, painel.selected_index)
    log('[19] propriedades aplicadas:', repr(info_depois['identificacao']),
        '| x:', info_depois['x'], '| orientação:', info_depois['orientacao'])
    _capturar(painel, '12_propriedades.png')

    # ---------- arrastar símbolo da biblioteca (drop) ----------
    simbolo_teste = painel._biblioteca().pesquisar('disjuntor', limite=1)
    if simbolo_teste:
        antes_drop = len(painel.editor.project.sheets[folha].components)
        painel.inserir_simbolo_em(simbolo_teste[0].caminho, QtCore.QPointF(500, 400))
        QtWidgets.QApplication.processEvents()
        depois_drop = len(painel.editor.project.sheets[folha].components)
        log('[26] drop de símbolo:', antes_drop, '->', depois_drop,
            '| recentes:', len(painel._recentes))
        _capturar(painel, '15_drop_simbolo.png')

    # ---------- R gira o símbolo antes de inserir / duplicar folha ----------
    painel.lista_biblioteca.setCurrentRow(0)
    painel.preparar_insercao()
    antes_rot = painel.orientacao_pendente
    from PySide6 import QtGui as _QtGui, QtCore as _QtCore
    painel.girar_simbolo_pendente()
    painel.girar_simbolo_pendente()
    log('[31] rotação do símbolo pendente:', antes_rot, '->', painel.orientacao_pendente)
    alvo2 = painel.view.mapFromScene(_QtCore.QPointF(650, 450))
    QtTest.QTest.mouseClick(painel.view.viewport(), _QtCore.Qt.LeftButton,
                            _QtCore.Qt.NoModifier, alvo2)
    QtWidgets.QApplication.processEvents()
    novo_idx = len(painel.editor.project.sheets[folha].components) - 1
    info_novo = painel.editor.component_info(folha, novo_idx)
    log('[32] símbolo inserido com orientação:', info_novo['orientacao'],
        '| nome:', info_novo['simbolo'])
    folhas_antes = painel.page_box.count()
    painel.duplicar_folha()
    QtWidgets.QApplication.processEvents()
    folhas_depois = painel.page_box.count()
    orientacao_inserida = info_novo['orientacao']
    log('[33] duplicar folha:', folhas_antes, '->', folhas_depois,
        '| folhas no modelo:', len(painel.editor.project.sheets))

    # ---------- referências cruzadas pela interface ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    dois_comp = sorted(painel.hitboxes)[:2]
    painel.select_component(dois_comp[0])
    painel.select_component(dois_comp[1], aditivo=True)
    xref_antes = len(painel.editor.links_of(folha, dois_comp[0]))
    painel.vincular_selecionados()
    QtWidgets.QApplication.processEvents()
    vinculos = painel.editor.links_of(folha, dois_comp[0])
    log('[34] referência cruzada:', xref_antes, '->', len(vinculos), 'vínculo(s)')
    painel.select_component(dois_comp[0])
    painel.desvincular_selecionado()
    QtWidgets.QApplication.processEvents()
    xref_depois = len(painel.editor.links_of(folha, dois_comp[0]))
    log('[35] após desvincular:', xref_depois)

    # ---------- fundo de folha (DXF) ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    from freeeletrotech.dxf_reader import ler_dxf
    import tempfile as _tmp3
    from pathlib import Path as _P3
    dxf_fundo = _P3(_tmp3.gettempdir()) / 'fundo_teste.dxf'
    if dxf_fundo.exists():
        dxf_fundo.unlink()
    from freeeletrotech.dxf import exportar_dxf as _exportar_dxf
    _exportar_dxf(painel.project, dxf_fundo, indices=[painel.page_box.currentIndex()])
    tracos = ler_dxf(dxf_fundo)
    quantos_fundo = painel.editor.set_background(painel.page_box.currentIndex(), tracos)
    painel._refresh()
    QtWidgets.QApplication.processEvents()
    svg_fundo = painel.project.render_sheet(painel.page_box.currentIndex(),
                                            grade=False).svg
    log('[61] fundo:', quantos_fundo, 'traço(s) | no SVG:', svg_fundo.count('#9ca3af'))
    fundo_ok = quantos_fundo > 10 and svg_fundo.count('#9ca3af') == quantos_fundo
    painel.editor.clear_background(painel.page_box.currentIndex())
    painel._refresh()

    # ---------- fundo por imagem (planta) ----------
    from freeeletrotech.symbols import SimboloNovo, TerminalSimbolo
    from PySide6 import QtGui as _QtGui
    imagem = _QtGui.QImage(200, 100, _QtGui.QImage.Format_RGB32)
    imagem.fill(_QtGui.QColor('white'))
    from PySide6 import QtCore as _QC
    _buffer = _QC.QBuffer()
    _buffer.open(_QC.QIODevice.WriteOnly)
    imagem.save(_buffer, 'PNG')
    dados_png = bytes(_buffer.data())
    info_fundo = painel.editor.set_background_image(
        painel.page_box.currentIndex(), dados_png, 'png', 600, 300)
    painel._refresh()
    QtWidgets.QApplication.processEvents()
    svg_img = painel.project.render_sheet(painel.page_box.currentIndex(),
                                         grade=False).svg
    log('[62] fundo imagem:', info_fundo['formato'],
        '| no SVG:', svg_img.count('data:image/png;base64'))
    imagem_ok = info_fundo['dados'] == dados_png and 'data:image/png;base64' in svg_img
    painel.editor.clear_background(painel.page_box.currentIndex())
    painel._refresh()

    # ---------- lista de componentes, fonte e cabos ----------
    painel.page_box.setCurrentIndex(folha)
    painel._refresh()
    QtWidgets.QApplication.processEvents()
    total_comp = painel.tabela_componentes.rowCount()
    identificacao = (painel.tabela_componentes.item(0, 1).text()
                     if total_comp and painel.tabela_componentes.item(0, 1) else '')
    painel.filtro_componentes.setText(identificacao)
    QtWidgets.QApplication.processEvents()
    comp_filtrados = painel.tabela_componentes.rowCount()
    painel.filtro_componentes.setText('')
    QtWidgets.QApplication.processEvents()
    log('[58] lista de componentes:', total_comp, '| filtro', repr(identificacao),
        '→', comp_filtrados)
    comp_ok = total_comp >= 1 and (not identificacao or comp_filtrados >= 1)
    if total_comp:
        painel.ir_para_componente(0)
        QtWidgets.QApplication.processEvents()
        comp_ok = comp_ok and painel.selected_index is not None
    # fonte do texto
    if painel.selected_index is not None and painel.lista_textos.count():
        painel.lista_textos.setCurrentRow(0)
        painel.campo_fonte.setValue(9)
        painel.aplicar_tamanho_fonte()
        QtWidgets.QApplication.processEvents()
        tamanho = painel.editor.text_size(folha, painel.selected_index, 0)
        log('[59] fonte do texto:', tamanho)
        comp_ok = comp_ok and abs(tamanho - 9) < 0.01
    # cabos em sequência
    if painel.editor.project.sheets[folha].conductors:
        painel.editor.set_conductor_cable(folha, 0, 'ZZ')
        renomeados = painel.editor.renumber_cables()
        log('[60] renumerar cabos:', renomeados, '→',
            [c['cabo'] for c in painel.editor.cable_summary()][:3])
        comp_ok = comp_ok and renomeados >= 1

    # ---------- lista de condutores com filtro ----------
    painel.page_box.setCurrentIndex(folha)
    painel._refresh()
    QtWidgets.QApplication.processEvents()
    total_linhas = painel.tabela_fios.rowCount()
    valor_filtro = (painel.tabela_fios.item(0, 1).text()
                    if total_linhas and painel.tabela_fios.item(0, 1) else '')
    painel.filtro_fios.setText(valor_filtro)
    QtWidgets.QApplication.processEvents()
    filtradas = painel.tabela_fios.rowCount()
    painel.filtro_fios.setText('')
    QtWidgets.QApplication.processEvents()
    log('[56] lista de condutores:', total_linhas, 'fio(s) | filtro', repr(valor_filtro),
        '→', filtradas)
    lista_ok = total_linhas >= 1 and (not valor_filtro or filtradas >= 1)
    if total_linhas:
        painel.ir_para_condutor(0)
        QtWidgets.QApplication.processEvents()
        lista_ok = lista_ok and painel.selected_wire is not None
        log('[57] ir para condutor:', painel.selected_wire, '| folha:',
            painel.page_box.currentIndex())

    # ---------- favoritos ----------
    painel.pesquisar_biblioteca('disjuntor')
    QtWidgets.QApplication.processEvents()
    if painel.lista_biblioteca.count():
        painel.lista_biblioteca.setCurrentRow(0)
        QtWidgets.QApplication.processEvents()
        caminho_fav = Path(painel.lista_biblioteca.item(0).data(_QtCore.Qt.UserRole))
        antes_fav = str(caminho_fav) in painel._favoritos()
        painel.alternar_favorito()
        QtWidgets.QApplication.processEvents()
        depois_fav = str(caminho_fav) in painel._favoritos()
        rotulo = painel.botao_favorito.text()
        log('[55] favorito:', antes_fav, '→', depois_fav, '| botão:', repr(rotulo))
        favorito_ok = depois_fav != antes_fav and '★' in rotulo
        painel.alternar_favorito()   # desfaz
        QtWidgets.QApplication.processEvents()
    else:
        favorito_ok = False

    # ---------- mover folha (fólios) ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    total_folhas = painel.page_box.count()
    if total_folhas >= 2:
        titulos_antes = [painel.editor.project.sheets[i].title for i in range(total_folhas)]
        painel.mover_folha(-1)
        QtWidgets.QApplication.processEvents()
        titulos_depois = [painel.editor.project.sheets[i].title for i in range(total_folhas)]
        ordens = [f.order for f in painel.editor.project.sheets]
        log('[54] mover folha:', titulos_antes[:2], '→', titulos_depois[:2], '| ordens:', ordens)
        folhas_ok = (titulos_antes != titulos_depois
                     and ordens == [str(i + 1) for i in range(total_folhas)])
        painel.editor.undo()
        painel._refresh()
        QtWidgets.QApplication.processEvents()
    else:
        folhas_ok = True

    # ---------- exportar DXF ----------
    from freeeletrotech.dxf import exportar_dxf
    import tempfile as _tmp2
    from pathlib import Path as _P2
    destino_dxf = _P2(_tmp2.gettempdir()) / 'saida_teste.dxf'
    if destino_dxf.exists():
        destino_dxf.unlink()
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    _, entidades_dxf = exportar_dxf(painel.project, destino_dxf,
                                    indices=[painel.page_box.currentIndex()])
    texto_dxf = destino_dxf.read_text(encoding='latin-1')
    log('[53] DXF:', entidades_dxf, 'entidade(s) |', destino_dxf.stat().st_size, 'bytes')
    dxf_ok = (entidades_dxf > 10 and 'ENTITIES' in texto_dxf
              and texto_dxf.rstrip().endswith('EOF'))

    # ---------- comparar versões ----------
    from freeeletrotech.diff import comparar
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    versao_antes = painel.editor.data
    if painel.editor.project.sheets[folha].components:
        painel.editor.move_component(folha, 0, 600, 620)
    versao_depois = painel.editor.data
    diferenca = comparar(versao_antes, versao_depois)
    log('[52] comparar versões:', len(diferenca.mudancas), 'mudança(s) |',
        diferenca.texto().splitlines()[:1])
    diff_ok = (not diferenca.vazio()) if versao_antes != versao_depois else True

    # ---------- fórmula de numeração e Minha coleção ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    if painel.editor.project.sheets[folha].conductors:
        for indice in range(len(painel.editor.project.sheets[folha].conductors)):
            painel.editor.set_conductor_number(folha, indice, '')
        painel.editor.set_conductor_cable(folha, 0, 'W9')
        quantos = painel.editor.number_conductors(folha, formula='{cabo}-{seq:02}')
        primeiro = painel.editor.conductor_number(folha, 0)
        log('[50] fórmula:', quantos, 'fio(s) | exemplo:', repr(primeiro))
        formula_ok = primeiro.startswith('W9-01')
    else:
        formula_ok = False
    # "Minha coleção" aparece na lista de categorias quando há símbolos do usuário
    usuario = Path.home() / '.local/share/qelectrotech/elements'
    if usuario.is_dir() and any(usuario.rglob('*.elmt')):
        painel.popular_categorias()
        indice_usuario = painel.combo_categoria.findData('__usuario__')
        painel.combo_categoria.setCurrentIndex(indice_usuario)
        QtWidgets.QApplication.processEvents()
        nomes = [painel.lista_biblioteca.item(i).data(_QtCore.Qt.UserRole)
                 for i in range(painel.lista_biblioteca.count())]
        log('[51] Minha coleção:', len(nomes), 'símbolo(s) |',
            [Path(n).name for n in nomes[:3]])
        formula_ok = formula_ok and len(nomes) >= 1
        painel.combo_categoria.setCurrentIndex(0)
        QtWidgets.QApplication.processEvents()

    # ---------- prancha do TechDraw ----------
    from freeeletrotech import printsheet
    if printsheet.disponivel():
        import tempfile as _tmp
        from pathlib import Path as _P
        destino_prancha = _P(_tmp.gettempdir()) / 'prancha_teste.FCStd'
        if destino_prancha.exists():
            destino_prancha.unlink()
        printsheet.montar(painel.project, [painel.page_box.currentIndex()],
                          escala=0.5, caminho=destino_prancha)
        import FreeCAD as _FC
        _doc = _FC.openDocument(str(destino_prancha))
        paginas = [o for o in _doc.Objects if o.TypeId == 'TechDraw::DrawPage']
        desenhos = [o for o in _doc.Objects if o.TypeId == 'TechDraw::DrawViewSymbol']
        log('[49] prancha:', len(paginas), 'página(s),', len(desenhos), 'desenho(s)',
            '| escala:', desenhos[0].Scale if desenhos else None)
        prancha_ok = len(paginas) == 1 and len(desenhos) == 1
        _FC.closeDocument(_doc.Name)
    else:
        log('[49] prancha: TechDraw indisponível')
        prancha_ok = True

    # ---------- renumerar por tipo ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    if painel.editor.project.sheets[folha].components:
        antes_txt = [painel.editor._identificacao(folha, i)
                     for i in range(len(painel.editor.project.sheets[folha].components))]
        renumerados = painel.editor.renumber_components(folha)
        depois_txt = [painel.editor._identificacao(folha, i)
                      for i in range(len(painel.editor.project.sheets[folha].components))]
        log('[48] renumerar:', renumerados, 'mudança(s) | exemplo:',
            antes_txt[:2], '→', depois_txt[:2])
        renumerar_ok = len(set(depois_txt)) == len(depois_txt)
        renumerar_ok = renumerar_ok and painel.editor.renumber_components(folha) == 0
    else:
        renumerar_ok = False

    # ---------- cabos ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    if painel.editor.project.sheets[folha].conductors:
        painel.editor.set_conductor_cable(folha, 0, 'W-TESTE')
        painel.editor.set_conductor_section(folha, 0, '2.5')
        cabos = painel.editor.cable_summary()
        cabo_teste = next((c for c in cabos if c['cabo'] == 'W-TESTE'), None)
        log('[46] cabo W-TESTE:', cabo_teste['fios'] if cabo_teste else 0, 'fio(s)',
            '| seções:', cabo_teste['secoes'] if cabo_teste else [])
        cabo_ok = bool(cabo_teste) and cabo_teste['secoes'] == ['2.5']
        # aplica pela interface
        painel.selected_wire = 0
        painel.campo_cabo.setText('W-UI')
        painel.aplicar_cabo()
        painel.campo_secao.setText('4')
        painel.aplicar_secao()
        QtWidgets.QApplication.processEvents()
        cabo_ok = cabo_ok and painel.editor.conductor_cable(folha, 0) == 'W-UI' \
            and painel.editor.conductor_section(folha, 0) == '4'
        log('[47] cabo pela interface:', painel.editor.conductor_cable(folha, 0),
            '| seção:', painel.editor.conductor_section(folha, 0))
    else:
        cabo_ok = False

    # ---------- abrir .qet arrastando ----------
    import shutil as _shutil2
    import tempfile as _tempfile
    from pathlib import Path as _Path
    destino_qet = _Path(_tempfile.gettempdir()) / 'teste_arraste.qet'
    _shutil2.copy('/home/sergio/Downloads/FreeEletroTech_COMPATIVEL.qet', destino_qet)
    painel.abrir_qet(destino_qet)
    QtWidgets.QApplication.processEvents()
    log('[45] .qet arrastado:', painel.file_label.text()[:40], '| folhas:',
        painel.page_box.count(), '| componentes:', len(painel.editor.project.sheets[0].components))
    arraste_ok = (painel.page_box.count() == 2
                  and len(painel.editor.project.sheets[0].components) == 2)
    folha = painel.page_box.currentIndex()   # o projeto aberto tem outras folhas

    # ---------- desfazer/refazer com rótulo ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    painel.editor.add_component(folha, painel.lista_biblioteca.item(0).data(
        _QtCore.Qt.UserRole), 950, 500)
    painel._refresh()
    QtWidgets.QApplication.processEvents()
    texto_desfazer = painel.undo_button.text()
    log('[43] botão desfazer:', repr(texto_desfazer),
        '| rótulo do editor:', repr(painel.editor.undo_label))
    painel.undo()
    QtWidgets.QApplication.processEvents()
    texto_refazer = painel.redo_button.text()
    log('[44] botão refazer:', repr(texto_refazer))
    rotulo_ok = ('Inserir símbolo' in texto_desfazer
                 and 'Inserir símbolo' in texto_refazer)
    painel.redo()
    QtWidgets.QApplication.processEvents()

    # ---------- salvar sobre o próprio arquivo ----------
    import tempfile
    from pathlib import Path as _Path
    import shutil as _shutil
    copia_salvar = _Path(tempfile.gettempdir()) / 'teste_salvar_sobre.qet'
    _shutil.copy(painel.editor.source if painel.editor.source else
                 '/home/sergio/Downloads/FreeEletroTech_COMPATIVEL.qet', copia_salvar)
    painel.editor.source = copia_salvar
    painel.editor.path = copia_salvar
    painel.editor.add_component(0, painel.lista_biblioteca.item(0).data(
        _QtCore.Qt.UserRole), 500, 500)
    salvo = painel.editor.save()
    backup = _Path(str(salvo) + '.bak')
    log('[42] salvar sobre o arquivo:', salvo.name, '| .bak:', backup.is_file())
    salvar_ok = backup.is_file() and salvo.exists()

    # ---------- grade configurável e snap a terminais ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    painel.combo_grade.setCurrentIndex(0)          # 1 mm
    QtWidgets.QApplication.processEvents()
    grade1 = painel.grade_mm
    alvo_grade = painel._snap(_QtCore.QPointF(37.4, 52.6))
    painel.combo_grade.setCurrentIndex(3)          # 10 mm
    QtWidgets.QApplication.processEvents()
    painel.caixa_snap.setChecked(False)
    QtWidgets.QApplication.processEvents()
    alvo_grade10 = painel._snap(_QtCore.QPointF(37.4, 52.6))
    log('[40] grade:', grade1, '→', painel.grade_mm, '| snap terminais:',
        painel.snap_terminais, '| pontos:', alvo_grade, alvo_grade10)
    grade_ok = (grade1 == 1.0 and painel.grade_mm == 10.0
                and alvo_grade == (37.0, 53.0) and alvo_grade10 == (40.0, 50.0))
    # com snap ligado, ponto perto de um terminal cai no terminal
    painel.caixa_snap.setChecked(True)
    QtWidgets.QApplication.processEvents()
    from freeeletrotech.project import terminal_world
    folha_atual = painel.editor.project.sheets[folha]
    terminal = folha_atual.components[0].terminals[0]
    tx, ty = terminal_world(folha_atual.components[0], terminal)
    perto = painel._snap(_QtCore.QPointF(tx + 1.0, ty - 1.0))
    log('[41] snap no terminal:', (round(tx, 1), round(ty, 1)), '→', perto)
    grade_ok = grade_ok and perto == (tx, ty)

    # ---------- variantes de símbolo ----------
    painel.page_box.setCurrentIndex(folha)
    painel.pesquisar_biblioteca('lampada')
    QtWidgets.QApplication.processEvents()
    if painel.lista_biblioteca.count():
        painel.lista_biblioteca.setCurrentRow(0)
        QtWidgets.QApplication.processEvents()
        rotulos = [painel.combo_variante.itemText(i)
                   for i in range(painel.combo_variante.count())]
        log('[38] variantes da lâmpada:', rotulos)
        variante_ok = painel.combo_variante.count() >= 2
        if variante_ok and painel.combo_variante.count() > 1:
            painel.combo_variante.setCurrentIndex(1)
            QtWidgets.QApplication.processEvents()
            escolhido = Path(painel.simbolo_pendente).name if painel.simbolo_pendente else None
            log('[39] variante escolhida:', escolhido,
                '| esperado:', Path(painel.combo_variante.currentData()).name)
            variante_ok = escolhido == Path(painel.combo_variante.currentData()).name
    else:
        variante_ok = False

    # ---------- numeração de condutores ----------
    painel.page_box.setCurrentIndex(folha)
    QtWidgets.QApplication.processEvents()
    quantidade = len(painel.editor.project.sheets[folha].conductors)
    numerados = painel.editor.number_conductors(folha)
    QtWidgets.QApplication.processEvents()
    numeros = [c.label for c in painel.editor.project.sheets[folha].conductors]
    log('[36] numerar fios:', quantidade, 'condutor(es) →', numerados,
        'numerado(s) | números:', numeros[:4])
    if painel.editor.project.sheets[folha].conductors:
        painel.editor.set_conductor_number(folha, 0, 'L1')
        QtWidgets.QApplication.processEvents()
        log('[37] número do fio 1:', painel.editor.conductor_number(folha, 0))
    num_ok = all(n for n in numeros) and painel.editor.conductor_number(folha, 0) == 'L1'

    # ---------- carimbo editável ----------
    painel.campo_empresa.setText('FreeEletroTech')
    painel.campo_cliente.setText('Bela Dora')
    painel.campo_responsavel.setText('Sergio')
    painel.campo_escala.setText('1:50')
    painel.aplicar_carimbo()
    QtWidgets.QApplication.processEvents()
    props = painel.editor.properties()
    log('[28] carimbo:', props.get('uhry-empresa'), '|', props.get('uhry-cliente'),
        '|', props.get('uhry-responsavel'), '|', props.get('uhry-escala'))

    # ---------- alças de texto ----------
    painel.page_box.setCurrentIndex(folha)   # volta para a folha de trabalho
    QtWidgets.QApplication.processEvents()
    painel.select_component(sorted(painel.hitboxes)[0])
    QtWidgets.QApplication.processEvents()
    alças = len(getattr(painel, '_alcas', []))
    log('[29] alças de texto do componente:', alças)
    texto_movido = False
    if alças:
        alca = painel._alcas[0]
        centro = alca.rect().center()
        antes_txt = painel.editor.text_geometry(folha, painel.selected_index)[0]
        painel.iniciar_arraste_texto(centro)
        painel.concluir_arraste_texto(QtCore.QPointF(centro.x() + 30, centro.y() + 20))
        QtWidgets.QApplication.processEvents()
        depois_txt = painel.editor.text_geometry(folha, painel.selected_index)[0]
        texto_movido = (abs(depois_txt['x'] - antes_txt['x']) > 1e-6
                        or abs(depois_txt['y'] - antes_txt['y']) > 1e-6)
        log('[30] texto movido:', antes_txt['x'], antes_txt['y'], '->',
            depois_txt['x'], depois_txt['y'])
    _capturar(painel, '17_texto_e_carimbo.png')

    # ---------- verificação elétrica ----------
    painel.verificar_projeto()
    QtWidgets.QApplication.processEvents()
    total_problemas = painel.lista_problemas.count()
    log('[24] verificação:', total_problemas, 'item(ns) |', painel.rotulo_verificacao.text())
    navegou = False
    if total_problemas:
        item = painel.lista_problemas.item(0)
        painel.ir_para_problema(item)
        QtWidgets.QApplication.processEvents()
        navegou = painel.selected_index is not None or painel.selected_wire is not None
        log('[25] navegou até o problema:', navegou, '| folha', painel.page_box.currentIndex())
    _capturar(painel, '14_verificacao.png')

    # ---------- projeto novo pela interface ----------
    from freeeletrotech.editor import EditableProject as _EP
    painel._novo_editor(_EP.novo_projeto('Demo Interface', 'Comando'))
    QtWidgets.QApplication.processEvents()
    log('[13] projeto novo: folhas no combo', painel.page_box.count(),
        '| titulo:', painel.project.project.sheets[0].title)
    painel.editor.add_sheet('Potência')
    painel.project = __import__('freeeletrotech.schematic', fromlist=['ProjectPreviewer']).ProjectPreviewer(painel.editor.data)
    painel.page_box.addItem('02 — Potência')
    painel.page_box.setCurrentIndex(1)
    QtWidgets.QApplication.processEvents()
    log('[14] folhas depois de criar:', len(painel.project.project.sheets))
    # projeto novo precisa poder ser salvo (sem caminho ainda)
    from pathlib import Path as _P
    destino_teste = _P('/tmp/projeto_novo_teste.qet')
    if destino_teste.exists(): destino_teste.unlink()
    try:
        painel.editor.add_component(0, painel._biblioteca().pesquisar('disjuntor', limite=1)[0].caminho, 100, 100)
        saida = painel.editor.save_copy(destino_teste)
        log('[14b] projeto novo salvo:', saida.name, saida.stat().st_size, 'bytes')
    except Exception as exc:
        log('[14b] FALHA ao salvar projeto novo:', exc)
    _capturar(painel, '10_projeto_novo.png')
    from freeeletrotech.project import parse_project
    auditoria = parse_project(painel.editor.data).audit()
    log('conexoes validas apos arraste:', auditoria['conexoes_locais_validas'],
        '| problemas:', auditoria['problemas_por_tipo'])
    inseriu = 'depois_comp' in dir() and depois_comp > antes_comp
    colou = 'depois_colar' in dir() and depois_colar > antes_colar
    projeto_novo = painel.page_box.count() >= 2 and destino_teste.exists()
    fio_editado = painel.selected_wire is not None or 'depois_fios' in dir()
    drop_ok = 'depois_drop' in dir() and depois_drop > antes_drop
    derivacao_ok = 'depois_der' in dir() and depois_der > antes_der
    rotacao_ok = orientacao_inserida == 2 and folhas_depois == folhas_antes + 1
    xref_ok = len(vinculos) == xref_antes + 1 and xref_depois == 0
    carimbo_ok = (props.get('uhry-empresa') == 'FreeEletroTech'
                  and props.get('uhry-escala') == '1:50')
    textos_ok = alças > 0 and texto_movido
    verificacao_ok = total_problemas > 0 and navegou
    multi_ok = ('depois_x' in dir() and abs(depois_x - antes_x - 20) < 1e-6
                and len(set(y_depois)) == 1)
    propriedades_ok = (info_depois['identificacao'] == '-K9'
                       and abs(info_depois['x'] - alvo_x) < 0.05
                       and info_depois['orientacao'] == (info_antes['orientacao'] + 1) % 4)
    ok = (moveu and sincronizado and inseriu and colou and projeto_novo and propriedades_ok
          and multi_ok and verificacao_ok and drop_ok and derivacao_ok
          and carimbo_ok and textos_ok and rotacao_ok and xref_ok
          and num_ok and variante_ok and grade_ok and salvar_ok
          and rotulo_ok and arraste_ok and cabo_ok and renumerar_ok
          and prancha_ok and formula_ok and diff_ok and dxf_ok and folhas_ok
          and favorito_ok and lista_ok and comp_ok and fundo_ok and imagem_ok
          and bool(auditoria['conexoes_locais_validas']))
    log('insercao pela interface:', 'OK' if inseriu else 'FALHOU')
    log('copiar/colar:', 'OK' if colou else 'FALHOU')
    log('projeto novo:', 'OK' if projeto_novo else 'FALHOU')
    log('propriedades:', 'OK' if propriedades_ok else 'FALHOU')
    log('seleção múltipla:', 'OK' if multi_ok else 'FALHOU')
    log('verificação elétrica:', 'OK' if verificacao_ok else 'FALHOU')
    log('arrastar da biblioteca:', 'OK' if drop_ok else 'FALHOU')
    log('ponto de derivação:', 'OK' if derivacao_ok else 'FALHOU')
    log('carimbo editável:', 'OK' if carimbo_ok else 'FALHOU')
    log('alças de texto:', 'OK' if textos_ok else 'FALHOU')
    log('R gira + duplicar folha:', 'OK' if rotacao_ok else 'FALHOU')
    log('referências cruzadas:', 'OK' if xref_ok else 'FALHOU')
    log('numeração de condutores:', 'OK' if num_ok else 'FALHOU')
    log('variantes de símbolo:', 'OK' if variante_ok else 'FALHOU')
    log('grade e snap:', 'OK' if grade_ok else 'FALHOU')
    log('salvar sobre o arquivo:', 'OK' if salvar_ok else 'FALHOU')
    log('desfazer/refazer rotulado:', 'OK' if rotulo_ok else 'FALHOU')
    log('abrir .qet arrastando:', 'OK' if arraste_ok else 'FALHOU')
    log('cabos:', 'OK' if cabo_ok else 'FALHOU')
    log('renumerar por tipo:', 'OK' if renumerar_ok else 'FALHOU')
    log('prancha TechDraw:', 'OK' if prancha_ok else 'FALHOU')
    log('fórmula + Minha coleção:', 'OK' if formula_ok else 'FALHOU')
    log('comparar versões:', 'OK' if diff_ok else 'FALHOU')
    log('exportar DXF:', 'OK' if dxf_ok else 'FALHOU')
    log('mover folha:', 'OK' if folhas_ok else 'FALHOU')
    log('favoritos:', 'OK' if favorito_ok else 'FALHOU')
    log('lista de condutores:', 'OK' if lista_ok else 'FALHOU')
    log('componentes + fonte + cabos:', 'OK' if comp_ok else 'FALHOU')
    log('fundo DXF:', 'OK' if fundo_ok else 'FALHOU')
    log('fundo imagem:', 'OK' if imagem_ok else 'FALHOU')
    log('RESULTADO GERAL:', 'APROVADO' if ok else 'REPROVADO')
    return 0 if ok else 3


_codigo = 9
try:
    _codigo = main()
except Exception:
    import traceback
    traceback.print_exc(file=LOG)
log('[fim] codigo', _codigo)
raise SystemExit(_codigo)
