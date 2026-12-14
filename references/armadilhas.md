# Armadilhas

Cada linha é um problema que apareceu de verdade, com o sintoma exato. Serve
para reconhecer rápido quando reaparecer — em outro livro.

## Scan e rasterização

| Sintoma | Causa | Solução |
|---|---|---|
| Texto de uma página invade a outra | corte no meio geométrico (`W/2`) | detectar a dobra pelo perfil de tinta (passo 2) |
| Duas colunas intercaladas no texto | tesseract recebeu a folha com as duas páginas | OCR de meia-página por vez |
| Palavras começando faltando letra | sombra da lombada na borda | normalizar iluminação (`a − blur(40) + 210`) |
| Página repetida no meio do livro | o scan traz duas digitalizações da mesma folha | comparar as imagens e manter a de melhor qualidade |
| Acentos virando `?`/lixo | 200 dpi em corpo pequeno | 300 dpi, escala de cinza |

## OCR

| Sintoma | Causa | Solução |
|---|---|---|
| OCR 10× mais lento com 4 processos | OpenMP: cada tesseract abre várias threads | `OMP_THREAD_LIMIT=1` |
| Parágrafos virando um bloco só | `--psm 6` | `--psm 3` |
| Sem coordenadas para montar parágrafo | saída em texto puro | saída `tsv` |
| Linha de título virando parágrafo | heurística só de altura | somar largura < 75% da coluna e padrão `3.1 Título` |
| Hífen no fim de toda linha | junção ingênua | decidir hífen testando as duas formas no aspell |
| Capítulo inteiro refeito sem necessidade | sem cache | pular metade cujo `.tsv` já existe |

## Texto e correção

| Sintoma | Causa | Solução |
|---|---|---|
| Correção que "volta" sozinha | regra global roda depois do patch | regra antes, patch depois |
| Patch aplicado em silêncio errado | `str.replace` sem conferir | avisar `NÃO ENCONTRADO` |
| Palavra vira outra palavra válida | reparo estatístico | imprimir cada troca e conferir na imagem |
| `santo daime` → `santo andaime` | idem | revisar lista, reverter no patch |
| Referências com iniciais faltando | ficam na borda da lombada | transcrever à mão o bloco inteiro |
| Nome próprio corrigido pelo aspell | dicionário não conhece | lista `manter` no `regras.toml` |
| Erro do autor "corrigido" | excesso de zelo | livro impresso manda: transcrever, não editar |

## Markdown e pandoc

| Sintoma | Causa | Solução |
|---|---|---|
| `<br>` aparece literal no EPUB | HTML inválido em XHTML | usar `<br/>` |
| Cabeçalho virou texto do parágrafo | falta linha em branco antes de `##` | normalizar quebras antes de montar |
| Sumário com itens duplicados / id repetido | dois títulos iguais no mesmo capítulo | títulos únicos (ou `{#id}` explícito) |
| Ficha catalográfica virou "capítulo 1" | `#` no bloco | `##` no bloco, `#` só para capítulo |
| Tabela estourando a margem | colunas de largura igual | larguras proporcionais + `\footnotesize` |

## PDF (LaTeX)

| Sintoma | Causa | Solução |
|---|---|---|
| `lualatex` morre em `lualatex-math.sty` | instalação incompleta de TeX Live | usar `tectonic` |
| `fontspec` não acha `lmroman10-regular` | formato/fonte do sistema inconsistente | fonte do sistema (`Liberation Serif`) |
| `Package keyval Error: letter undefined` | `geometry:paper=letter` | `geometry:paper=letterpaper` |
| Imagem não encontrada | tectonic compila em diretório temporário | caminho absoluto no `.tex` |
| Texto por cima do gráfico | figura flutuante | `\begin{center}\includegraphics…\end{center}` |
| Capa não preenche a página | `keepaspectratio` em `titlepage` | gerar a página de capa à parte e unir com `pdfunite` |
| Página fantasma antes da capa | `\frontmatter`/`titlepage` do `book` | capa como PDF separado |
| Sumário sem numeração de página | `--toc` sem `--top-level-division=chapter` | passar a opção |
| Palavras não hifenizadas em português | falta `babel` | `-V lang=pt-BR -V babel-lang=portuguese` |

## EPUB

| Sintoma | Causa | Solução |
|---|---|---|
| Kindle não mostra a capa | capa não declarada | `--epub-cover-image` |
| Capa como texto | capa sintetizada a partir do título | sempre imagem |
| Abre lento no KOReader | um XHTML gigante | `--split-level=1` |
| `epubcheck` reclama de namespace | HTML sem XHTML | deixar o pandoc gerar, sem editar à mão |
| Sumário do aparelho sem as seções | `--toc-depth=1` | `--toc-depth=2` |
