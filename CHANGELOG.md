## 1.1.1 — 13/12/2026

- Corrige erro ao fechar a janela do editor: o evento de fechamento supunha que o
  widget interno era o painel e procurava `editor` nele, gerando `AttributeError`.
  Agora a referência do painel é guardada no contêiner e verificada com segurança.

## 1.1.0 — 08/12/2026

- **Compatível com o FreeCAD 26.3** (última estável): suíte completa e teste de interface
  executados nessa versão, além da 1.1.3.
- **Biblioteca do QElectroTech encontrada automaticamente**: a bancada procura em
  `/usr/share`, `/usr/local/share`, `/run/host/usr/share` (FreeCAD em Flatpak),
  `/app/share` (QElectroTech em Flatpak), snap e, por último, a coleção do usuário.
  Também aceita a variável `FREELETROTECH_BIBLIOTECA`.
- **Teste de interface** passou a localizar o projeto de exemplo do QElectroTech em qualquer
  instalação (`QET_EXEMPLOS` ou a pasta `examples` ao lado da biblioteca), em vez de exigir
  `/usr/share/qelectrotech/examples`.
- `package.xml` declara `<freecadmin>1.0.0</freecadmin>`.

## 1.0.3 — 07/12/2026

- Todas as barras de botões do painel passaram a usar layout de fluxo (que quebra linha):
  topo, desenho, edição, folhas, carimbo, exportar e fundo de folha.
- Largura mínima de conteúdo reduzida de 758 para 312 px — o painel encolhe até ~300 px sem
  cortar botões; abaixo disso aparece rolagem horizontal, em vez de sumir conteúdo.
- Combos (categoria, variante, folha, componente) deixaram de empurrar a largura do painel.

## 1.0.2 — 07/12/2026

- **Painel adaptável**: o conteúdo do dock fica numa área de rolagem, então nada é cortado
  quando ele é estreitado; as barras de botões passam a **quebrar linha** (layout de fluxo) em
  vez de sair da tela.
- Largura mínima do dock reduzida de 360 para 260 px e permissão para ancorar à **esquerda,
  à direita ou embaixo** — útil com a folha em paisagem, que precisa de largura.
- Larguras mínimas das listas e tabelas reduzidas para o painel poder encolher.

## 1.0.1 — 07/12/2026

- **Carimbo duplicado**: em folhas que já trazem a prancha desenhada (os projetos do
  QElectroTech usam o símbolo `pagegarde`), a bancada desenhava o próprio carimbo por cima.
  Agora o carimbo da bancada é omitido quando a folha já tem um (`pagegarde`, `titleblock`,
  `carimbo` ou `cadre`).
- **Carimbo compacto**: de 200 × 40 mm para **120 × 26 mm**, duas colunas e três linhas,
  no canto inferior direito.
- **Manifesto**: incluída a tag `<subdirectory>`, sem a qual o FreeCAD ignore o addon.

## 1.0.0 — 07/12/2026 — FreeEletroTech (primeira versão pública)

- Bancada renomeada de **Uhry Elétrica** para **FreeEletroTech**:
  pasta `Mod/FreeEletroTech`, pacote Python `freeeletrotech`, classe
  `FreeEletroTechWorkbench`, comandos `FreeEletroTech_*` e ícone próprio.
- Publicada em **https://github.com/SergioUhry/FreeEletroTech** (GPL-2.0-or-later),
  com README, LICENSE, `package.xml` (metadados do Addon Manager) e `.gitignore`.
- Compatibilidade preservada: arquivos `.qet` antigos continuam abrindo (as propriedades do
  carimbo e o fundo de folha mantêm as chaves `uhry-*` / `uhry_background`).
- 168 testes unitários e teste gráfico do painel **APROVADO** após a renomeação.

## 0.37.1 — 07/12/2026 — Projeção correta da vista do TechDraw

Correções que fazem a planta sair legível (antes vinham só faixas soltas):

1. **Base da vista**: quando a direção era o eixo Z, o vetor de referência era o próprio Z
   → produto vetorial nulo e tudo colapsava no mesmo ponto. Agora a referência é perpendicular
   (`u = ref × d`, `v = d × u`), então vista de topo sai com X para a direita e Y para cima.
2. **Placement duplicado**: `Part::Feature.Shape` **já inclui** o Placement do objeto; aplicar
   de novo dobrava o deslocamento. `_posicionamento_pendente()` detecta e não repete.
3. **Arestas duplicadas**: `limpar_duplicados()` remove as faces de cima/baixo da mesma parede.
4. `_base_da_vista` aceita `Vector` do FreeCAD **ou** tupla (testes).

**Resultado verificado** (`Exemplo_Planta_Eletrica.*`): planta de uma casa (7 paredes) vinda do
TechDraw, projetada em vista de topo, ajustada na folha (840 × 560 mm) e com 6 sinaleiras
posicionadas nas salas + carimbo. O `.qet` abre no QET com **0 erros**.

Testes novos (`tests/test_fundo_techdraw.py`): ortogonalidade da base, projeção de uma parede
deslocada (confere limites) e remoção de duplicados — **rodam dentro do FreeCAD**.

## 0.37.0 — 07/12/2026 — Planta como fundo para desenhar o elétrico

Três caminhos para usar uma planta como fundo da folha:

1. **Planta (imagem)…** — PNG/JPG embutido em base64 no `.qet` (`<uhry_background><imagem>`),
   desenhado antes dos símbolos; tamanho ajustado à folha.
2. **Planta (PDF)…** — converte a página escolhida com `pdftoppm` e usa como imagem
   (é o caso de plantas exportadas em PDF pelo CAD).
3. **Do TechDraw…** — abre o `.FCStd`, pega a vista (`DrawViewSymbol`/`DrawViewPart`), exporta as
   arestas com `TechDraw.exportSVGEdges`, aplica o **posicionamento** de cada peça e usa como
   traços vetoriais (cinza tracejado).

Também novo: `svg_reader.py` (interpreta `path` M/L/H/V/C/Q/A/Z, `line`, `polyline`, `rect`,
`circle`, e aceita **fragmentos** sem `<svg>`), e correção do `href`/`xlink:href` da imagem no
SVG (antes a imagem não aparecia no PDF).

**Exemplo verificado**: `Exemplo_Planta_Eletrica.qet/pdf` — planta + 6 sinaleiras + carimbo;
o `.qet` abre no QET com **0 erros**.

Limitação conhecida: modelos 3D no TechDraw saem “achatados” (o export dá arestas no
referencial da peça); para planta baixa o caminho recomendado é imagem/PDF.

## 0.36.0 — 07/12/2026 — DXF como fundo de folha

- Novo módulo `dxf_reader.py`: lê **DXF ASCII** (LINE, LWPOLYLINE, POLYLINE, CIRCLE como
  polilinha aproximada) e devolve os traços em mm — sem dependências.
- `set_background` / `background` / `clear_background` guardam os traços na própria folha
  (`<uhry_background><traco points="…"/></uhry_background>`), então o `.qet` fica
  **autocontido** e o QET continua abrindo com **0 erros** (ele ignora o elemento extra).
- Renderizador desenha o fundo em **cinza tracejado** antes dos condutores (PDF, HTML, DXF).
- **Fundo de folha → Importar DXF…** oferece **ajustar para caber na folha** (ou manter as
  coordenadas originais) e **Remover fundo**.
- Testes: 162 unitários (152 aprovados, 10 ignorados) — 4 novos de fundo (round-trip do DXF,
  gravar/ler/renderizar, remover, fundo vazio). Gráfico: 145 traços no SVG — APROVADO.

### Fila original concluída
Compatibilidade QET · referências cruzadas · numeração de fios (fórmula) · variantes · PDF por
intervalo/escala · grade e snap · salvar sobre o arquivo · desfazer rotulado · abrir .qet
arrastando · cabos · renumeração por tipo · relatório HTML · prancha TechDraw · DXF · comparar
versões · fólios · favoritos · editor gráfico de símbolos · listas de componentes/condutores ·
fonte do texto · fundo DXF.

## 0.35.0 — 07/12/2026 — Lista de componentes, fonte do texto e cabos em sequência

- **Grupo Componentes** no painel: tabela (Folha, Identificação, Símbolo, Referências cruzadas)
  com **filtro** e **duplo clique** para selecionar/mostrar o componente.
