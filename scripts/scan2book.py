#!/usr/bin/env python3
"""scan2book — livro escaneado em página dupla → texto, EPUB e PDF.

Comandos:
    scripts/scan2book.py init                      # cria livro.toml de exemplo
    scripts/scan2book.py render [--de N --ate N]   # PDF → PNG 300 dpi (uma vez)
    scripts/scan2book.py ocr [bloco ...]           # PNG → TSV, meia-página por vez
    scripts/scan2book.py text [bloco ...]          # TSV → out/NN-bloco.md
    scripts/scan2book.py clean [bloco ...]         # regras genéricas + regras.toml
    scripts/scan2book.py status                    # o que já existe, o que falta
    scripts/scan2book.py doctor                    # confere as dependências

O arquivo livro.toml define o PDF de origem, o idioma e os blocos (capítulos)
com o intervalo de páginas no formato "4R,6,7,8,9L" — 4R = metade direita da
página 4 do PDF, 9L = metade esquerda, 6 = as duas metades.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageFilter

T0 = time.time()


# ------------------------------------------------------------------ util
def fmt(s):
    m, s = divmod(int(s), 60)
    return f"{m:02d}:{s:02d}"


def natural(s):
    return [int(t) if t.isdigit() else t.lower()
            for t in re.split(r"(\d+)", s)]


class Livro:
    def __init__(self, cfg_path):
        self.cfg_path = os.path.abspath(cfg_path)
        with open(self.cfg_path, "rb") as f:
            self.cfg = tomllib.load(f)
        self.raiz = os.path.dirname(self.cfg_path)
        c = self.cfg["livro"]
        self.pdf = os.path.expanduser(c["pdf"])
        self.paginas = int(c.get("paginas", 0))
        self.dpi = int(c.get("dpi", 300))
        self.idioma = c.get("idioma", "por")
        self.dobra = int(self.cfg.get("layout", {}).get("dobra", 0))
        corte = int(self.cfg.get("layout", {}).get("corte_dobra", 18))
        self.corte_dobra = corte
        self.off_esq = int(self.cfg.get("layout", {}).get("folio_esq", -4))
        self.off_dir = int(self.cfg.get("layout", {}).get("folio_dir", -3))
        self.blocos = self.cfg.get("bloco", [])
        self.dir_pages = os.path.join(self.raiz, "pages")
        self.dir_tsv = os.path.join(self.raiz, "tsv")
        self.dir_out = os.path.join(self.raiz, "out")
        self.dir_build = os.path.join(self.raiz, "build")
        self.prog = os.path.join(self.raiz, "progress.txt")
        self.logf = os.path.join(self.raiz, "log.txt")
        for d in (self.dir_pages, self.dir_tsv, self.dir_out, self.dir_build):
            os.makedirs(d, exist_ok=True)

    # ---------------------------------------------------------- log/progresso
    def log(self, msg):
        linha = f"[{time.strftime('%H:%M:%S')}] {msg}"
        print(linha, flush=True)
        with open(self.logf, "a", encoding="utf-8") as f:
            f.write(linha + "\n")

    def progresso(self, titulo, feito, total, nota=""):
        pct = 100 * feito / total if total else 0
        w = 26
        cheio = int(w * feito / total) if total else 0
        barra = "\u2588" * cheio + "\u2591" * (w - cheio)
        decorrido = time.time() - T0
        eta = (decorrido / feito * (total - feito)) if feito else 0
        txt = (f"{titulo}\n{barra} {pct:3.0f}%   {feito}/{total}\n{nota}\n"
               f"decorrido {fmt(decorrido)} \u00b7 restante ~{fmt(eta)}\n")
        with open(self.prog, "w", encoding="utf-8") as f:
            f.write(txt)

    # ---------------------------------------------------------------- páginas
    def paginas_dos_blocos(self, nomes=None):
        paginas = []
        for b in self.blocos:
            if nomes and b["nome"] not in nomes:
                continue
            for p, _ in parse_spec(b["spec"]):
                if p not in paginas:
                    paginas.append(p)
        return sorted(paginas)

    def png(self, p):
        """Caminho do PNG da página; aceita o nome sem zero à esquerda."""
        for nome in (f"p-{p:03d}.png", f"p-{p}.png"):
            caminho = os.path.join(self.dir_pages, nome)
            if os.path.exists(caminho):
                return caminho
        return os.path.join(self.dir_pages, f"p-{p:03d}.png")

    def bloco(self, nome):
        for b in self.blocos:
            if b["nome"] == nome:
                return b
        raise SystemExit(f"bloco '{nome}' não está no livro.toml")


def parse_spec(spec):
    """'4R,6,7,8,9L' → [(4,'R'), (6,'LR'), (7,'LR'), (8,'LR'), (9,'L')]"""
    out = []
    for parte in str(spec).split(","):
        parte = parte.strip()
        if not parte:
            continue
        m = re.match(r"^(\d+)([LRlr]?)$", parte)
        if not m:
            raise SystemExit(f"intervalo inválido: {parte!r} (use 4R, 6, 9L)")
        out.append((int(m.group(1)), (m.group(2) or "LR").upper()))
    return out


# ---------------------------------------------------------------- render
def normaliza_nomes(livro):
    """pdftoppm numera conforme o total de páginas: p-1.png ou p-001.png."""
    for nome in os.listdir(livro.dir_pages):
        m = re.fullmatch(r"p-(\d+)\.png", nome)
        if not m:
            continue
        novo = f"p-{int(m.group(1)):03d}.png"
        if novo != nome:
            os.replace(os.path.join(livro.dir_pages, nome),
                       os.path.join(livro.dir_pages, novo))


def render(livro, workers=4, de=None, ate=None):
    if not os.path.exists(livro.pdf):
        raise SystemExit(f"PDF não encontrado: {livro.pdf}")
    fim = ate or livro.paginas
    ini = de or 1
    paginas = list(range(ini, fim + 1))
    # blocos contíguos: pdftoppm aceita um intervalo por processo
    n = max(1, min(workers, len(paginas)))
    tam = (len(paginas) + n - 1) // n
    partes = [paginas[i:i + tam] for i in range(0, len(paginas), tam)]
    procs = [subprocess.Popen(
        ["pdftoppm", "-r", str(livro.dpi), "-gray", "-png",
         "-f", str(min(ch)), "-l", str(max(ch)),
         livro.pdf, os.path.join(livro.dir_pages, "p")],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for ch in partes]
    livro.log(f"render: {len(procs)} processos, páginas {ini}–{fim}, {livro.dpi} dpi")
    while any(p.poll() is None for p in procs):
        feito = len([f for f in os.listdir(livro.dir_pages) if f.endswith(".png")])
        livro.progresso("render · pdftoppm", min(feito, len(paginas)), len(paginas),
                        f"{livro.dpi} dpi, escala de cinza")
        time.sleep(0.4)
    feito = len([f for f in os.listdir(livro.dir_pages) if f.endswith(".png")])
    normaliza_nomes(livro)
    livro.progresso("render · concluído", feito, len(paginas), "")
    livro.log(f"render: {feito} PNG em {fmt(time.time() - T0)}")


# ------------------------------------------------------------------- OCR
def dobra(png, forcar=0):
    """Coluna de dobra: faixa mais clara do perfil vertical de tinta."""
    if forcar:
        return forcar
    a = np.asarray(Image.open(png).convert("L"), dtype=np.float32)
    H, W = a.shape
    perfil = ((255.0 - a) > 60).sum(axis=0)
    lo, hi = int(0.38 * W), int(0.52 * W)
    seg = perfil[lo:hi]
    melhor = inicio = atual = s0 = 0
    for i, v in enumerate(seg):
        if v < 40:
            if atual == 0:
                s0 = i
            atual += 1
            if atual > melhor:
                melhor, inicio = atual, s0
        else:
            atual = 0
    if melhor < 30:
        return int(0.434 * W)
    return lo + inicio + melhor // 2


def _ocr_metade(args):
    livro, pagina, tag, caixa = args
    png = livro.png(pagina)
    base = os.path.join(livro.dir_tsv, f"p-{pagina:03d}{tag}")
    if os.path.exists(base + ".tsv") and os.path.getsize(base + ".tsv") > 200:
        return pagina, tag, 0.0
    tmp = os.path.join(livro.raiz, f".tmp-{pagina}{tag}.png")
    recorte = Image.open(png).convert("L").crop(caixa)
    # normaliza a iluminação: remove a sombra da lombada e a vinheta
    a = np.asarray(recorte, dtype=np.float32)
    fundo = np.asarray(recorte.filter(ImageFilter.GaussianBlur(40)), dtype=np.float32)
    Image.fromarray(np.clip(a - fundo + 210, 0, 255).astype(np.uint8)).save(tmp)
    t = time.time()
    env = dict(os.environ, OMP_THREAD_LIMIT="1")  # evita 10x de over-subscription
    subprocess.run(["tesseract", tmp, base, "-l", livro.idioma,
                    "--dpi", str(livro.dpi), "--psm", "3", "tsv"],
                   check=True, env=env,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.unlink(tmp)
    return pagina, tag, time.time() - t


def ocr(livro, nomes=None, workers=4):
    jobs = []
    for p in livro.paginas_dos_blocos(nomes):
        if not os.path.exists(livro.png(p)):
            livro.log(f"AVISO: falta {livro.png(p)} — rode 'render'")
            continue
        W, H = Image.open(livro.png(p)).size
        g = dobra(livro.png(p), livro.dobra)
        jobs.append((livro, p, "L", (0, 0, g, H)))
        jobs.append((livro, p, "R", (min(g + livro.corte_dobra, W - 1), 0, W, H)))
    if not jobs:
        raise SystemExit("nada para OCRizar")
    total = len(jobs)
    feito = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for pagina, tag, _ in ex.map(_ocr_metade, jobs):
            feito += 1
            if feito % 2 == 0 or feito == total:
                livro.progresso("ocr · tesseract", feito, total,
                                f"página {pagina} · metade {tag} · {livro.idioma}")
    livro.log(f"ocr: {total} metades em {fmt(time.time() - T0)}")


# -------------------------------------------------------------- leitura TSV
def linhas_da_metade(livro, pagina):
    png = livro.png(pagina)
    W, H = Image.open(png).size
    g = dobra(png, livro.dobra)
    out = []
    for tag, off in (("L", 0), ("R", g)):
        path = os.path.join(livro.dir_tsv, f"p-{pagina:03d}{tag}.tsv")
        if not os.path.exists(path):
            continue
        rows = []
        with open(path, encoding="utf-8") as f:
            next(f, None)
            for ln in f:
                c = ln.rstrip("\n").split("\t")
                if len(c) < 12 or c[0] != "5":
                    continue
                txt = c[11].strip()
                if not txt:
                    continue
                rows.append(dict(block=int(c[2]), par=int(c[3]), line=int(c[4]),
                                 x0=int(c[6]) + off, y0=int(c[7]),
                                 x1=int(c[6]) + int(c[8]) + off,
                                 y1=int(c[7]) + int(c[9]), text=txt))
        agrupadas = OrderedDict()
        for r in rows:
            agrupadas.setdefault((r["block"], r["par"], r["line"]), []).append(r)
        for k in sorted(agrupadas):
            ws = sorted(agrupadas[k], key=lambda w: w["x0"])
            out.append(dict(
                tag=tag, par=k[1],
                words=[w["text"] for w in ws],
                x0=min(w["x0"] for w in ws), x1=max(w["x1"] for w in ws),
                y0=min(w["y0"] for w in ws), y1=max(w["y1"] for w in ws)))
    return out, W, g


def aspell_desconhecidas(palavras, lang="pt_BR"):
    palavras = [w for w in dict.fromkeys(palavras) if w]
    if not palavras:
        return set()
    r = subprocess.run(["aspell", "--lang=" + lang, "list"],
                       input="\n".join(palavras),
                       capture_output=True, text=True)
    return {w.strip() for w in r.stdout.splitlines() if w.strip()}


def _txt(s):
    s = s.replace("|", " ").replace("\ufffd", "")
    s = s.replace("$", "\u00a7")
    return re.sub(r"\s+", " ", s).strip()


def _paragrafos(linhas, medh):
    out, cur, prev = [], [], None
    for l in linhas:
        if prev is None:
            cur = [l]
        else:
            gap = l["y0"] - prev["y1"]
            indentado = l["x0"] > prev["x0"] + medh * 0.9
            mesmo = l["par"] == prev["par"]
            if gap > medh * 0.62 or indentado or not mesmo:
                out.append(cur)
                cur = [l]
            else:
                cur.append(l)
        prev = l
    if cur:
        out.append(cur)
    return out


def _juntar(par):
    t = ""
    for i, l in enumerate(par):
        w = _txt(" ".join(l["words"]))
        if i == 0:
            t = w
        elif t.endswith("-"):
            t = t[:-1] + "\x00" + w
        else:
            t += " " + w
    return t


def resolve_hifens(texto, lang="pt_BR"):
    """Hífen no fim da linha: real (político-pedagógica) ou quebra de linha?"""
    if "\x00" not in texto:
        return texto
    raws = re.split(r"\x00", texto)
    formas = []
    for k in range(len(raws) - 1):
        esq = re.search(r"([A-Za-zÀ-ÿ]+)$", raws[k])
        dir_ = re.match(r"([A-Za-zÀ-ÿ]+)", raws[k + 1])
        formas.append((esq.group(1) if esq else "", dir_.group(1) if dir_ else ""))
    sonda = []
    for a, b in formas:
        sonda += [a + "-" + b, a + b, a, b]
    ruins = aspell_desconhecidas([w.lower() for w in sonda], lang)
    tags = []
    for a, b in formas:
        hy, jn = (a + "-" + b).lower(), (a + b).lower()
        if hy in ruins and jn not in ruins:
            tags.append("")
        elif jn in ruins and hy not in ruins:
            tags.append("-")
        elif jn in ruins and hy in ruins:
            tags.append("")
        else:
            tags.append("-" if (a.lower() not in ruins and b.lower() not in ruins)
                        else "")
    out = raws[0]
    for k, sep in enumerate(tags):
        out += sep + raws[k + 1]
    return out


def _lixo(t):
    return len(re.findall(r"[A-Za-zÀ-ÿ]", t)) < 3


def _titulo(l, medh, larg_metade):
    h = l["y1"] - l["y0"]
    t = _txt(" ".join(l["words"]))
    if not (3 <= len(t) <= 70):
        return False
    return h > medh * 1.12 and (l["x1"] - l["x0"]) < larg_metade * 0.75


def text(livro, nomes=None):
    alvos = [b for b in livro.blocos if not nomes or b["nome"] in nomes]
    if not alvos:
        raise SystemExit("nenhum bloco selecionado")
    for i, b in enumerate(livro.blocos, 1):
        if b not in alvos:
            continue
        metades = []
        for p, hs in parse_spec(b["spec"]):
            ls, W, _ = linhas_da_metade(livro, p)
            for tag in ("L", "R"):
                if tag not in hs:
                    continue
                sub = [l for l in ls if l["tag"] == tag]
                if sub:
                    metades.append((p, tag, sub, W / 2))
        alturas = sorted(l["y1"] - l["y0"] for _, _, sub, _ in metades for l in sub)
        medh = alturas[len(alturas) // 2] if alturas else 40
        md = [f"# {b.get('titulo', b['nome'])}\n"]
        cauda = None
        for p, tag, sub, larg_metade in metades:
            folio = 2 * p + (livro.off_esq if tag == "L" else livro.off_dir)
            md.append(f"\n<!-- PDF {p}{tag} · f. {folio} -->\n")
            linhas = []
            for k, l in enumerate(sub):
                t = _txt(" ".join(l["words"]))
                if re.fullmatch(r"[0-9]{1,3}", t) or _lixo(t):
                    continue
                if k < 3 and t.isupper() and len(t) < 70:  # cabeçalho corrente
                    continue
                linhas.append(l)
            for par in _paragrafos(linhas, medh):
                t = _juntar(par)
                if not t.strip():
                    continue
                letras = len(re.findall(r"[A-Za-zÀ-ÿ]", t))
                caps = len(re.findall(r"[A-ZÀ-Ú]", t))
                ruidoso = letras < 8 or caps > 0.55 * max(letras, 1)
                numerado = bool(re.match(r"^\d{1,2}(\.\d+)*\s+[A-ZÀ-Ú]", t)) and \
                    len(par) <= 2 and len(t) < 130 and len(t.split()) >= 3 \
                    and not t.endswith(",")
                if numerado and not ruidoso:
                    md.append(f"\n## {t}\n")
                    cauda = "."
                    continue
                if cauda and cauda[-1:] not in ".!?:;”’" and t[:1].islower():
                    md[-1] = md[-1].rstrip("\n") + " " + t + "\n"
                else:
                    md.append(f"\n{t}\n")
                cauda = t
        corpo = re.sub(r"\n{3,}", "\n\n", "".join(md)).strip() + "\n"
        corpo = resolve_hifens(corpo, "pt_BR" if livro.idioma == "por" else livro.idioma)
        path = os.path.join(livro.dir_out, f"{i:02d}-{b['nome']}.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(corpo)
        palavras = len(re.findall(r"[A-Za-zÀ-ÿ]{2,}", corpo))
        sus = aspell_desconhecidas(
            [w.lower().strip(".,;:()[]“”'\"") for w in re.findall(r"[A-Za-zÀ-ÿ]{2,}", corpo)],
            "pt_BR" if livro.idioma == "por" else livro.idioma)
        livro.log(f"text: {path} · {palavras} palavras · {len(sus)} suspeitas")
        print("SUSPEITAS: " + ", ".join(sorted(sus)))


# ---------------------------------------------------------------- limpeza
def clean(livro, nomes=None):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import limpar
    regras_path = os.path.join(livro.raiz, "regras.toml")
    regras = limpar.carrega(regras_path) if os.path.exists(regras_path) else {}
    alvos = [b["nome"] for b in livro.blocos if not nomes or b["nome"] in nomes]
    for i, b in enumerate(livro.blocos, 1):
        if b["nome"] not in alvos:
            continue
        path = os.path.join(livro.dir_out, f"{i:02d}-{b['nome']}.md")
        if not os.path.exists(path):
            livro.log(f"AVISO: {path} não existe — rode 'text'")
            continue
        limpar.arquivo(path, regras, livro.idioma)


# ---------------------------------------------------------------- status
def status(livro):
    print(f"{livro.cfg['livro'].get('titulo', '?')}  ({livro.cfg_path})")
    print(f"PDF: {livro.pdf}")
    print(f"idioma: {livro.idioma} · dpi: {livro.dpi} · blocos: {len(livro.blocos)}")
    print()
    for i, b in enumerate(livro.blocos, 1):
        paginas = [p for p, _ in parse_spec(b["spec"])]
        pngs = sum(os.path.exists(livro.png(p)) for p in paginas)
        metades = sum(len(hs) for _, hs in parse_spec(b["spec"]))
        tsvs = sum(
            os.path.exists(os.path.join(livro.dir_tsv, f"p-{p:03d}{t}.tsv"))
            for p, hs in parse_spec(b["spec"]) for t in hs)
        md = os.path.join(livro.dir_out, f"{i:02d}-{b['nome']}.md")
        estado = "ok" if os.path.exists(md) else "—"
        print(f"{i:02d} {b['nome']:<18} {b.get('titulo', '')[:44]:<46} "
              f"png {pngs:>2}/{len(paginas):<2} ocr {tsvs:>2}/{metades:<2} texto {estado}")
    print()
    if os.path.exists(livro.prog):
        print(open(livro.prog, encoding="utf-8").read())


# ---------------------------------------------------------------- doctor
def doctor():
    deps = {
        "pdftoppm": "poppler",
        "tesseract": "tesseract",
        "aspell": "aspell + aspell-pt_BR",
        "pandoc": "pandoc",
        "tectonic": "tectonic (só para o PDF em LaTeX)",
        "pdfunite": "poppler",
        "epubcheck": "epubcheck (opcional)",
    }
    for binario, pacote in deps.items():
        caminho = shutil.which(binario)
        marca = "ok " if caminho else "FALTA"
        print(f"[{marca}] {binario:<10} {caminho or '→ instale ' + pacote}")
    for mod in ("numpy", "PIL", "wordfreq"):
        try:
            __import__(mod)
            print(f"[ok ] módulo {mod}")
        except ImportError:
            print(f"[FALTA] módulo {mod}")
    r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    idiomas = [l for l in r.stdout.splitlines()[1:] if l.strip()]
    print(f"idiomas do tesseract: {', '.join(idiomas) or '—'}")


# ------------------------------------------------------------------ init
MODELO = '''# scan2book — configuração do livro
[livro]
titulo    = "Meu Livro"
subtitulo = "Um subtítulo"
autores   = "Nome Sobrenome; Outro Nome (orgs.)"
editora   = "Editora"
ano       = 2020
pdf       = "/caminho/para/o/scan.pdf"
paginas   = 100
dpi       = 300
idioma    = "por"          # idioma do tesseract e do aspell

[layout]
# Espelho: cada PDF tem duas páginas do livro. A folha ímpar do livro fica
# à esquerda, a par à direita.
#   4R → metade direita da página 4 do PDF
#   9L → metade esquerda
#   6  → as duas metades (página isolada)
corte_dobra     = 18   # px descartados à direita da dobra (tira a sombra)
dobra           = 0    # 0 = detectar automaticamente
folio_esq       = -4   # fólio da metade esquerda = 2*página + isto
folio_dir       = -3   # fólio da metade direita  = 2*página + isto

# Um bloco por capítulo, na ordem em que aparecem no livro.
[[bloco]]
nome   = "prefacio"
titulo = "Prefácio"
spec   = "4R,6,7,8,9L"

[[bloco]]
nome   = "cap1"
titulo = "1 Primeiro capítulo"
spec   = "9R,10,11,12L"
'''


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-c", "--config", default="livro.toml")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--de", type=int)
    ap.add_argument("--ate", type=int)
    ap.add_argument("comando", nargs="?")
    ap.add_argument("blocos", nargs="*")
    args = ap.parse_args()

    if args.comando == "init":
        destino = args.config
        if os.path.exists(destino):
            raise SystemExit(f"{destino} já existe")
        with open(destino, "w", encoding="utf-8") as f:
            f.write(MODELO)
        print(f"criado {destino} — edite o caminho do PDF e os blocos")
        return
    if args.comando in (None, "help", "-h", "--help"):
        print(__doc__)
        return
    if args.comando == "doctor":
        doctor()
        return

    livro = Livro(args.config)
    if args.comando == "render":
        render(livro, args.workers, args.de, args.ate)
    elif args.comando == "ocr":
        ocr(livro, args.blocos or None, args.workers)
    elif args.comando == "text":
        text(livro, args.blocos or None)
    elif args.comando == "clean":
        clean(livro, args.blocos or None)
    elif args.comando == "status":
        status(livro)
    else:
        print(__doc__)
        raise SystemExit(f"comando desconhecido: {args.comando}")


if __name__ == "__main__":
    main()
