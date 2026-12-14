#!/usr/bin/env python3
"""Limpeza do texto saído do OCR.

Duas camadas:

1. **Genéricas** (este arquivo) — defeitos que qualquer scan produz: ruído de
   letras soltas na sombra da lombada, comentário de página colado no
   parágrafo, lixo de fígado no fim da linha, `!` no lugar de `l`, hífen
   quebrado, CAIXA alta trocada no meio da palavra, linha solta no meio do
   parágrafo.

2. **Do livro** (`regras.toml`) — o que só vale para aquele volume:
   grafias erradas recorrentes, nomes próprios que o aspell não conhece,
   trechos que o OCR comeu.

As regras específicas ficam em TOML justamente para não virar código:

    [palavras]
    "religtoso" = "religioso"

    [[regex]]            # em ordem
    pat = '(?i)\\bEnsino Relígioso\\b'
    rep = 'Ensino Religioso'

    manter = ["bncc", "cne", "mec"]   # aceitas mesmo fora do dicionário

Uso:
    python3 scripts/limpar.py out/02-cap1.md regras.toml
"""
import re
import subprocess
import sys

ASPELL = {"por": "pt_BR", "eng": "en_US", "spa": "es_ES",
          "fra": "fr_FR", "deu": "de_DE", "ita": "it_IT"}


def idioma_aspell(idioma):
    return ASPELL.get(idioma, idioma.replace("-", "_"))


def carrega(path):
    import tomllib
    with open(path, "rb") as f:
        return tomllib.load(f)


# ------------------------------------------------------------------ aspell
def _known(palavras, lang="pt_BR"):
    palavras = [w for w in dict.fromkeys(palavras) if w]
    if not palavras:
        return set()
    r = subprocess.run(["aspell", "--lang=" + lang, "list"],
                       input="\n".join(sorted(palavras)),
                       capture_output=True, text=True)
    return {w.strip() for w in r.stdout.splitlines() if w.strip()}


# ------------------------------------------------------------- passagens
def drop_letter_noise(texto):
    """Ruído da lombada lido como letras soltas: 'VT am P om o M R A a A'."""
    out = []
    for bloco in re.split(r"\n\s*\n", texto):
        s = bloco.strip()
        if not s or s.startswith(("#", "<!--")):
            out.append(s)
            continue
        toks = s.split()
        k = 0
        while k < len(toks) and len(re.sub(r"[^A-Za-zÀ-ÿ]", "", toks[k])) <= 2:
            k += 1
        if k >= 4 and k == len(toks):
            continue
        if k >= 4:
            s = " ".join(toks[k:])
        out.append(s)
    return "\n\n".join(out)


def fix_glued_comments(texto):
    """Texto colado no comentário de página → parágrafos separados."""
    return re.sub(r"[ \t]*<!--\s*([^>]*?)\s*-->[ \t]*",
                  lambda m: "\n\n<!-- %s -->\n\n" % m.group(1).strip(), texto)


def split_comment_blocks(texto):
    out = []
    for b in re.split(r"\n\s*\n", texto):
        m = re.match(r"^\s*(<!--.*?-->)\s*(.+)$", b, re.S)
        if m:
            out += [m.group(1), m.group(2)]
        else:
            out.append(b)
    return "\n\n".join(out)


def drop_junk(texto):
    """Sobra de scan: linha com menos de 3 letras, título de 1 palavra."""
    out = []
    for linha in texto.split("\n"):
        s = linha.strip()
        if not s or s.startswith("<!--"):
            out.append(linha)
            continue
        if re.fullmatch(r"#{1,4}\s+\S.{0,6}", s):
            continue
        if len(re.findall(r"[A-Za-zÀ-ÿ]", s)) < 3:
            continue
        out.append(linha)
    return "\n".join(out)


def cut_tail_junk(texto):
    """Lixo no fim do parágrafo: '… religioso, ã: ' 11'."""
    def repl(m):
        corpo, cauda = m.group(1), m.group(2)
        if corpo.lstrip().startswith(("<!--", "#")):
            return m.group(0)
        if len(re.findall(r"[A-Za-zÀ-ÿ]", cauda)) <= 3 and re.search(r"\d", cauda):
            return corpo
        return m.group(0)
    return re.sub(r"(?m)^(.+[.!?…][”\"']?)(\s+[^.!?…]{1,14})$", repl, texto)


def fix_punct_noise(texto):
    texto = re.sub(r"(?m)^\s*['\"\u2018\u201c:;\u00b7.,|]+\s+(?=[a-zA-ZÀ-ÿ])", "", texto)
    texto = re.sub(r"([a-zà-ú])-' ([a-zà-ú])", r"\1\2", texto)
    texto = re.sub(r"([a-zà-ú])-\u2014 ([a-zà-ú])", r"\1\2", texto)
    texto = re.sub(r"\.\s*:\s+", ".\n\n", texto)
    texto = re.sub(r"\s+([,.;:!?])", r"\1", texto)
    texto = re.sub(r"\b([A-Za-zÀ-ÿ]{2,})- ([A-Za-zÀ-ÿ]{2,})\b", r"\1\2", texto)
    return texto


def fix_l_exclam(texto, lang="pt_BR"):
    """'gera!' → 'geral', 'Infanti!' → 'Infantil' — só quando o aspell confirma."""
    cands = sorted({m.group(1) for m in re.finditer(r"([A-Za-zÀ-ÿ]{3,})!", texto)})
    if not cands:
        return texto
    ruins = _known([w.lower() for w in cands] + [w.lower() + "l" for w in cands], lang)
    for w in cands:
        com_l = w + "l"
        if com_l.lower() not in ruins:        # faltou o l
            texto = re.sub(r"\b" + re.escape(w) + r"!", com_l, texto)
        elif w.lower() not in ruins:          # o ! sobrou
            texto = re.sub(r"\b" + re.escape(w) + r"!", w, texto)
    return texto