- **Fonte do texto**: campo numérico ao lado da lista de textos (4 a 40); escolher o texto na
  lista e mudar o tamanho já atualiza a folha. `text_size()` / `set_text_size()` no editor.
- **Renumerar cabos**: renomeia os cabos em sequência (`W1`, `W2`…) mantendo os agrupamentos,
  na ordem de primeira aparição; idempotente e com passo de histórico próprio.
- Testes: 158 unitários (148 aprovados, 10 ignorados); gráfico com 27 verificações
  (`[58] componentes`, `[59] fonte`, `[60] cabos`) — APROVADO.

## 0.34.0 — 07/12/2026 — Lista de condutores com filtro

- Novo grupo **Condutores** no painel: tabela com **Folha, Nº, Cabo, Seção e De → Para**,
  campo de **filtro** (qualquer coluna) e **duplo clique** para selecionar o fio na folha
  (muda de folha se preciso).
- A lista se atualiza sozinha a cada edição.
- Verificado no projeto de referência: **720 fios** listados, filtro por número `423` → 1 linha,
  duplo clique levou à folha 3 e selecionou o condutor.
- Testes: 156 unitários (146 aprovados, 10 ignorados); gráfico com 24 verificações — APROVADO.

## 0.33.0 — 07/12/2026 — Editor gráfico de símbolos

- Novo módulo `symbolcanvas.py` (`CanvasSimbolo`, QGraphicsView): grade, eixos, hotspot,
  primitivas e terminais desenhados; **ferramentas** *Linha*, *Retângulo*, *Círculo* e *Terminal*
  por clique; **arrastar terminal** para reposicionar; *Remover selecionado*.
- O diálogo **Novo símbolo / Editar símbolo** passou a usar o canvas no lugar da prévia estática,
  com **sincronização nos dois sentidos** com as tabelas de primitivas/terminais.
- Coordenadas com encaixe na grade (2,5 por padrão) e referencial igual ao `.elmt`.
- Testes: `tests/test_canvas.py` cobre criação das três primitivas, encaixe na grade, mover e
  remover (roda dentro do FreeCAD; sob Python puro é ignorado). Total: 156 unitários
  (146 aprovados, 10 ignorados).

## 0.32.0 — 07/12/2026 — Favoritos na biblioteca

- Novo módulo `favorites.py`: favoritos gravados em
  `~/.local/share/FreeEletroTech/favoritos.json`, com leitura tolerante a arquivo corrompido.
- **☆ Favoritar / ★ Favorito** no painel da biblioteca; símbolos favoritos aparecem com **★**
  na lista e há a categoria **★ Favoritos** (junto de ★ Recentes e ★ Minha coleção).
- Corrigido durante o teste: o atributo de cache tinha o mesmo nome do método `_favoritos()`
  e sombreava a chamada (`'NoneType' object is not callable`).
- Testes: 152 unitários (146 aprovados, 6 ignorados) — 3 novos de favoritos; gráfico:
  marcar/desmarcar pela interface — APROVADO.

## 0.31.0 — 07/12/2026 — Reordenar e numerar fólios

- `move_sheet(origem, destino)` move a folha preservando os demais elementos do arquivo e
  reescreve o atributo `order`; `renumber_sheets()` normaliza `order` = 1..n.
- Botões **▲ / ▼** ao lado de *Nova folha / Renomear / Excluir* movem a folha atual.
- Corrigido: a folha do modelo vinha **sem `order`**, então a segunda folha nascia com `order=1`
  (ordem duplicada). `novo_projeto` preenche `order=1` na primeira folha e `add_sheet` usa
  “maior order + 1”.
- Testes: 149 unitários (143 aprovados, 6 ignorados); gráfico: folha movida e ordens 1..51
  normalizadas — APROVADO.

## 0.30.0 — 07/12/2026 — Exportar DXF (QCAD/LibreCAD)

- Novo módulo `dxf.py`: **DXF ASCII R12** escrito à mão (sem dependências), em **milímetros**
  (`$INSUNITS=4`), camadas `DESENHO`, `TEXTO` e `MOLDURA`, eixo Y invertido como o CAD espera.
- Converte o desenho da folha: linhas, polilinhas, retângulos, círculos, caminhos e textos.
  Folhas múltiplas saem **lado a lado** (espaçamento de 30 mm) num arquivo só.
- **Exportar → DXF…**: escolhe folhas (`todas`, `1-3,5`) e o destino.
- Validado **importando no FreeCAD** (`importDXF`): 88 objetos, extensão 1114 × 770 mm.
- Testes: 146 unitários (140 aprovados, 6 ignorados) — 2 novos de DXF (estrutura e erros);
  gráfico: DXF gerado e verificado — APROVADO.

## 0.29.0 — 06/12/2026 — Comparar versões do projeto

- Novo módulo `diff.py`: compara dois `.qet` e lista **folhas, componentes, condutores e cabos**
  como `adicionado (+)/ removido (−)/ alterado (~)`, casando componentes pelo **UUID** (mantém
  “mudou” separado de “saiu/entrou”).
- Detecta: identificação, troca de símbolo, posição, rotação, referências cruzadas, número do
  fio, cabo e seção.
- **Exportar → Comparar…**: escolhe o outro `.qet`, mostra resumo por tipo e a lista; abre sem
  alterar o projeto em edição.
- `ComponentInstance` passou a expor os textos do elemento (`textos`), usado pelo diff.
- Testes: 144 unitários (138 aprovados, 6 ignorados) — 4 novos de diff (sem diferença,
  identificação/posição, adicionado/removido, folha); gráfico: 1 mudança detectada — APROVADO.

## 0.28.0 — 06/12/2026 — Numeração por fórmula e "Minha coleção"

- **Fórmula na numeração de fios**: `{seq}`, `{seq:02}` (zeros), `{cabo}`, `{folio}`, `{secao}`.
  Exemplos reais: `{cabo}-{seq:02}` → `W1-01`, `W1-02`; `{folio}.{seq}` → `1.1`, `1.2`.
  O diálogo **Numerar fios** ganhou o campo *Fórmula* (prefixo/zeros continuam valendo sem fórmula).
- Fórmula sem `{seq}` é recusada com mensagem clara.
- **★ Minha coleção** no seletor de categorias: filtra os símbolos criados pela bancada
  (`~/.local/share/qelectrotech/elements`), ao lado de *Recentes*.
- Testes: 140 unitários (134 aprovados, 6 ignorados); gráfico confere a fórmula
  (`W9-01`) e a categoria da coleção própria.

## 0.27.0 — 06/12/2026 — Impressão direta (prancha do TechDraw)

- Novo módulo `printsheet.py`: monta um documento do **TechDraw** com **uma página por folha**,
  inserindo o desenho como `DrawViewSymbol` (SVG) com escala ajustável; `disponivel()` detecta
  se o FreeCAD tem esse tipo.
- **Exportar → Prancha…**: escolhe folhas (`todas`, `1-3`) e escala (1:1 a 1:10), grava o
  `.FCStd` e **abre no FreeCAD** — no TechDraw, **Ctrl+P imprime**.
- Testes: `tests/test_prancha.py` monta 2 folhas e confere páginas, desenhos, escala e SVG
  embutido (**roda dentro do FreeCAD**; sob Python puro é ignorado).
- Teste gráfico: 1 página, 1 desenho, escala 0,5 — APROVADO.

## 0.26.1 — 06/12/2026 — Correção: UUID de terminal por instância

- Defeito encontrado ao testar símbolos próprios: as instâncias de um mesmo símbolo
  repetiam os UUIDs de terminal da definição. O QET renova ao abrir, a bancada não — e a
  auditoria acusava `duplicate_terminal_id` (e a ligação por UUID ficava ambígua).
  Agora cada terminal de cada instância recebe UUID próprio.
- Teste da derivação ficou estável (usava um ponto fixo que dependia da geometria do símbolo
  escolhido pela biblioteca).

## 0.26.0 — 06/12/2026 — Edição de biblioteca (símbolos próprios)

- Novo módulo `symbols.py`: `SimboloNovo` monta `.elmt` válido (metadados, primitivas e
  terminais), `salvar()` grava na **coleção do usuário**
  (`~/.local/share/qelectrotech/elements/<categoria>/`) sem sobrescrever e validando o XML;
  `abrir()` relê um `.elmt` para edição.
