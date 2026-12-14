# Procedimento completo

Este é o roteiro que produziu, a partir de um PDF escaneado sem camada de
texto, um EPUB e um PDF de 113 páginas com 0 erros no `epubcheck`. O livro
usado como cobaia foi *O Ensino Religioso na BNCC* (Vozes, 2020): 224 páginas
impressas, digitalizadas **duas por página de PDF**, 109 páginas de PDF.

A ordem abaixo é a ordem de execução. Cada passo só depende do anterior.

---

## 0. Entender o material antes de rodar nada

```bash
pdfinfo livro.pdf            # páginas, tamanho, se tem texto
pdftotext -f 1 -l 3 livro.pdf -   # se sair vazio: é scan puro
pdffonts livro.pdf           # fontes embutidas? (scan não tem)
```

O que define a estratégia:

| Sintoma | Consequência |
|---|---|
| `pdftotext` devolve nada | OCR obrigatório, não há atalho |
| Duas páginas por folha | cortar na dobra antes de qualquer OCR |
| Página de rosto e ficha em página isolada | o mapa de páginas não é 2×N uniforme |
| Sumário impresso | é a fonte da verdade para títulos e ordem dos capítulos |

**Imprima o sumário e confira os títulos na imagem.** O OCR erra títulos de
forma criativa (`Base Na-. Cional Comum`), e o sumário é o único lugar onde o
texto está grande e limpo. Título de capítulo não se conserta depois: ele vira
entrada do sumário do EPUB.

---

## 1. Rasterizar

```bash
pdftoppm -r 300 -gray -png livro.pdf pages/p
```

- **300 dpi é o ponto doce.** 200 dpi perde o acento em corpo pequeno; 400 dpi
  dobra o tempo e o tesseract não fica melhor.
- **Escala de cinza**, não colorido: menos ruído de JPEG e metade do tamanho.
- 4 processos em paralelo, cada um com um intervalo contíguo de páginas
  (`-f`/`-l`), não intercalado — o `pdftoppm` reusa o decoder entre páginas
  vizinhas.

109 páginas → 2 min 14 s e 277 MB de PNG.

---

## 2. Achar a dobra (spine)

Cada folha tem duas páginas e, entre elas, uma sombra escura. Cortar no meio
geométrico (`W/2`) erra em 30–60 px em quase toda folha, e o erro come texto
de um lado ou deixa a sombra do outro.

O detector usa o **perfil vertical de tinta**:

1. binariza (`255 − cinza > 60`);
2. soma por coluna → um vetor de altura `W`;
3. olha só a faixa central (38%–52% da largura);
4. acha a **maior sequência de colunas com menos de 40 pixels de tinta**.

Se não achar nada (folha sem sombra), cai para `0,434·W` — a proporção áurea
da lombada, que é onde a dobra cai na maioria dos livros A5/B5 abertos.

Da metade esquerda usa-se até a dobra; da direita, a partir de `dobra + 18 px`
(descarta o borrão da sombra).

```toml
[layout]
corte_dobra = 18
dobra = 0     # 0 = detectar; valor fixo em px força
```

**Por que metade por vez e não a folha inteira?** Com `--psm 3` (análise
automática de layout), o tesseract decide que aquilo é uma tabela de duas
colunas e intercala as linhas das duas páginas. Foi o primeiro erro grande do
projeto. Uma página do livro por imagem resolve de vez.

---

## 3. Normalizar a iluminação

Scan de livro aberto tem vinheta e sombra de lombada. O tesseract lê o degrade
como se fosse texto e **come as primeiras letras** das palavras que encostam
na sombra: `religiosos` → `igiosos`, `religião` → `ligião`.

Antes de chamar o tesseract, cada metade passa por uma subtração de fundo:

```python
a    = imagem.convert("L")                      # float32
fundo = imagem.filter(GaussianBlur(40))         # float32
saida = clip(a - fundo + 210, 0, 255)
```