def fix_camel(texto, lang="pt_BR"):
    """'ReligioSo', 'CUrsos' → forma validada no aspell."""
    palavras = set(re.findall(
        r"\b(?:[A-Za-zÀ-ÿ]*[a-zà-ú][A-ZÀ-Ú][a-zà-ú]*|[A-ZÀ-Ú]{2,}[a-zà-ú]{2,})\b",
        texto))
    palavras = {w for w in palavras if len(re.findall(r"[A-ZÀ-Ú]", w)) <= 2}
    if not palavras:
        return texto
    ruins = _known(palavras, lang)
    for w in palavras:
        if w not in ruins:
            continue
        for cand in (w.capitalize(), w[:1].lower() + w[1:].lower(), w.lower()):
            if cand.lower() not in ruins:
                texto = re.sub(r"\b" + re.escape(w) + r"\b", cand, texto)
                break
    return texto


def fix_upper_start(texto):
    """Maiúscula depois de ponto final; minúscula depois de 'e '."""
    texto = re.sub(r"(?<=[.!?…] )([a-zà-ú])", lambda m: m.group(1).upper(), texto)
    return texto


def unwrap_blocks(texto):
    """Quebra de linha simples dentro do parágrafo → espaço."""
    out = []
    for b in re.split(r"\n\s*\n", texto):
        s = b.strip()
        if s.startswith(("<!--", "#", ">", "-", "*")) or "\n" not in s:
            out.append(s)
            continue
        out.append(re.sub(r"\s*\n\s*", " ", s))
    return "\n\n".join(out)


def merge_paragraphs(texto):
    """Parágrafo que continua na página seguinte (comentário é transparente)."""
    blocos = [b for b in re.split(r"\n\s*\n", texto) if b.strip()]
    out, carrego = [], []
    for b in blocos:
        s = b.strip()
        if s.startswith("<!--"):
            carrego.append(s)
            continue
        if out and not out[-1].startswith("#"):
            prev = out[-1]
            cauda = re.sub(r"<!--.*?-->", "", prev).rstrip()
            comeca_baixo = bool(re.match(r"^[\W]{0,3}[a-zà-ú]", s))
            sem_fim = cauda and cauda[-1] not in ".!?:;”’\""
            if sem_fim and comeca_baixo:
                if cauda.endswith("-"):
                    prev = prev.rstrip()[:-1]
                    sep = ""
                else:
                    sep = " "
                juntado = prev.rstrip() + sep + re.sub(r"^[\W]{0,3}(?=[a-zà-ú])", "", s)
                if carrego:
                    juntado += " " + " ".join(carrego)
                    carrego = []
                out[-1] = juntado
                continue
        if carrego:
            out.append(" ".join(carrego))
            carrego = []
        out.append(s)
    if carrego:
        out.append(" ".join(carrego))
    return "\n\n".join(out)


def capitalize_paras(texto):
    out = []
    for b in re.split(r"\n\s*\n", texto):
        s = b.strip()
        if s and re.match(r"^[a-zà-ú]", s):
            s = s[0].upper() + s[1:]
        out.append(s)
    return "\n\n".join(out)


# ------------------------------------------------------------------ regras
def aplicar(texto, regras, idioma="por"):
    lang = idioma_aspell(idioma)
    palavras = {k.lower(): v for k, v in (regras.get("palavras") or {}).items()}
    regexes = regras.get("regex") or []
    texto = fix_glued_comments(texto)
    texto = split_comment_blocks(texto)
    for r in regexes:
        if isinstance(r, dict):
            pat, rep = r.get("pat"), r.get("rep", "")
        else:
            pat, rep = r
        if pat:
            texto = re.sub(pat, rep, texto)
    texto = drop_letter_noise(texto)
    texto = drop_junk(texto)
    texto = cut_tail_junk(texto)
    texto = fix_punct_noise(texto)
    texto = fix_l_exclam(texto, lang)
    if palavras:
        texto = re.sub(r"\w+", lambda m: palavras.get(m.group(0).lower(), m.group(0)),
                       texto)
    texto = unwrap_blocks(texto)
    texto = fix_camel(texto, lang)
    texto = fix_upper_start(texto)
    texto = merge_paragraphs(texto)
    texto = capitalize_paras(texto)
    return re.sub(r"\n{3,}", "\n\n", texto).strip() + "\n"


def arquivo(path, regras, idioma="por", silencioso=False):
    src = open(path, encoding="utf-8").read()
    if not path.endswith(".raw"):
        open(path + ".raw", "w", encoding="utf-8").write(src)
    texto = aplicar(src, regras, idioma)
    open(path, "w", encoding="utf-8").write(texto)
    if not silencioso:
        palavras = len(re.findall(r"[A-Za-zÀ-ÿ]{2,}", texto))
        manter = {w.lower() for w in (regras.get("manter") or [])}
        sus = _known(
            (w.lower().strip(".,;:()[]“”'\"") for w in re.findall(r"[A-Za-zÀ-ÿ]{2,}", texto)),
            idioma_aspell(idioma))
        sus = sorted(w for w in sus if w not in manter)
        print(f"{path}: {palavras} palavras · {len(sus)} suspeitas")
        if sus:
            print("SUSPEITAS: " + ", ".join(sus))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    reg = carrega(sys.argv[2]) if len(sys.argv) > 2 else {}
    arquivo(sys.argv[1], reg)
