---
name: scan2book
description: >
  Converte livro escaneado em página dupla (PDF sem camada de texto) em EPUB e
  PDF legíveis, com o texto conferido contra as imagens: corta na dobra,
  normaliza a iluminação, faz OCR de meia-página, reconstrói parágrafos e
  títulos, limpa ruído em duas camadas e valida tudo. Use quando o usuário
  pedir para "OCRizar/digitalizar um livro escaneado", "converter PDF
  escaneado em EPUB", "transformar scan em ebook", "arrumar o OCR desse
  livro", "esse PDF não tem texto, não consigo copiar" ou "ler no Kindle um
  livro que só tenho em scan". Não use para PDF que já tem camada de texto
  (basta pdftotext) nem para OCR de documento avulso de uma ou duas páginas.
license: MIT
compatibility: >
  Linux ou macOS com Python 3.11+ (tomllib), tesseract 5 + modelo do idioma,
  poppler (pdftoppm, pdfunite, pdfinfo), aspell com dicionário do idioma,
  pandoc 3; tectonic só para o PDF em LaTeX. wordfreq (no venv) apenas para o
  reparo estatístico.
metadata:
  version: "1.0.0"
  last-verified: "2026-12-14"
allowed-tools: Bash(python3:*) Bash(pdftoppm:*) Bash(pdftotext:*) Bash(pdfinfo:*) Bash(pdfimages:*) Bash(tesseract:*) Bash(aspell:*) Bash(pandoc:*) Bash(tectonic:*) Bash(pdfunite:*) Bash(epubcheck:*) Bash(venv/bin/python:*) Bash(venv/bin/pip:*)
---

# scan2book — livro escaneado em página dupla → EPUB e PDF

O gargalo deste trabalho **não é o OCR**: é a verificação. Um texto que parece
certo e troca `daime` por `andaime` estraga a leitura, e nenhum corretor
ortográfico pega isso. O fluxo abaixo é desenhado para produzir um texto
conferido, não um texto rápido.

Os comandos são relativos a dois diretórios:

```bash
SKILL=/caminho/para/scan2book    # esta skill
LIVRO=~/livros/meu-livro         # diretório de trabalho, um por livro
```

`$LIVRO` é onde ficam `livro.toml`, `pages/`, `tsv/`, `out/` e `build/`. Todo
comando de `scan2book.py` roda de dentro de `$LIVRO`.

## Contrato (não negociável)

1. **O scan é a fonte da verdade.** Toda correção se confere na imagem da
   página. Aspell e frequência de dicionário são indício, nunca prova.
2. **Nunca OCRizar a folha inteira.** Uma página do livro por imagem; a folha
   com duas páginas faz o tesseract intercalar as colunas.
3. **Título de capítulo vem do sumário impresso**, digitado, nunca do OCR.
4. **Um capítulo por vez**, com pausa para revisão. O usuário continua em
   outra sessão se quiser.
5. **Nenhum texto do livro vai para repositório, issue ou serviço externo.**
   A ferramenta é livre; a obra não.
6. **Progresso visível**: antes de começar, diga o tempo estimado; durante,
   mantenha `progress.txt` atualizado para o usuário acompanhar.
7. **Nada longo em foreground sem timeout.** Render e OCR têm etapas de
   minutos: use timeout generoso e nunca mate o próprio shell.
8. **`text` reescreve `out/`.** Correção que precisa sobreviver a um novo OCR
   mora em `patches_capN.py`, não no `.md`.

## Fluxo

### 0. Preflight — inventário antes de prometer prazo

```bash
pdfinfo "$PDF" | grep -E "Pages|Page size"
pdftotext -f 1 -l 3 "$PDF" - | head -20     # vazio = scan puro
pdfimages -list "$PDF" | head -5            # uma imagem por folha? duas?
```

Decida e **escreva para o usuário**:

| Constatação | Consequência |
|---|---|
| `pdftotext` devolve texto | **pare**: não é caso desta skill, use `pdftotext` |
| Duas páginas por folha | `spec` com `L`/`R` (o caso normal) |
| Algumas folhas isoladas (rosto, ficha) | `spec` daquelas páginas sem `L`/`R` |
| Idioma diferente de português | `idioma` no `livro.toml` e mapa `ASPELL` em `scripts/` |

Estimativa para dizer na largada, com 4 workers: **render ~2 min por 100
páginas**; **OCR segundos por capítulo**; **revisão manual 10–20 min por
capítulo**. Um livro de 200 páginas revisado com cuidado leva em torno de
2 h — e é a revisão que domina, não a máquina.