O borrão grande estima a iluminação local; subtrair deixa o papel branco
uniforme e o texto preto uniforme. `+210` recentraliza o histograma. Foi a
mudança que mais reduziu erro no projeto inteiro — sozinha, resolveu a maior
parte das palavras truncadas.

---

## 4. OCR

```bash
OMP_THREAD_LIMIT=1 tesseract metade.png tsv/p-006L -l por --dpi 300 --psm 3 tsv
```

- `-l por` — modelo de português (o `por` do tesseract 5 é bom em acentos e
  ç; o `eng` erra tudo que é diacrítico).
- `--psm 3` — página inteira com layout automático. **Não** use `--psm 6`
  (bloco único): perde a noção de parágrafo e junta tudo.
- `--dpi 300` — informa a resolução real, ajuda no cálculo de altura de linha.
- **`OMP_THREAD_LIMIT=1`** — o detalhe que não está em tutorial nenhum.
  O tesseract usa OpenMP; com 4 processos em paralelo, cada um abre N threads
  e o tempo de OCR sobe **10×** por contenção. Uma thread por processo é o
  ótimo em máquina de 4–8 núcleos.
- Saída em **TSV**, não em texto: você precisa das coordenadas de cada palavra
  para reconstruir parágrafo, título e coluna.

O pipeline salva o TSV e **pula a metade que já existe** — dá para parar,
corrigir e retomar.

---

## 5. Reconstruir o texto a partir do TSV

O TSV do tesseract dá palavra, linha, bloco e caixa. A montagem é:

1. **Agrupar por `(bloco, par, linha)`** e ordenar por `x`.
2. **Detectar parágrafo** por três sinais, em ordem:
   - espaço vertical entre linhas maior que `0,62 × altura mediana`;
   - linha indentada em relação à anterior (`x0` maior que ~1 altura);
   - mudança de bloco/parágrafo no TSV.
3. **Descartar lixo**: linha com menos de 3 letras, número isolado (fólio),
   as 3 primeiras linhas em caixa alta (cabeçalho corrente).
4. **Título de seção** (vira `##`): linha com altura > 1,12× a mediana, largura
   menor que 75% da coluna, OU linha numerada curta (`3.1 Título`) que não
   termina em vírgula.
5. **Juntar linhas** com espaço; hífen no fim vira marcador e é decidido no
   passo seguinte.
6. **Hífen**: testa as duas formas no aspell. Se `político-pedagógica` é válida
   e `políticopedagógica` não, o hífen é real. Se só a colada é válida, era
   quebra de linha. Se as duas são válidas, mantém o hífen (mais conservador).
7. **Comentário de página invisível**: `<!-- PDF 9R · f. 14 -->` antes de cada
   metade. No EPUB/PDF ele desaparece, mas fica no `.md` para você voltar à
   imagem quando desconfiar de uma palavra.

O mapeamento fólio ↔ página do PDF, verificado abrindo as imagens:

```
fólio da metade esquerda = 2 · página_pdf − 4
fólio da metade direita  = 2 · página_pdf − 3
```

---

## 6. Limpeza em duas camadas

### 6.1 Regras genéricas (código)

Defeitos que qualquer scan produz, em `scripts/limpar.py`:

| Defeito | Exemplo | Correção |
|---|---|---|
| Lombada lida como letras soltas | `VT am P om o M R A a A` | descarta bloco de tokens de 1–2 letras |
| Comentário colado no parágrafo | `<!-- f. 5 -->texto` | separa em parágrafos |
| Lixo no fim da linha | `… religioso, ã: ' 11` | corta cauda com ≤3 letras e dígito |
| `!` no lugar de `l` | `gera!`, `Infanti!` | valida `geral`/`Infantil` no aspell |
| CAIXA no meio da palavra | `ReligioSo`, `CUrsos` | valida a forma no aspell |
| Maiúscula depois de ponto | `... final. e então` | sobe a inicial |
| Linha solta no meio do parágrafo | quebra simples | vira espaço |
| Parágrafo cortado pela página | termina sem pontuação, continua minúsculo | junta atravessando o comentário |