- **Novo símbolo…** e **Editar símbolo…** no painel da biblioteca: diálogo com nome, rótulo,
  categoria, dimensões, hotspot, tabela de **primitivas** (linha, retângulo, círculo, polígono,
  texto) e de **terminais** (x, y, orientação), com prévia gráfica.
- A `Biblioteca` passou a ler **também a coleção do usuário**, então o símbolo criado aparece
  na busca imediatamente (`recarregar()`).
- Testes: 139 unitários (135 aprovados, 4 ignorados) — 5 novos cobrem XML, round-trip,
  não sobrescrever, validações e indexação.
- Ponta a ponta: símbolo criado pela bancada (`resistor_uhry`) inserido num projeto, com fio
  numerado, PDF gerado e **QET abrindo com 0 erros**.

## 0.25.0 — 06/12/2026 — Relatório HTML do projeto

- **Exportar → Relatório HTML…**: arquivo **único e autocontido** (CSS e SVG embutidos) com
  capa, carimbo, resumo da verificação, **todas as folhas desenhadas**, materiais agrupados,
  cabos e lista de condutores — pronto para enviar por e-mail.
- Carimbo mostra só os campos do projeto (Empresa, Cliente, Responsável, Escala), sem as
  propriedades internas do QET.
- Testes: 134 unitários (130 aprovados, 4 ignorados) — valida seções, SVG, carimbo e a recusa
  de sobrescrever arquivo existente.

## 0.24.0 — 06/12/2026 — Renumeração por tipo

- `renumber_components(folha)`: renumera por família de símbolo — **-Q** (disjuntor),
  **-F** (fusível), **-K** (contator/bobina/relé), **-M** (motor), **-H** (sinaleiro),
  **-X** (borne), **-S** (botão), **-B** (sensor), **-T** (transformador), **-R** (resistência).
- **Contatos auxiliares herdam o número do elemento vinculado** por referência cruzada:
  `-K1` com dois contatos vira `-K1.1` e `-K1.2` (não `-K2`, `-K3`).
- Ordem de numeração: folha → prefixo → Y → X; operação **idempotente** (rodar de novo não muda nada).
- Botão **Renumerar** no grupo Edição (com confirmação) e passo de histórico próprio.
- Testes: 133 unitários (129 aprovados, 4 ignorados); gráfico: 38 identificações renumeradas no
  projeto de referência, sem repetição e idempotente — APROVADO.

## 0.23.0 — 06/12/2026 — Lista de materiais e numeração com prefixo

- **Materiais CSV…**: lista consolidada (`tipo;item;descricao;quantidade;unidade`) com
  componentes agrupados por símbolo, cabos com seção e nº de fios, e total de condutores.
- **Numerar fios** virou diálogo: **prefixo** (`F`), **começar em** e **zeros à esquerda**
  (`F01`, `F02`…). Continua sem renumerar quem já tem número.
- `number_conductors(inicio, prefixo, largura)` no editor, com validação de prefixo e largura.
- Projeto de teste agora sai com `F01`–`F04`, cabos `W1` (1,5 mm²) e `W2` (2,5 mm²); dados de
  cabo e seção **sobrevivem** a salvar/reabrir e o QET abre com **0 erros**.
- Testes: 132 unitários (128 aprovados, 4 ignorados); gráfico APROVADO.

## 0.22.0 — 06/12/2026 — Cabos

- **Cabo e seção por condutor**: `set_conductor_cable` / `set_conductor_section`
  (atributos `cable` e `conductor_section` do QET) e campos **Cabo** e **Seção** no painel,
  preenchidos ao selecionar um fio.
- **`cable_summary()`**: agrupa por cabo com nº de fios, seções e cores.
- **Exportar → Cabos CSV…**: `cabo;folha;fio;secao;cor;de;para`.
- **Verificação elétrica** ganhou dois avisos: `cabo_com_um_fio` (agrupamento incompleto) e
  `cabo_sem_secao` (fio de cabo sem seção).
- Projeto de teste atualizado (`Comando_Bomba.qet`): W1 com 2 fios de 1,5 mm² e W2 com 2 de
  2,5 mm² — segue abrindo no QET com **0 erros**.
- Testes: 131 unitários (127 aprovados, 4 ignorados); gráfico confere cabo/seção pela interface.

## 0.21.1 — 06/12/2026 — Defeitos achados na validação de ponta a ponta

Projeto de teste: `~/Downloads/Comando_Bomba.qet` (disjuntor + fusível + bobina + contatos
NA/NF + sinaleiro, 4 fios numerados, referências cruzadas, carimbo) — abre no QET com **0 erros**
e desenha todos os símbolos.

Dois defeitos corrigidos:

1. **Rótulo duplicado/errado**: símbolos da biblioteca trazem campos automáticos
   (`text_from="ElementInfo"`) com texto de exemplo (ex.: `-F1`) que o QET preenche sozinho.
   O renderizador desenhava esse literal → aparecia um rótulo a mais, deslocado.
   Agora campos automáticos só aparecem com `show_placeholders`.
2. **Número do fio invisível**: era desenhado com 2,6 unidades (≈0,7 mm no papel). Passou a 6
   unidades e é deslocado **ao lado** do trecho (não em cima do fio) — medido no PDF a 200 dpi.

Testes: 130 unitários (126 aprovados, 4 ignorados) — novo teste garante que o texto de exemplo
não é desenhado.

## 0.21.0 — 06/12/2026 — Abrir .qet arrastando para o FreeCAD

- Soltar um arquivo **.qet** na área do desenho abre o projeto (antes só símbolos .elmt eram aceitos).
- `abrir_qet()` centraliza a abertura: atualiza folhas, título, botões e registra o caminho
  (o próximo “Salvar” grava nele, com .bak).
- Teste gráfico: arrastar `FreeEletroTech_COMPATIVEL.qet` → 2 folhas, 2 componentes — APROVADO.

## Fila concluída (itens 1 a 9)
1. Compatibilidade QET (0.13.0) · 2. Referências cruzadas (0.14.0) · 3. Numeração de fios (0.15.0)
4. Variantes (0.16.0) · 5. PDF por intervalo/escala (0.17.0) · 6. Grade e snap (0.18.0)
7. Salvar sobre o arquivo (0.19.0) · 8. Desfazer rotulado (0.20.0) · 9. Abrir .qet arrastando (0.21.0)

## 0.20.0 — 06/12/2026 — Desfazer/refazer com nome da operação

- O histórico passou a guardar **rótulos**: `undo_label` / `redo_label`
  (“Inserir símbolo”, “Criar condutor”, “Editar carimbo”, “Numerar fios”, “Referência cruzada”…).
- Os botões mostram a ação: **Desfazer (Inserir símbolo)** / **Refazer (Inserir símbolo)** e ficam
  desabilitados quando não há o que fazer.
- 22 operações rotuladas; `set_titleblock` virou **um** passo do histórico (antes eram 4).
- Testes: 129 unitários (125 aprovados, 4 ignorados); gráfico confere os dois botões — APROVADO.

## 0.19.0 — 06/12/2026 — Salvar sobre o próprio arquivo

- `EditableProject.save()`: grava **sobre** o arquivo aberto, com **`.bak`** da versão anterior
  e escrita atômica (`.tmp` → `replace`), validando o XML antes.
- Botão **Salvar** no painel, com confirmação (“Sobrescrever …?”). Projeto sem arquivo cai
  automaticamente em “Salvar cópia…”.
- `save_copy()` também registra o caminho escolhido, então o próximo “Salvar” já funciona.
- Testes: 128 unitários (124 aprovados, 4 ignorados); gráfico: salvar sobre arquivo + .bak — APROVADO.

## 0.18.0 — 06/12/2026 — Grade configurável e snap a terminais

- **Grade**: 1, 2,5, 5, 10 ou 20 mm (grupo Desenho). Vale para inserir símbolo, arrastar
  componente e mover vértice de condutor.
- **Snap a terminais**: ligado, o clique “puxa” para o terminal mais próximo (tolerância de
  0,9 × grade, mínimo 4 mm) — útil para emendar fios exatamente na borna.
- Teste gráfico: grade 1 mm arredonda (37,4, 52,6) → (37, 53); 10 mm → (40, 50); snap liga
  um ponto a 1 mm do terminal exatamente nele — APROVADO.
