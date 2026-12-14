#!/usr/bin/env python3
"""Repara palavras truncadas pela sombra da lombada.

O scan corta o começo das palavras que encostam na dobra: 'igiosos' →
'religiosos', 'ligião' → 'religião'. A regra é estatística:

1. toda forma que o aspell não conhece é candidata;
2. procura-se no dicionário de frequência do português (wordfreq) palavras
   que **terminem** com ela e tenham 1 a 3 letras a mais;
3. só troca quando o candidato é único (ou claramente dominante);
4. maiúsculas, siglas e termos em itálico ficam de fora.

Esse passo erra às vezes — a lista do que foi trocado é impressa justamente
para você conferir contra a imagem antes de aceitar.

Uso:
    venv/bin/python scripts/reparar.py out/03-cap2.md [--dry] [--idioma pt]
"""
import re
import subprocess
import sys

ASPELL = {"por": "pt_BR", "eng": "en_US", "spa": "es_ES",
          "fra": "fr_FR", "deu": "de_DE", "ita": "it_IT"}

TOPS = None
CACHE = {}

# formas que nunca devem ser "reparadas"
NAO_TOCAR = set()


def carrega_tops(idioma="pt"):
    global TOPS
    if TOPS is None:
        from wordfreq import top_n_list
        TOPS = [w for w in top_n_list(idioma, 400000) if w.isalpha()]
    return TOPS


def conhecidas(palavras, lang="pt_BR"):
    palavras = [p for p in dict.fromkeys(palavras) if p]
    if not palavras:
        return set()
    r = subprocess.run(["aspell", "--lang=" + lang, "list"],
                       input="\n".join(palavras), capture_output=True, text=True)
    return {w.strip() for w in r.stdout.splitlines() if w.strip()}


def candidatos(tok, idioma="pt"):
    from wordfreq import zipf_frequency
    if tok in CACHE:
        return CACHE[tok]
    n = len(tok)
    achados = [w for w in carrega_tops(idioma)
               if n < len(w) <= n + 3 and w.endswith(tok)]
    achados.sort(key=lambda w: -zipf_frequency(w, idioma))
    CACHE[tok] = achados[:6]
    return CACHE[tok]


def main(path, dry=False, idioma_tess="por"):
    from wordfreq import zipf_frequency
    lang = ASPELL.get(idioma_tess, "pt_BR")
    iso = "pt" if idioma_tess == "por" else idioma_tess
    t = open(path, encoding="utf-8").read()
    # as referências ficam na borda da página: nunca mexer nelas
    corpo, sep, refs = t.partition("\nReferências")
    unicos = sorted(set(re.findall(r"[A-Za-zÀ-ÿ]{2,}", corpo)))
    ruins = conhecidas(unicos, lang)
    trocas = {}
    fora_italico = re.sub(r"\*[^*]*\*", " ", corpo)
    for tok in ruins:
        if len(tok) < 4 or tok.lower() == tok.upper():
            continue
        if tok[0].isupper() or tok.lower() in NAO_TOCAR:
            continue
        if not re.search(r"[A-Za-zÀ-ÿ]", tok) or tok not in fora_italico:
            continue
        baixa = tok.lower()
        if baixa != tok and not conhecidas([baixa, baixa.capitalize()], lang):
            trocas[tok] = baixa if tok[0].islower() else baixa.capitalize()
            continue
        cands = [w for w in candidatos(baixa, iso) if w != baixa]
        plaus = [w for w in cands if zipf_frequency(w, iso) >= 2.5]
        if len(plaus) != 1:
            continue
        best = plaus[0]
        trocas[tok] = (best[:1].upper() + best[1:]) if tok[:1].isupper() else best
    for velho, novo in sorted(trocas.items()):
        corpo = re.sub(r"\b" + re.escape(velho) + r"\b", novo, corpo)
    print(f"{path}: {len(trocas)} formas reparadas")
    for v, n in sorted(trocas.items()):
        print(f"   {v} → {n}")
    if not dry:
        open(path, "w", encoding="utf-8").write(corpo + sep + refs)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    idioma = "por"
    if "--idioma" in sys.argv:
        idioma = sys.argv[sys.argv.index("--idioma") + 1]
    main(sys.argv[1], "--dry" in sys.argv, idioma)