### 6.2 Regras do livro (`regras.toml`)

O que só vale para aquele volume fica em TOML, não em código:

```toml
[palavras]
"religtoso" = "religioso"

[[regex]]
pat = '(?i)\bEnsino Relígioso\b'
rep = 'Ensino Religioso'

manter = ["bncc", "cne", "mec"]      # corretas, mas fora do dicionário
```

**A ordem importa.** Regra de maiúscula antes da de minúscula, senão a segunda
desfaz a primeira. Por isso `regex` é uma lista de tabelas, não uma tabela.

**Não coloque correção de frase única aqui.** Frase isolada se corrige no
`.md`, com os olhos na imagem. Regra é para o que se repete.

---

## 7. Reparo estatístico das palavras truncadas

O que sobrou do passo 3 ainda tem cara de palavra pela metade. `scripts/reparar.py`:

1. toda forma que o aspell não conhece é candidata;
2. busca no `wordfreq` (lista de frequência do português, 400 mil palavras)
   as que **terminam** com a candidata e têm 1–3 letras a mais;
3. aceita só quando há **um** candidato com frequência plausível (`zipf ≥ 2,5`);
4. nunca mexe em maiúsculas, siglas, itálico nem no bloco de Referências.

Isso conserta `igiosos → religiosos`, `ligião → religião`, `erapa → etapa`.
E **também erra**: no nosso caso produziu `santo andaime` (por `santo daime`)
e `sociedades nenhumanas`. Por isso o script imprime cada troca e o certo é
conferir a lista contra a imagem antes de seguir. Duas correções erradas foram
revertidas na mão.

---

## 8. Correção manual, capítulo por capítulo

Esta é a parte que consome tempo — e não tem como automatizar.

O ciclo é: **abrir a imagem da página ao lado do `.md`, ler, corrigir**.

Na prática, a correção se organiza em dois lugares:

- **No `.md`** — erro único (`Inclu-#* siva` → `Inclusiva`), tabela, título.
- **Em `patches_capN.py`** — o que precisa sobreviver a uma nova rodada de
  `text`/`clean`. Um patch é `(trecho_exato, substituto)`; se o trecho não for
  encontrado, o script avisa `NÃO ENCONTRADO` em vez de falhar em silêncio.

Duas armadilhas de ordem, que custaram retrabalho:

1. **Regra global roda depois do patch e desfaz o patch.** Havia uma regra
   "vírgula no fim de parágrafo → ponto final". Ela transformava
   `De acordo com Reis,` (fim de parágrafo de verdade) em `Reis.` **depois**
   do patch que a tinha criado. Solução: aplicar a regra **antes** dos patches
   do capítulo.
2. **Corrigir o `.md` e rebuildar por cima.** `text` reescreve o arquivo do
   zero. Depois de qualquer re-OCR, os patches precisam rodar de novo — e é
   por isso que eles ficam em arquivo, versionados.

Tabelas: transcrever à mão, olhando a imagem. OCR de tabela com célula vazia é
inútil (o tesseract inventa coluna). Gráfico sem rótulo de dados: recortar a
imagem da página e embutir como figura.

---

## 9. Verificação

Três filtros, do mais barato ao mais caro:

1. **Aspell** — lista de formas desconhecidas por capítulo. Nomes próprios e
   siglas dominam a lista; o que sobra depois de removê-los é suspeito de
   verdade.
2. **Leitura assistida** — abrir a imagem da página e ler junto com o texto.
   É o único jeito de pegar troca de palavra por outra palavra válida
   (`Aprender` ↔ `Aprender`, `Daime` ↔ `Andaime`).
3. **Conferência de estrutura** — título de capítulo contra o sumário
   impresso; número de seções; presença de todas as Referências.

Sinais de que uma palavra é erro do livro, não do OCR: aparece igual em duas
páginas diferentes e o aspell a conhece (`alteritário`, `ortodoxismo`,
`debutária`). Nesses casos, **mantenha** — o trabalho é transcrever, não
editar o autor.