- Testes: 127 unitários.

## 0.17.0 — 06/12/2026 — PDF por intervalo de folhas e escala de impressão

- **Grupo Exportar** no painel: botões **PDF…** e **Lista CSV…** (antes só pelo menu do FreeCAD).
- Diálogo de PDF: campo de folhas (`todas`, `1-3,5`) e **escala de impressão**
  (1:1, 1:2, 1:5, 1:10) — a escala muda o tamanho físico da página (verificado:
  825×555 pts a 1:1, 412,5×277,5 a 1:2, 82,5×55,5 a 1:10).
- `interpretar_folhas()` aceita `todas`, listas e intervalos (com inversão `3-1`), remove
  repetidos e recusa folha fora do projeto.
- Testes: 127 unitários (123 aprovados, 4 ignorados).

## 0.16.0 — 06/12/2026 — Variantes de símbolo

- `Biblioteca.variantes()` agrupa **símbolos irmãos** da mesma pasta:
  - cores de sinaleiro (`lampara-azul` / `lampara-verde` / `lampara-red`…);
  - contatos **NA/NF** (`con_simple` / `con_simple_nf`, `_no`/`_nc`);
  - símbolo base sem sufixo recebe o rótulo oposto (NA quando o irmão é NF).
- **Combo “Variante”** no painel da biblioteca: ao escolher, o próximo clique na folha já
  insere a variante certa (ex.: lâmpada verde em vez de azul).
- Testes: 125 unitários (121 aprovados, 4 ignorados) — 3 novos só de variantes.
- Teste gráfico: escolher “Verde” insere `lampara-verde.elmt` — APROVADO.

## 0.15.0 — 06/12/2026 — Numeração de condutores

- `number_conductors(folha)`: numera só os fios **sem** número, sem repetir os existentes
  (respeita 913/912/PE de projetos vindos do QET) e liga `displaytext="1"` para o QET mostrar.
- `set_conductor_number` / `conductor_number`: identificação livre por fio (ex.: `L1`, `PE`).
- **Botão “Numerar fios”** no grupo Edição e **campo “Nº do fio”** nas Propriedades (aparece
  ao selecionar um condutor na folha).
- O número é **desenhado no meio do trecho** no preview e no PDF (cor do condutor).
- Validação: arquivo com 2 fios numerados abre no QET com **0 erros**.
- Testes: 122 unitários (118 ok, 4 ignorados) + gráfico APROVADO (numeração 47 fios, 2 sem
  número → numerados; número manual “L1” aplicado).

## 0.14.0 — 06/12/2026 — Referências cruzadas e símbolos `ic`

**Referências cruzadas (contato ↔ bobina)**
- `link_elements` / `unlink_elements` / `links_of` no editor, no formato do QET:
  `<links_uuids><link_uuid uuid="{...}" [group_index="N"]/></links_uuids>` nos dois elementos.
- Botões **Vincular** (seleção de 2 componentes com Ctrl) e **Desvincular** no grupo Edição;
  o painel de propriedades mostra no tooltip quantas referências o componente tem.
- Validação no QET: arquivo com dois contatores vinculados abre com **0 erros** e os dois
  elementos apontam um para o outro.

**Símbolos `ic="true"`**
- A bancada remove o atributo `ic` ao embutir: com ele, o QET 0.90 **falhava ao abrir** o
  arquivo (lâmpada/sinaleiro). Agora abre normalmente e desenha.

**Testes**
- 121 unitários (117 aprovados, 4 ignorados) — inclui o teste de referências cruzadas.
- Teste gráfico: vincular (1 → 2 vínculos) e desvincular (→ 0) pela interface — APROVADO.

## 0.13.0 — 06/12/2026 — QET desenha os símbolos (compatibilidade fechada)

**As três causas, encontradas no código-fonte do QET 0.90**

1. **Orientação do terminal tem que ser NÚMERO** (`valideXml` faz `toInt`); letras faziam o
   QET descartar todos os terminais → `terminal id N not found`.
2. **Nome das pastas na coleção/type usa `&` no lugar de `_`** (ex.:
   `10&electric/10&allpole/200&fuses&protective&gears/.../disjonct-m_1f.elmt`). Com `_` o QET
   achava os terminais mas **não desenhava** o símbolo (aparecia um ponto).
3. A casca do projeto precisa ser a que o QET grava (`titleblocktemplates`, `properties`,
   `newdiagrams`); a bancada passou a usar um **modelo salvo pelo próprio QET**
   (`freeeletrotech/modelo_vazio.qet`).

**Resultado no QElectroTech**
- Disjuntor e contator inseridos pela bancada: **desenhados corretamente**, com fio ligado e
  **0 erros** no log.
- Exemplo: `~/Downloads/Uhry_teste_um_simbolo.qet`, `Uhry_teste_contator.qet`.

**Limitação encontrada**
- Símbolos com `ic="true"` na definição (ex.: `lampara-azul.elmt`) fazem o QET **falhar ao
  abrir o arquivo** — a bancada deve evitá-los ou normalizar a definição antes de embutir.

**Testes**: 120 unitários (116 ok, 4 ignorados) + gráfico APROVADO.

## 0.12.0 — 06/12/2026 — Compatibilidade QET: terminais resolvidos

**Causa raiz encontrada (lendo o código-fonte do QET 0.90)**
- `Diagram::fromXml` resolve condutores de duas formas: por **UUID** (`element1`/`terminal1`, formato ≥ 0.7)
  ou por **id numérico** numa tabela interna montada durante a leitura.
- `Terminal::fromXml` reconhece o terminal comparando `x`/`y` com `dock_elmt_`
  (= posição da definição **+ recuo de 4** na direção da orientação) e a **orientação como inteiro**.
- `Terminal::valideXml` exige `orientation` **numérica** (`toInt`). A bancada gravava a
  orientação em **letras** (`n`/`s`), então **todos os terminais eram descartados** e os
  condutores ficavam órfãos — era a causa dos erros `terminal id N not found`.

**Correção**
- `_para_qet()` agora grava a orientação **numérica** (`0`…`3`) e as coordenadas no padrão
  `dock_elmt_` (definição + recuo de 4), com ids únicos na folha.

**Resultado**
- Arquivos da bancada (2 folhas, 4 símbolos, 2 condutores) abrem no QElectroTech com
  **0 erros** de terminal/condutor (antes: 2 a 4 erros em todos).
- Pendente: o QET ainda desenha o símbolo como ponto (geometria da definição embutida) —
  próxima investigação.

## 0.11.3 — 06/12/2026 — Comandos que a interface prometia e não fazia

- **Tecla R** agora funciona: gira o **símbolo antes de inserir** (0°/90°/180°/270°, com aviso na
  barra de status) e gira o **texto selecionado**. Antes a dica “R gira” aparecia, mas a tecla
  não estava ligada.
- **Ctrl+C / Ctrl+V**: copiar e colar componente pelo teclado (antes só nos botões).
- **Duplicar folha**: botão no grupo *Projeto e folhas* (a API já existia, faltava expor).
- Teste gráfico cobre: rotação pendente (0 → 2), inserção com orientação 2 e duplicação de
  folha (50 → 51 folhas).
- 120 testes unitários + teste gráfico completo: **APROVADO**.

### Pendências conhecidas
1. QElectroTech abre os arquivos, mas não resolve os símbolos embutidos pela bancada
   (condutores e ids já validados).
2. Referências cruzadas (contato auxiliar ↔ bobina).
3. Variantes de símbolo (cor do sinaleiro, NA/NF) na inserção.
4. PDF por intervalo de folhas / escala de impressão.
5. Numeração e identificação de condutores (lista de fios).
6. Snap configurável e snap a objetos/terminais.
7. Salvar sobre o próprio arquivo (hoje só “Salvar cópia”, por proteção).
8. Desfazer/refazer com rótulo da operação.

## 0.11.2 — 04/12/2026 — Projeto novo agora pode ser salvo

- **Erro corrigido**: `Salvar cópia…` saía fora quando o projeto ainda não tinha caminho
  (`self.path is None`) — ou seja, projeto criado do zero **não conseguia ser gravado**.
  Agora abre o diálogo com nome sugerido, grava e passa a apontar para o arquivo salvo.