Pronto quando: você sabe o número de páginas, se é duas-por-folha, o idioma, e
o usuário ouviu a estimativa.

### 1. Criar o projeto e mapear as páginas

```bash
mkdir -p "$LIVRO" && cd "$LIVRO"
python3 "$SKILL/scripts/scan2book.py" init      # cria livro.toml
```

Edite `livro.toml`: caminho do PDF, `paginas`, `idioma`, e um `[[bloco]]` por
capítulo, na ordem final do livro.

```toml
[[bloco]]
nome   = "prefacio"
titulo = "Prefácio"
spec   = "4R,6,7,8,9L"
```

`spec` é o mapa de metades: `4R` = metade direita da página 4 do PDF, `9L` =
metade esquerda, `6` = as duas metades (esquerda e depois direita).

**Como descobrir o mapa sem adivinhar:** abra 3 imagens (`PDF 2, 5, 9`), veja
onde começa o capítulo e confira o número impresso no pé. O fólio segue
`esquerda = 2·página − 4` e `direita = 2·página − 3`; se não seguir, ajuste
`folio_esq`/`folio_dir`. Confira o início de cada capítulo no sumário impresso,
não no OCR.

Pronto quando: `status` lista todos os blocos e nenhum `spec` aponta para
página fora do PDF.

### 2. Rasterizar (uma vez por livro)

```bash
python3 "$SKILL/scripts/scan2book.py" render --workers 4
```

300 dpi, escala de cinza. Saída em `pages/p-NNN.png`. Não repita sem motivo:
leva minutos e ocupa centenas de MB.

Pronto quando: `status` mostra `png N/N` em todos os blocos.

### 3. OCR

```bash
python3 "$SKILL/scripts/scan2book.py" ocr            # todos
python3 "$SKILL/scripts/scan2book.py" ocr cap1 cap2  # por capítulo
```

Cada metade vira um `.tsv`; o que já existe é pulado, então pode parar e
retomar. Acompanhe de outro terminal com `watch -n1 cat progress.txt`.

O que o script já faz e **não se deve "melhorar" sem motivo**: detecção da
dobra pelo perfil de tinta, normalização de iluminação (`a − blur(40) + 210`),
`--psm 3`, `OMP_THREAD_LIMIT=1` (sem isso, 4 processos ficam 10× mais lentos),
saída TSV.

Pronto quando: `status` mostra `ocr` completo em todos os blocos.

### 4. Montar o texto

```bash
python3 "$SKILL/scripts/scan2book.py" text cap1
# out/03-cap1.md · 3743 palavras · 84 suspeitas
```

O `.md` sai com `#` no capítulo, `##` nas seções detectadas, e comentários
invisíveis de origem (`<!-- PDF 80L · f. 156 -->`). **Não apague esses
comentários**: eles são o atalho para a imagem quando uma palavra parecer
errada.

Pronto quando: cada bloco tem seu `out/NN-nome.md` e a contagem de palavras é
plausível para o número de páginas (≈ 300–350 palavras por página de livro).

### 5. Limpeza automática

```bash
cp "$SKILL/exemplos/regras.toml" .
python3 "$SKILL/scripts/scan2book.py" clean cap1
```

Roda as regras genéricas (ruído de lombada, comentário colado, lixo no fim da
linha, `!` por `l`, CAIXA no meio da palavra, hífen, parágrafo cortado pela
página) e as regras do livro em `regras.toml`. O original fica em
`out/NN-nome.md.raw`.

`regras.toml` é **por livro**, e só recebe o que se repete: grafia que o OCR
erra sempre, nome próprio que o aspell não conhece. Correção de frase isolada
não vira regra — vai para o `.md` ou para `patches_capN.py`.

Pronto quando: a lista de suspeitas do aspell tem só nomes próprios, siglas e
estrangeirismos (ou você já sabe por que cada item está ali).

### 6. Reparo de palavra truncada

```bash
venv/bin/python "$SKILL/scripts/reparar.py" out/03-cap1.md --dry
```

Leia a lista **antes** de aplicar: o reparo troca a palavra truncada pela
candidata mais frequente que termina igual, e às vezes acerta o final errado
(`santo daime` → `santo andaime`). Aplicado, roda de novo com `--dry` para
conferir que não sobrou nada.

```bash
venv/bin/python "$SKILL/scripts/reparar.py" out/03-cap1.md
```