---

## 10. Montagem: EPUB e PDF

### EPUB

```bash
pandoc livro.md -o livro.epub --toc --toc-depth=2 --split-level=1 \
  --epub-cover-image=capa.jpg --metadata lang=pt-BR \
  --metadata title="..." --metadata author="..."
epubcheck livro.epub
```

- **Sumário com `--toc-depth=2`**: capítulo (`#`) e seção (`##`). `##` para
  `Referências`, `Introdução` e `Considerações finais` — elas não são
  capítulos, e um sumário que as trata como tal mente sobre a estrutura.
- **Capa é imagem**, nunca texto: a capa escaneada é a capa.
- `--split-level=1` gera um XHTML por capítulo (KOReader abre rápido, e o
  sumário do aparelho funciona).
- A ficha catalográfica entra como primeiro bloco, com nível 2, para aparecer
  no sumário sem virar "capítulo 1".

### PDF

```bash
pandoc livro-pdf.md -o corpo.pdf --pdf-engine=tectonic \
  --toc --toc-depth=2 --top-level-division=chapter \
  -V documentclass=book -V mainfont="Liberation Serif" -V fontsize=11pt \
  -V geometry:margin=2.5cm -V geometry:paper=letterpaper \
  --include-in-header=header.tex
pdfunite capa.pdf corpo.pdf livro.pdf
```

Quatro coisas que só se aprende apanhando:

1. **`tectonic` no lugar de `xelatex`/`lualatex`.** Nesta máquina o formato
   do XeTeX não estava compilado e o `lualatex` quebrava em
   `lualatex-math.sty` + fonte LM. O `tectonic` baixa só o que precisa e
   compila; é a opção mais reprodutível.
2. **Imagem com caminho absoluto.** O tectonic compila num diretório
   temporário: caminho relativo no `.tex` = imagem não encontrada.
3. **Imagem em LaTeX cru, sem flutuação** —
   `\begin{center}\includegraphics[width=0.88\textwidth]{...}\end{center}`.
   Com figura flutuante, o texto sobe por cima do gráfico.
4. **Capa como página PDF separada.** `\includegraphics[width=\textwidth,
   height=\textheight,keepaspectratio]` numa `titlepage` não preenche a folha
   e ainda cria página fantasma. Gerar uma página Letter em branco com a
   imagem centralizada (Pillow) e unir com `pdfunite` é previsível.

### Tabelas

Tabela de 5 colunas estoura a margem em Letter com 11 pt. O que resolveu:

```latex
\AtBeginEnvironment{longtable}{\footnotesize}
\renewcommand{\arraystretch}{1.15}
```

E, no markdown, dar largura proporcional às colunas (`|---|------|----|`). Sem
isso, o pandoc distribui igual e a coluna de texto longo esmaga as outras.

---

## 11. Números do projeto

| Etapa | Custo |
|---|---|
| Rasterização (109 páginas, 300 dpi) | 2 min 14 s · 277 MB |
| OCR (218 metades, 4 processos) | segundos por capítulo |
| Limpeza automática | instantânea |
| Correção manual (9 capítulos + prefácio) | ~2 h de leitura |
| Resultado | 46.683 palavras · 113 páginas · EPUB 574 KB · PDF 900 KB |
| `epubcheck` | 0 erros, 0 advertências |

---

## 12. O que eu faria diferente

- **Fixaria a dobra por livro**, não por página: a variação entre folhas é
  pequena e uma dobra fixa evita o detector escolher uma coluna de texto
  quando a sombra é fraca.
- **Rodaria o `reparar.py` só no fim**, com a lista revisada de uma vez. Rodar
  por capítulo e revisar cada saída custa mais atenção do que parece.
- **Guardaria o TSV com confiança por palavra** para priorizar a leitura: linha
  com confiança média baixa primeiro. O TSV já tem esse campo, o pipeline não
  usa.
- **Título de capítulo nunca do OCR**: sempre do sumário impresso, digitado.