- Teste gráfico cobre o fluxo: criar projeto → inserir símbolo → salvar → arquivo existe.
- 120 testes unitários + teste gráfico completo: APROVADO.

## 0.11.1 — 04/12/2026 — Botão “Novo projeto” no topo

- O comando **Novo projeto** saiu do fim do painel (onde ficava escondido depois de
  “Verificação elétrica”) e foi para a **primeira linha**, ao lado de “Abrir .qet…”.
- Grupo *Projeto e folhas* mantém **Nova folha · Renomear · Excluir folha**.
- Testes: 120 unitários e teste gráfico completo — APROVADO.

## 0.11.0 — 01/12/2026 — Conversor de terminais (formato QET na gravação)

**Implementado**
- `EditableProject._para_qet()`: ao salvar, converte os terminais do referencial do hotspot
  para o **referencial do símbolo com recuo de 4 unidades**, renumera os ids **em base zero**
  e reescreve as referências dos condutores (`terminal1`/`terminal2`).
- `project.normalizar_terminais()`: ao abrir, detecta (por arquivo, comparando com as
  definições dos símbolos) se o projeto está no formato do QET e converte de volta para o
  modelo interno. Projetos antigos (hotspot-relativo, como o `industrial.qet`) ficam intactos.
- `parse_project` normaliza automaticamente, então auditoria, prévia e PDF continuam corretos
  tanto em arquivos antigos quanto nos novos.

**Validação**
- 120 testes unitários (116 aprovados, 4 ignorados), incluindo ida-e-volta no `industrial.qet`.
- Teste gráfico completo: **APROVADO**.
- No QElectroTech: um arquivo **salvo por ele** e um **condutor nosso inserido nele** abrem com
  **0 erros** — o condutor e as referências estão corretos.
- Ainda em aberto: arquivos com símbolos **embutidos pela bancada** continuam recebendo
  `terminal id N not found` no QET, apesar da definição embutida ser idêntica à da biblioteca
  (testados: ordem dos terminais, recuo, ids, seções `elementInformations`/`texts_groups`,
  atributos do diagrama, ordem da coleção e `uuid` novo).

## 0.10.1 — 30/11/2026 — Investigação de compatibilidade com o QElectroTech

O QET **abre** os arquivos gerados (projeto, folha e carimbo aparecem), mas não desenha os
símbolos inseridos. Diagnóstico pelo log do próprio QET
(`Diagram::fromXml() : terminal id N not found`):

- Corrigido: **IDs de terminal começam em 1** (o QET trata `id="0"` como “sem terminal”).
- Corrigido: os terminais da instância herdam **`uuid`, `name` e `type`** do `.elmt`
  (necessário nos símbolos em formato 0.90).
- Corrigido: `<sequentialNumbers>` preenchido com os 6 campos como nos arquivos do QET.
- Confirmado por experimentos (ordem dos terminais, ausência de `uuid`/`name`/`type`,
  `<sequentialNumbers>`, posição de `<terminals>`): o QET **descarta um terminal por
  elemento** — o primeiro com `id` — em todas as variantes testadas.
- Próximo passo definido: obter um `.qet` **salvo pelo próprio QET** a partir de um arquivo
  nosso (Salvar como) e comparar a instância termo a termo.

**Testes**: 120 unitários (116 aprovados, 4 ignorados) e teste gráfico completo — APROVADO.

## 0.10.0 — 30/11/2026 — Alças de texto e carimbo editável

**Alças de texto na folha**
- Com um componente selecionado aparecem **alças roxas** sobre cada texto; **arrastar** a alça
  reposiciona o texto (alinhado à grade, com desfazer) e o deslocamento é convertido para o
  referencial do símbolo (respeita a rotação do componente).
- API: `text_geometry`, `move_text`, `rotate_text`.

**Carimbo editável**
- Campos **Empresa, Cliente, Responsável e Escala** no grupo *Projeto e folhas*, com
  *Aplicar carimbo*; gravados como `<property>` do projeto (formato do QET) e desenhados no
  carimbo da folha e no PDF: empresa · cliente / PROJETO · Folha / Desenho · Resp. /
  Data · Escala.
- `Project.properties` no analisador; `EditableProject.properties`, `set_property`,
  `set_titleblock`.

**Testes**
- 120 unitários (116 aprovados, 4 ignorados): carimbo (com desfazer) e mover/girar texto.
- Teste gráfico: carimbo aplicado (FreeEletroTech · Bela Dora · Sergio · 1:50), 3 alças de
  texto e texto movido (2,75/-8 → 22,75/-38) — **APROVADO**.

## 0.9.0 — 30/11/2026 — Ponto de derivação (junção / T)

- Novo módulo `freeeletrotech/junction.py`: elemento **“Ponto de derivação”** (4 terminais,
  desenhado como ponto preto) embutido no projeto como qualquer símbolo da biblioteca —
  o `.qet` continua com todos os condutores ligados a terminais reais.
- `EditableProject.add_junction()` e `add_derivation()`: clicar **sobre um fio existente** com
  a ferramenta Condutor cria o T — o fio é dividido em dois e um novo condutor liga o terminal
  de origem à junção, tudo em **uma única transação de desfazer**.
- Interface: mensagem da ferramenta explica o T; após criar, a ferramenta continua ativa.
- Testes: 118 unitários (114 aprovados, 4 ignorados) — inserção da junção, criação do T com
  integridade válida, desfazer em um passo e recusa fora do fio; teste gráfico com derivação
  pela ferramenta (46 → 47 condutores) — **APROVADO**.

## 0.8.1 — 30/11/2026 — Biblioteca ocupando toda a largura do dock

- No modo dock, o grupo **Biblioteca QElectroTech** deixou de ter largura máxima fixa (320 px)
  e passa a ocupar **toda a largura do painel**: campo de busca, seletor de categorias, lista,
  prévia e contador aproveitam o espaço.
- Botões de **Edição** reorganizados em grade (3 colunas): Excluir · Duplicar · Copiar /
  Colar · Alinhar ▾ · Distribuir ▾ — sem nomes cortados.
- A rolagem do painel volta ao topo ao listar símbolos (a busca e as categorias ficam visíveis).
- A aba **FreeEletroTech** é trazida para a frente junto de *Tarefas* ao abrir.
- Testes: 114 unitários e teste gráfico completo — APROVADO.

## 0.8.0 — 30/11/2026 — Painel de configuração no dock, junto de Tarefas

- O painel de configuração (biblioteca, projeto/folhas, desenho, edição, verificação,
  propriedades) deixou de ocupar a janela do desenho: agora é um **dock “FreeEletroTech”**
  na área esquerda, **em aba ao lado de “Tarefas”** (com Python Console).
- A janela do desenho ficou **só com a folha** (e a barra de status), ganhando área útil.
- `_Panel` aceita cena/view externos (`_Panel(scene=…, view=…)`), permitindo separar
  controles (dock) do desenho (janela MDI).
- Erros corrigidos no caminho: enum de `QDockWidget` no PySide6 (`DockWidgetFeature`) e
  `_mdi_window.widget().view` (o widget deixou de ser o painel) → usam `_active_panel.view`.
- Testes: 114 unitários e teste gráfico completo — **APROVADO**.
- Confirmado na janela real do FreeCAD 1.1.3 (abas Python Console · Tarefas · FreeEletroTech).

## 0.7.1 — 30/11/2026 — Correção do desfazer/refazer

- **Erro encontrado e corrigido**: a otimização do desfazer serializava com `ET.tostring`
  direto, que herda o namespace SVG global registrado pela prévia e devolvia as folhas como
  `{...svg}diagram` — resultado: `EditError: Folha inexistente` depois de desfazer/refazer.
  Agora o histórico usa a mesma serialização protegida do salvamento (`_serialize`), sem a
  revalidação completa (desfazer 265 ms → ~105 ms).
- Testes: 114 unitários e teste gráfico (desfazer/refazer com posições conferidas) — APROVADO.

## 0.7.0 — 30/11/2026 — Arrastar da biblioteca, recentes e desempenho

**Biblioteca**
- **Arrastar o símbolo da lista e soltar na folha** (drag & drop) — insere na posição solta,
  alinhado à grade, e guarda nos **Recentes**.
- Categoria **★ Recentes** no seletor, com os últimos 12 símbolos usados.