Pronto quando: cada troca listada foi aceita ou revertida com consciência.

### 7. Revisão manual — a etapa que decide a qualidade

Abra a imagem da página (`pages/p-080.png`) ao lado do `.md` e leia. O ciclo é
sempre o mesmo: **suspeita → imagem → correção**.

O que se corrige, e onde:

| Achado | Onde corrige |
|---|---|
| Palavra errada, trocada por outra válida | no `.md` |
| Erro que volta se o capítulo for reprocessado | `patches_capN.py` |
| Título de seção quebrado | `##` no `.md` ou no patch |
| Tabela | transcrever à mão, olhando a imagem |
| Gráfico sem rótulo de dados | recortar da página e embutir como figura |
| Referências | transcrever o bloco inteiro à mão |

```bash
python3 "$SKILL/scripts/patches.py" out/03-cap1.md patches_cap1.py
```

O runner avisa `NÃO ENCONTRADO` quando o texto mudou e o patch envelheceu — é
sinal para reescrever o patch, não para ignorar.

Regras de conteúdo: **o livro impresso manda**. Erro do autor (`alteritário`,
nomes de corrente religiosa fora do dicionário) fica como está. Você transcreve,
não edita.

Pronto quando: o capítulo foi lido inteiro contra as imagens; toda tabela
existe como tabela; toda figura existe como figura; as Referências estão
completas.

**Pare aqui e mostre o capítulo ao usuário** antes de seguir para o próximo —
a não ser que ele tenha pedido o livro inteiro de uma vez.

### 8. Montar EPUB e PDF

```bash
cp capa.jpg "$LIVRO/build/"          # a capa é a imagem da capa, nunca texto
python3 "$SKILL/scripts/montar.py" all
```

Saídas em `build/`: `livro.md` (com comentários de página), `livro-pdf.md`
(sem), `<Título>.epub` e `<Título>.pdf`. O EPUB passa pelo `epubcheck` se ele
existir. O PDF sai em Letter, com capa, sumário de 2 níveis e tabelas reais.

Estrutura correta no sumário: `#` só para capítulo; `Referências`,
`Introdução`, `Considerações finais` e a ficha catalográfica são `##`.

Pronto quando: `epubcheck` sem erro, PDF abre, e a contagem de páginas do PDF é
compatível com o livro.

### 9. Verificação final

```bash
cd "$LIVRO/build"
epubcheck *.epub | tail -3
pdftoppm -r 80 -png -f 1 -l 3 *.pdf /tmp/checagem   # capa, rosto, sumário
```

Confira, nesta ordem:

1. capa é a imagem do livro;
2. sumário tem todos os capítulos, na ordem do impresso;
3. ficha catalográfica presente (se o livro tem);
4. uma página de cada terço do livro renderizada e legível;
5. tabelas e figuras no lugar, sem texto por cima;
6. Referências completas no fim de cada capítulo que tem.

Só então entregue, dizendo onde estão os três arquivos e **o que você corrigiu**
que divergia do impresso.

## Critérios de aceite

- [ ] texto revisado contra as imagens, capítulo por capítulo
- [ ] títulos conferidos no sumário impresso
- [ ] nenhuma tabela em imagem; nenhum gráfico virou texto
- [ ] referências completas
- [ ] `epubcheck` sem erro
- [ ] PDF com capa, sumário e paginação
- [ ] comentários de página preservados no `.md`
- [ ] nenhum texto do livro em repositório ou serviço externo

## Quando algo dá errado

`references/armadilhas.md` é uma tabela sintoma → causa → solução com os casos
reais (colunas intercaladas, `letter undefined`, imagem não encontrada no
tectonic, capa que não preenche a página, patch desfeito por regra global).

O método completo, com o porquê de cada decisão e os números de um livro real,
está em `references/procedimento.md`.

## Arquivos

| Caminho | O que é |
|---|---|
| `scripts/scan2book.py` | `init` · `render` · `ocr` · `text` · `clean` · `status` · `doctor` |
| `scripts/montar.py` | `book` · `epub` · `pdf` · `all` |
| `scripts/limpar.py` | regras genéricas de limpeza |
| `scripts/reparar.py` | reparo por frequência de dicionário |
| `scripts/patches.py` | aplica patches de capítulo e reporta os vencidos |
| `assets/header.tex` | ajustes de LaTeX (tabelas, microtipografia) |
| `exemplos/` | `livro.toml`, `regras.toml`, `patches_cap1.py` como modelo |