**Desempenho** (medido no `industrial.qet`, 50 folhas / 618 componentes / 2,5 MB)
- Abrir + validar: **168 ms** · indexar: **177 ms**
- Renderizar as 50 folhas: **0,32 s** (média 6,4 ms, pior 77 ms)
- Verificação elétrica completa: **126 ms**
- Inserir símbolo: **82 ms** · salvar cópia: **230 ms**
- **Desfazer otimizado**: 265 ms → **106 ms** (não revalida o XML a cada passo)
- Relatório em `~/Downloads/FreeEletroTech_desempenho.md`

**Testes**
- 114 unitários (110 aprovados, 4 ignorados).
- Teste gráfico: drop de símbolo 36 → 37 com registro em Recentes — **APROVADO**.

## 0.6.0 — 30/11/2026 — Verificação elétrica

- Novo módulo `freeeletrotech/inspection.py` com `inspecionar()` e `resumo()`, separando:
  - **erro**: condutor aponta terminal inexistente, ID de terminal repetido, terminal sem ID,
    condutor duplicado entre o mesmo par, condutor ligando um terminal a ele mesmo,
    símbolo ausente do projeto/biblioteca;
  - **aviso**: componente sem identificação, componente sem terminais;
  - **info**: terminal sem condutor (uso legítimo — **nunca** tratado como erro).
- `EditableProject.electrical_report(folha=None)` e helpers `identificacoes()`,
  `simbolos_disponiveis()`.
- Interface: grupo **Verificação elétrica** com “Verificar projeto” e “Esta folha”, lista de
  resultados colorida por severidade e contador; **duplo clique** leva à folha/componente/fio.

**Testes**
- 114 unitários (110 aprovados, 4 ignorados): erros/avisos/infos, terminal livre como info,
  verificação por folha.
- Teste gráfico: 163 itens no `industrial.qet` (0 erro, 85 avisos, 78 informações) e
  navegação até o item — **APROVADO**.

## 0.5.0 — 30/11/2026 — Seleção múltipla, alinhar e distribuir

**Seleção**
- **Ctrl+clique** (ou Shift+clique) soma/remove componentes da seleção, com destaque individual.
- **Seleção por janela**: arrastar no vazio desenha a moldura e seleciona tudo que ela toca.
- O combo de componentes reflete o componente principal da seleção.

**Operações em grupo** (uma única transação de desfazer)
- `move_components` — arrastar um componente da seleção move o grupo inteiro e refaz os fios.
- `align_components` — esquerda, direita, topo, base, centro horizontal e centro vertical.
- `distribute_components` — espaçamento igual na horizontal ou na vertical (3+ componentes).
- A seleção é preservada depois de alinhar/distribuir/mover.

**Interface**
- Botões **Alinhar** e **Distribuir** (menus) no grupo Edição; barra de status informa quantos
  componentes estão selecionados e o resultado de cada operação.

**Testes**
- 110 unitários (106 aprovados, 4 ignorados): mover grupo com um desfazer, alinhar, distribuir.
- Teste gráfico: seleção [0,1] por Ctrl, alinhar topo (580 → 165,1), distribuir horizontal
  (90 / 430,05 / 770,11) e mover grupo (+20 em X) — **APROVADO**.

## 0.4.0 — 30/11/2026 — Painel de propriedades

- Novo grupo **Propriedades** no painel, sincronizado com a seleção:
  - **Símbolo** (nome do `.elmt`) e **identificação** editável;
  - **X / Y** numéricos e **rotação** (0°/90°/180°/270°);
  - **Textos** do componente (duplo clique edita);
  - **Atributos** do elemento (`elementInformations`) editáveis na própria tabela.
- Editor: `component_info`, `set_position`, `set_orientation` e `set_information`
  (todos com desfazer).
- **Erro corrigido**: os botões Girar/Posição ficavam desabilitados em componentes com fios
  (regra antiga de quando não havia reconexão). Agora giram/movem com os fios refeitos.
- **Erro corrigido**: métodos do painel referenciados antes de existir quebravam a abertura
  da bancada (`AttributeError: aplicar_propriedades`).
- Coluna esquerda passou a ter **rolagem**, para não cortar os grupos em telas menores.

**Testes**
- 107 unitários (103 aprovados, 4 ignorados): info/posição/rotação/identificação e atributos.
- Teste gráfico: seleção carrega propriedades (símbolo, identificação, X/Y, rotação), aplicar
  grava identificação (-K9), posição (762,1 → 792,1) e rotação (0° → 90°) — **APROVADO**.

## 0.3.0 — 30/11/2026 — Edição de condutores e rotação correta

**Condutores editáveis**
- `conductor_points`, `set_conductor_points`, `move_conductor_point`,
  `insert_conductor_point`, `remove_conductor_point` (tudo com desfazer).
- Interface: **clique no fio seleciona**, quadrados vermelhos nos vértices,
  **arraste do vértice** ajusta o caminho (alinhado à grade), **Delete** exclui o fio,
  **Desfazer** restaura.

**Erros encontrados e corrigidos**
1. **Fios sem `<segment>`** (41 de 45 na folha 9 do `industrial.qet`) não podiam ser
   selecionados: o QET desenha esses condutores como linha reta/escada e a geometria não
   era derivada. Agora `conductor_points` reproduz exatamente o traçado do renderizador.
2. **Elemento girado**: o símbolo era desenhado rotacionado, mas os terminais e os fios
   permaneciam na posição antiga. A posição do terminal passou a aplicar a rotação
   (`project.terminal_world`, usada no renderizador, no editor e na interface).
3. **Rotação gravava coordenadas giradas** no arquivo (fora do padrão QET): agora só o
   atributo `orientation` muda e os fios são refeitos — o `.qet` volta a ficar compatível.
4. **Clique em item obsoleto** disparava `Componente inexistente` no Report View (corrigido
   na 0.1.3, mantido).

**Testes**
- 105 unitários (101 aprovados, 4 ignorados) — inclui editar traçado, inserir/remover ponto
  e rotação (terminais gravados não mudam; ponta do fio acompanha).
- Teste gráfico: condutor selecionado (índice 0), excluído (46→45) e restaurado com
  desfazer (45→46) — **APROVADO**.

## 0.2.0 — 30/11/2026 — Projeto, folhas e carimbo

**Projeto e folhas na interface** (antes só existia na API)
- **Novo projeto…** cria um `.qet` válido com uma folha (título, colunas, linhas, ordem).
- **Nova folha**, **Renomear** e **Excluir folha** (com confirmação e mínimo de uma folha),
  no grupo *Projeto e folhas* do painel.
- `EditableProject.novo_projeto()`, `delete_sheet()` e `duplicate_sheet()` (novos UUIDs de
  componente, terminal e condutor) com desfazer.

**Carimbo (title block)**
- A folha passa a desenhar um **carimbo no canto inferior direito** com nome do projeto,
  título da folha, número da folha, data, escala e assinatura da bancada.
- Opcional por parâmetro (`render_sheet(..., carimbo=False)`); entra no PDF exportado.

**Demonstração**
- `~/Downloads/FreeEletroTech_demo_v2.qet` — projeto criado pelo próprio editor: 2 folhas
  (Comando/Potência), 4 componentes com identificação, 2 condutores, conexões válidas;
  PDF com carimbo e CSV.

**Testes**
- 102 unitários (98 aprovados, 4 ignorados): novo projeto, excluir/duplicar folha, carimbo.
- Teste gráfico: projeto novo criado pela interface, 2 folhas, além de biblioteca,
  inserção, condutor, copiar/colar e arraste — **APROVADO**.

## 0.1.4 — 30/11/2026 — Grade pontilhada na folha

- Folha ganhou a **grade de pontos** de 10 unidades (auxílio de desenho, como no editor do
  QElectroTech), desenhada com linhas pontilhadas por `stroke-dasharray` — leve e compatível
  com o Qt e com o Inkscape.
- Caixa **“Grade pontilhada”** no painel liga/desliga a grade na hora.
- A grade é **auxílio de tela**: o PDF exportado continua limpo (igual à impressão do QET).
- Testes: 98 (94 aprovados, 4 ignorados); teste gráfico integral APROVADO.

## 0.1.3 — 30/11/2026 — Símbolo alinhado ao terminal (hotspot) e cliques seguros

- **Correção do desenho**: o símbolo era desenhado em `(x, y)` sem deslocar pelo hotspot, então
  aparecia deslocado em relação aos próprios terminais e aos fios — os pontos azuis estavam
  certos, o desenho é que estava fora de lugar. O grupo do símbolo agora usa
  `translate(x - hotspot_x, y - hotspot_y)`, coincidindo com terminais e condutores.
- **Cliques em itens obsoletos**: após atualizar a folha (inserir, colar, excluir), um clique em
  uma caixa antiga disparava `EditError: Componente inexistente` no Report View. O handler
  agora valida o índice e ignora o clique silenciosamente.
- Testes: 97 (93 aprovados, 4 ignorados); teste gráfico integral APROVADO.

## 0.1.2 — 30/11/2026 — Biblioteca visível e ferramenta de condutor intuitiva

**Causa da lista vazia (corrigida)**
- A biblioteca só era consultada quando o usuário digitava e pressionava Enter; `open_file`
  nunca a populava (a chamada anterior apontava para uma linha inexistente). Agora o painel
  lista **200 símbolos ao abrir** (ou ao criar a bancada), sem exigir pesquisa.
- O combo de categorias usava as 907 pastas brutas do QElectroTech; passou a mostrar
  **27 categorias navegáveis** (dois níveis: `10_electric › 10_allpole`).
- Lista com **miniaturas** (80 primeiras), **prévia ampliada** do símbolo selecionado,
  **contador** de resultados e mensagem clara quando a biblioteca não existe.
- Busca com sinônimos em português e sem acento (contator → 30, disjuntor → 79, motor → 120).

**Causa da dificuldade com condutores (corrigida)**
- O encaixe exigia acertar o terminal exato (25 unidades) sem qualquer pista visual.
  Agora: **bolinhas em todos os terminais**, tolerância de 40 unidades, **clique no corpo do
  símbolo** escolhe o terminal mais próximo (informado na barra de status), **linha elástica**
  acompanhando o cursor e ferramenta que permanece ativa para ligar vários pontos.

**Interface**
- Grupos **Desenho** (Inserir símbolo, Condutor) e **Edição** (Excluir, Duplicar, Copiar, Colar),
  com dicas nas ferramentas e modo ativo destacado.
- **Copiar/Colar** implementados no editor (`copy_component` / `paste_component`, novos UUIDs
  e IDs de terminal).

**Testes**
- 97 unitários (93 aprovados, 4 ignorados) incluindo copiar/colar.
- Teste gráfico: biblioteca com 200 itens ao abrir e 27 categorias, prévia elástica ativa,
  inserção 34→35, condutor 45→46 por clique no corpo, copiar/colar 35→36, arraste/desfazer/
  refazer e conexões válidas — **APROVADO**.

## 0.1.1 — 30/11/2026 — Ferramenta de condutor utilizável

- **Bolinhas em todos os terminais** ao ativar a ferramenta Condutor (visibilidade de onde clicar).
- Clique **no corpo do símbolo** também escolhe o terminal mais próximo — não é mais necessário
  acertar o ponto exato do terminal (tolerância de 40 unidades + fallback pelo símbolo).
- A ferramenta permanece ativa após criar um condutor, permitindo ligar vários em sequência;
  **Esc** encerra e limpa a origem.
- Busca da biblioteca com **sinônimos em português** (contator, disjuntor, motor, lampada,
  relé, borne, botoeira, fusível, terra, transformador, seccionadora) e comparação sem acento.
- Teste gráfico cobre: marcadores (94 na folha 9), condutor criado por clique no corpo do
  símbolo e inserção de símbolo pela interface.

## 0.1.0 — 30/11/2026 — Biblioteca, inserção, condutores e edição

**Frente A — Biblioteca de símbolos**
- Novo módulo `freeeletrotech/library.py`: indexa a biblioteca real do QElectroTech
  (`/usr/share/qelectrotech/elements`) sob demanda, com busca por nome/categoria e
  prévia SVG usando o mesmo renderizador do editor.
- Inserção de símbolo: a definição `.elmt` é **embutida** no `<collection>` do projeto
  e o elemento criado segue o formato real do QET (uuid, type `embed://`, x/y,
  orientation, z, `sequentialNumbers`, `terminals`, `inputs`, `dynamic_texts`).
- Terminais recebem **IDs únicos por folha**; nenhum símbolo é redesenhado à mão.

**Frente B — Condutores**
- `add_conductor` cria o condutor no modelo com os atributos reais do QET e roteamento
  **ortogonal**; recusa ligação duplicada, terminais iguais ou inexistentes.
- `delete_conductor` remove pelo índice, com desfazer.

**Frente C — Edição**
- `delete_component` (remove também os condutores ligados, informando quais),
  `duplicate_component` (novos UUIDs e novos IDs de terminais, deslocamento),
  `add_sheet`, `rename_sheet`, `set_identification`.
- Interface: painel **Biblioteca QElectroTech** (busca, lista, Inserir, Condutor),
  botões **Excluir/Duplicar**, atalhos **Esc** (cancelar), **Delete** (excluir),
  **Ctrl+D** (duplicar), inserção por clique na folha com alinhamento à grade.

**Testes**
- `tests/test_editing.py` (13 testes): inserção, unicidade de IDs, condutores
  (criação/duplicidade/exclusão), exclusão de componente com fios, duplicação,
  folhas, identificação, desfazer/refazer e salvar/reabrir.
- `tests_gui/test_drag_offscreen.py` ampliado: inserção e condutor **pela interface**
  (busca → inserir → clique → condutor), com capturas em `tests_gui/evidencias/`.
- Total: **96 testes (92 aprovados, 4 ignorados)** + teste gráfico APROVADO.

**Demonstração integrada**
- `~/Downloads/FreeEletroTech_demo_motor.qet` — 2 folhas, 4 componentes com identificação
  (-Q1, -K1, -H1, -M1), 2 condutores; PDF e CSV gerados pelo próprio editor.

**Pendências conhecidas**
- Abertura dos arquivos gerados na **interface do QElectroTech** não foi validada
  automaticamente (o QET não abriu por argumento nesta instalação e a automação da
  janela não completou). Validação feita por estrutura XML + leitor próprio.
- Gerenciamento de folhas e identificação existem na API, ainda sem botões na interface.
- Verificação elétrica de projeto (Frente D) e otimizações (Frente F) pendentes.

## 0.0.8 — 29/11/2026 — Inicialização sem `__file__` (correção do erro de startup)

- **Erro corrigido**: `During initialization the error "name '__file__' is not defined"`.
  O FreeCAD executa `InitGui.py` com **globais e locais separados** e **sem `__file__`**.
- A pasta da bancada passa a ser resolvida por `FreeCAD.getUserAppDataDir()/Mod/FreeEletroTech`
  (validando que contém `freeeletrotech/`), com `__file__` apenas como primeira tentativa.
- `InitGui.py` não usa mais funções nem compreensões de lista no nível do módulo — essas
  criam escopo próprio e não enxergam as variáveis locais do `exec` (foi a causa do
  segundo erro, `name '_pasta' is not defined`).
- O filtro de `sys.path` remove qualquer pasta cujo nome **comece** por `FreeEletroTech`
  (inclui `FreeEletroTech_backup_*`), força a instalação correta em `sys.path[0]` e descarta
  módulos `freeeletrotech*` já importados de outra pasta.
- Diagnóstico opcional: `UHRY_ELETRICA_DEBUG=1` grava `/tmp/freeeletrotech_initgui.txt`
  com a pasta resolvida e a confirmação de registro da bancada.
- Novo teste `tests/test_initgui_sem_file.py`: executa o `InitGui.py` exatamente como o
  FreeCAD (sem `__file__`, globais e locais separados) e exige registro da bancada,
  `sys.path[0]` correto e remoção de caminhos de backup.
- Validação real: marcador `pasta=.../Mod/FreeEletroTech` e `registrada=1`, ausência de erro
  no log do FreeCAD e bancada “FreeEletroTech” visível na janela real.
- Total: **83 testes (79 aprovados, 4 ignorados)**.

## 0.0.7 — 29/11/2026 — Causa raiz do arraste encontrada e corrigida

Dois defeitos impediam o arraste na interface real, nenhum deles no núcleo geométrico:

1. **Cópia antiga da bancada era carregada no lugar da atual.** O backup da v0.0.6 foi
   criado dentro de `Mod/`, e o FreeCAD registra toda pasta ali como bancada; o
   `import freeeletrotech` resolvia para o backup (v0.0.5c, que bloqueia mover componentes
   com fios). Resultado: a tela mostrava o editor, mas o código em execução era o antigo.
   *Correção*: backup movido para fora de `Mod/`; `InitGui.py` agora força a própria pasta
   no início do `sys.path` e remove cópias homônimas; a ativação imprime no Report View de
   qual arquivo o módulo foi carregado.
2. **O seletor de folhas não acompanhava a folha exibida.** `select_sheet` não atualizava
   `page_box`, então mover/rotacionar editava a **folha 0** enquanto outra folha estava na
   tela (o componente “não mexia”). *Correção*: sincronização do combo dentro de `select_sheet`.

- **Teste gráfico automatizado** (`tests_gui/test_drag_offscreen.py`): executa a bancada real
  num FreeCAD offscreen, com eventos de mouse via `QTest` (press → moves → release) sobre o
  `QGraphicsView`, e verifica modelo, desfazer, refazer e integridade das conexões.
  Resultado: **APROVADO** (posição muda, fios reconectados, conexões válidas).
- Evidências em `tests_gui/evidencias/` (antes, depois, após desfazer, após refazer).
- Testes unitários permanecem **80 (76 aprovados, 4 ignorados)**.

## 0.0.6 — 29/11/2026 — Edição com fios, moldura e exportação

- **Movimentação de componentes conectados**: o arraste deixa de ser bloqueado; os
  condutores ligados aos terminais são reconectados com traçado ortogonal, preservando
  a ponta fixa do fio e a posição dos demais componentes.
- **Rotação com fios**: girar 90° gira também as coordenadas dos terminais do elemento
  e reconecta os condutores, mantendo as ligações válidas.
- **Moldura da folha**: borda externa, colunas numeradas (topo/base), linhas com letras
  (laterais) e área útil em retângulo pontilhado, dimensionados por `cols/colsize/rows/rowsize`.
- **Correção crítica**: o namespace SVG registrado globalmente contaminava a raiz do
  `.qet` salvo (`<project xmlns="http://www.w3.org/2000/svg">`), o que impedia a abertura
  no QElectroTech. A serialização agora preserva o SVG embutido no carimbo com `xmlns`
  local e mantém a raiz do projeto limpa.
- **Exportação PDF vetorial** das folhas (linha de comando `project-pdf` e botão na bancada).
- **Lista de componentes em CSV** com folha, índice, símbolo e identificação
  (`project-bom` e botão na bancada).
- Testes: **80** (76 aprovados, 4 ignorados por dependerem de amostras externas), incluindo
  ida-e-volta em projeto real de 50 folhas/618 componentes e regressão de namespace.

## 0.0.5c — 27/10/2026 — Coordenadas precisas e Refazer (experimental)

- Adiciona **Posição X/Y…** para editar numericamente a posição de componentes sem fios conectados.
- Adiciona **Refazer** às ações de Desfazer, restaurando a posição, a orientação e os textos.
- Qualquer nova edição invalida o histórico de Refazer; o arquivo original permanece protegido.
- Mantém a folha central, última abertura automática e salvamento exclusivo de nova cópia `.qet`.
- Identifica a versão v0.0.5c no título do editor.
- Total: 69 testes automatizados, 65 aprovados e quatro ignorados por exigirem amostras externas (validar também no FreeCAD do usuário).

## 0.0.5b — 27/10/2026 — Folha de esquema na área central (experimental)

- O editor QET abre como janela de documento na área central do FreeCAD (QMdiArea).
- A folha usa a área de desenho completa em vez do painel lateral.
- O último `.qet` continua sendo carregado automaticamente.
- A janela é reutilizada nas próximas ativações da bancada.
- Não cria objeto TechDraw ou documento FCStd, e não altera arquivos originais.
- A interação gráfica depende de validação no FreeCAD 1.1.3 do usuário.

# Histórico de alterações — FreeEletroTech

## 0.0.5a — 27/10/2026 (correção de abertura automática)

- Ao selecionar a bancada, abre automaticamente o painel Editor QET.
- Reabre o último projeto `.qet` conhecido; se não houver, tenta o exemplo `industrial.qet`.
- Mantém o botão manual de abertura para selecionar outros projetos.
- Em falhas na inicialização do painel, imprime o erro detalhado no Report View do FreeCAD.
- Correção de inicialização da interface; edição ainda requer validação prática no FreeCAD 1.1.3.

## 0.0.5 — 27/10/2026 (primeira edição experimental)

- Abre automaticamente o último `.qet` utilizado ou o exemplo `industrial.qet` quando disponível.
- Seleção de componentes pelo mouse e pela lista, com destaque visual.
- Arraste e rotação de componentes **sem condutores conectados**.
- Edição de textos dinâmicos existentes; desfazer até 50 alterações.
- Gravação somente em novo arquivo `.qet`, sem sobrescrever o original nem arquivos existentes.
- Movimentação/rotação de componentes conectados bloqueada para não corromper ligações.
- Visualizador continua aproximado; sem criação de fios, componentes ou edição elétrica completa.
- 67 testes automatizados executados: 63 aprovados, 4 ignorados por falta de amostras locais.
- Interface Qt/FreeCAD ainda precisa de teste prático no FreeCAD 1.1.3 do usuário.

## 0.0.4 — 27/10/2026

- Primeira bancada instalável experimental para FreeCAD, independente da
  Direct e da Fábrica Uhry, com o comando **Abrir esquema QET**.
- Navegador de folhas em um painel Qt acoplável, com zoom, arraste e enquadramento.
- Renderização vetorial de símbolos embutidos no `.qet`, com translação,
  rotação, parte dos textos e reconstrução do percurso dos fios.
- Comando independente `project-preview` para gerar prévias SVG de folhas.
- Avisos específicos para estimativas, segmentos ajustados, textos e carimbos
  ainda sem fidelidade comprovada ao QElectroTech.
- Testes de cenas reais e sintéticas, registro da bancada e prevenção de
  sobrescrita; total ampliado para 62 testes automatizados aprovados.
- Interface no FreeCAD ainda pendente de validação prática pelo usuário.

## 0.0.3 — 27/10/2026

- Leitura independente e somente para inspeção de projetos `.qet`.
- Modelo de folhas, componentes, terminais, condutores e segmentos ordenados.
- Índices antigos de terminais e UUIDs podem identificar o mesmo terminal.
- Verificação de pontas de fios sem terminal e IDs duplicados por folha.
- Agrupamento de terminais conectados por fios explícitos dentro de uma folha,
  sem inferir continuidade em cruzamentos ou referências externas.
- Novo comando `project-audit`, com relatório JSON sem alterações na origem.
- Validação com `industrial.qet` (50 folhas, 671 condutores) e
  `Habitat-Unifilaire.qet` (uma folha, 32 condutores).
- Matriz ampliada para 51 testes automatizados aprovados.

## 0.0.2 — 27/10/2026

- Suporte a prévias SVG de arcos QET, respeitando ângulo inicial, direção,
  amplitude e o sentido positivo do sistema de coordenadas do Qt.
- Arcos de volta completa são divididos em dois segmentos SVG.
- Aceitação de comprimentos nulos e negativos no XML, preservando o arquivo
  original sem modificar seus atributos.
- Normalização de retângulos, elipses e círculos para uma área SVG válida;
  formas degeneradas são representadas aproximadamente e registram aviso.
- Correção da renderização de preenchimento com cores explícitas, como verde.
- Auditoria ampliada com `avisos_de_aproximacao_visual`, sem confundir
  importação estrutural com fidelidade de desenho.
- Matriz local: 17 arquivos QET reais analisados; 36 testes aprovados.
- Os arquivos reais de terceiros **não** foram incluídos no pacote distribuído.

## 0.0.1 — 27/10/2026

- Leitor independente de arquivos XML `.elmt`.
- Extração de metadados, traduções, geometria e terminais.
- Prévia SVG inicial; auditoria recursiva de bibliotecas; testes automatizados.
- Amostra inicial: 15 símbolos reais e 42 terminais.

