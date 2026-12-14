#!/usr/bin/env python3
"""ARA 416 — Passaporte: auditor de i18n 100% local.

Lê arquivos de tradução JSON por idioma (um arquivo por locale, ex.:
``pt.json``, ``en.json``, ``es.json``), compara cada idioma com o idioma
base e carimba o resultado: chaves faltantes, órfãs, vazias, placeholders
divergentes (``{nome}`` virando ``{name}``), formas de plural ausentes e
cobertura por idioma. Nada sai da máquina: Python 3 somente com a
biblioteca padrão, sem rede externa; o servidor escuta apenas em
127.0.0.1:4160.

A demo é determinística: um exemplo embutido (base pt + fr/en/es/de com
problemas plantados) passa pelo mesmo auditor da varredura real.
"""

from __future__ import annotations

import json
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape as xml_escape

VERSAO = "1.0.0"
PORTA_PADRAO = 4160
HOST = "127.0.0.1"
SLOGAN = "Nenhuma chave sem visto."
LIMIAR_APROVACAO = 90.0  # cobertura mínima (%) para o carimbo APROVADO
LIMITE_CORPO = 1_000_000  # bytes aceitos num POST /api/auditar

CATEGORIAS_PLURAL = ("zero", "one", "two", "few", "many", "other")
_RE_PLURAL = re.compile(
    r"^(.+?)[._](" + "|".join(CATEGORIAS_PLURAL) + r")$")
# {nome}, {{nome}}, %(nome)s, %s/%d posicionais
_RE_CHAVES = re.compile(r"\{\{?\s*([A-Za-z_][\w.]*)\s*\}?\}\}?")
_RE_PERCENT_NOME = re.compile(r"%\(([A-Za-z_][\w.]*)\)[sdif]")
_RE_PERCENT_POS = re.compile(r"%(?!\()([sdif])")


# ------------------------------------------------------------------ núcleo

def achatar(dados, prefixo=""):
    """Achata dict aninhado em {chave.pontilhada: valor-folha}.

    Folhas que não são dict viram valor (string ou não — o auditor
    classifica depois). Dict vazio conta como folha inválida, para a
    chave não sumir silenciosamente da comparação.
    """
    saida = {}
    if not isinstance(dados, dict):
        return {prefixo: dados} if prefixo else {}
    if not dados and prefixo:
        return {prefixo: dados}
    for chave in sorted(dados, key=str):
        caminho = f"{prefixo}.{chave}" if prefixo else str(chave)
        valor = dados[chave]
        if isinstance(valor, dict) and valor:
            saida.update(achatar(valor, caminho))
        else:
            saida[caminho] = valor
    return saida


def placeholders(texto):
    """Conjunto de placeholders de um texto.

    Reconhece ``{nome}``, ``{{nome}}``, ``%(nome)s`` e posicionais
    ``%s``/``%d`` (estes como ``%1``, ``%2``… na ordem em que aparecem,
    porque trocar a ordem de %s quebra a frase do mesmo jeito).
    ``%%`` é escape e não conta.
    """
    if not isinstance(texto, str):
        return set()
    limpo = texto.replace("%%", "\0")
    achados = set(_RE_CHAVES.findall(limpo))
    achados.update(_RE_PERCENT_NOME.findall(limpo))
    for i, _tipo in enumerate(_RE_PERCENT_POS.findall(limpo), start=1):
        achados.add(f"%{i}")
    return achados


def grupos_plural(chaves):
    """{base: {categorias}} a partir de chaves tipo itens_one/itens.other."""
    grupos = {}
    for chave in chaves:
        m = _RE_PLURAL.match(chave)
        if m:
            grupos.setdefault(m.group(1), set()).add(m.group(2))
    return {b: c for b, c in grupos.items() if len(c) >= 2 or "other" in c}


def auditar_idioma(base_plana, alvo_plano):
    """Compara um idioma (já achatado) com a base (já achatada)."""
    chaves_base = set(base_plana)
    chaves_alvo = set(alvo_plano)
    faltantes = sorted(chaves_base - chaves_alvo)
    orfas = sorted(chaves_alvo - chaves_base)
    comuns = sorted(chaves_base & chaves_alvo)

    vazias, invalidas, divergentes, suspeitas = [], [], [], []
    for chave in comuns:
        valor = alvo_plano[chave]
        original = base_plana[chave]
        if not isinstance(valor, str):
            invalidas.append(chave)
            continue
        if not valor.strip():
            vazias.append(chave)
            continue
        if isinstance(original, str):
            esperado = placeholders(original)
            obtido = placeholders(valor)
            if esperado != obtido:
                divergentes.append({
                    "chave": chave,
                    "esperados": sorted(esperado),
                    "obtidos": sorted(obtido),
                    "faltando": sorted(esperado - obtido),
                    "sobrando": sorted(obtido - esperado),
                })
            # Frase longa idêntica à base: provavelmente não traduzida.
            if valor == original and len(valor) >= 20 and " " in valor:
                suspeitas.append(chave)

    # Plural: formas que a base tem e o alvo não (subconjunto das
    # faltantes, destacado porque quebra a gramática em runtime).
    plural_ausente = []
    for grupo, categorias in sorted(grupos_plural(chaves_base).items()):
        for categoria in CATEGORIAS_PLURAL:
            if categoria not in categorias:
                continue
            for sep in ("_", "."):
                chave = f"{grupo}{sep}{categoria}"
                if chave in chaves_base and chave not in chaves_alvo:
                    plural_ausente.append(chave)

    total = len(chaves_base)
    validas = total - len(faltantes) - len(vazias) - len(invalidas)
    cobertura = round(100.0 * validas / total, 1) if total else 100.0
    problemas = (len(faltantes) + len(orfas) + len(vazias)
                 + len(invalidas) + len(divergentes))
    return {
        "chaves_base": total,
        "chaves_alvo": len(chaves_alvo),
        "presentes": len(comuns),
        "validas": validas,
        "cobertura": cobertura,
        "carimbo": "APROVADO" if cobertura >= LIMIAR_APROVACAO else "NEGADO",
        "faltantes": faltantes,
        "orfas": orfas,
        "vazias": vazias,
        "invalidas": invalidas,
        "placeholders_divergentes": divergentes,
        "plural_ausente": sorted(set(plural_ausente)),
        "suspeitas_nao_traduzidas": suspeitas,
        "problemas": problemas,
    }


def auditar(arquivos, base="pt"):
    """Audita {idioma: dados-json} contra o idioma base. -> relatório."""
    if not isinstance(arquivos, dict) or not arquivos:
        raise ValueError("nenhum arquivo de idioma informado")
    if base not in arquivos:
        raise ValueError(
            f"idioma base '{base}' não encontrado "
            f"(disponíveis: {', '.join(sorted(arquivos))})")
    for idioma, dados in arquivos.items():
        if not isinstance(dados, dict):
            raise ValueError(f"'{idioma}': o JSON precisa ser um objeto")
    base_plana = achatar(arquivos[base])
    if not base_plana:
        raise ValueError(f"idioma base '{base}' não tem nenhuma chave")

    idiomas = []
    for idioma in sorted(arquivos, key=lambda i: (i != base, i)):
        resultado = auditar_idioma(base_plana, achatar(arquivos[idioma]))
        resultado = {"idioma": idioma, "eh_base": idioma == base,
                     **resultado}
        idiomas.append(resultado)

    alvos = [i for i in idiomas if not i["eh_base"]]
    aprovados = sum(1 for i in alvos if i["carimbo"] == "APROVADO")
    cobertura_media = (round(sum(i["cobertura"] for i in alvos) / len(alvos), 1)
                       if alvos else 100.0)
    return {
        "base": base,
        "chaves_base": len(base_plana),
        "limiar_aprovacao": LIMIAR_APROVACAO,
        "idiomas": idiomas,
        "resumo": {
            "idiomas": len(idiomas),
            "alvos": len(alvos),
            "aprovados": aprovados,
            "negados": len(alvos) - aprovados,
            "problemas": sum(i["problemas"] for i in alvos),
            "cobertura_media": cobertura_media,
        },
    }


# ------------------------------------------------------- exemplo embutido

EXEMPLO = {
    "pt": {
        "app": {"titulo": "Passaporte", "saudacao": "Olá, {nome}!",
                "itens_one": "{count} item", "itens_other": "{count} itens"},
        "menu": {"inicio": "Início", "sair": "Sair", "ajuda": "Ajuda"},
        "erro": {"rede": "Sem conexão, {nome}. Tente em {segundos} segundos.",
                 "generico": "Algo deu errado."},
        "perfil": {"nome": "Nome", "email": "E-mail"},
        "rodape": {"direitos": "© {ano} Equipe Passaporte"},
    },
    "fr": {
        "app": {"titulo": "Passeport", "saudacao": "Bonjour, {nome} !",
                "itens_one": "{count} article",
                "itens_other": "{count} articles"},
        "menu": {"inicio": "Accueil", "sair": "Quitter", "ajuda": "Aide"},
        "erro": {"rede": "Pas de connexion, {nome}. Réessayez dans "
                         "{segundos} secondes.",
                 "generico": "Quelque chose s'est mal passé."},
        "perfil": {"nome": "Nom", "email": "E-mail"},
        "rodape": {"direitos": "© {ano} Équipe Passeport"},
    },
    "en": {  # falta menu.ajuda; {nome}->{name}; erro.rede perdeu {segundos};
             # erro.generico vazio; menu.legado órfã
        "app": {"titulo": "Passport", "saudacao": "Hello, {name}!",
                "itens_one": "{count} item", "itens_other": "{count} items"},
        "menu": {"inicio": "Home", "sair": "Sign out", "legado": "Legacy"},
        "erro": {"rede": "No connection, {nome}.", "generico": ""},
        "perfil": {"nome": "Name", "email": "E-mail"},
        "rodape": {"direitos": "© {ano} Passport Team"},
    },
    "es": {  # faltam itens_one (plural), erro.rede, perfil.email, rodape
        "app": {"titulo": "Pasaporte", "saudacao": "¡Hola, {nome}!",
                "itens_other": "{count} artículos"},
        "menu": {"inicio": "Inicio", "sair": "Salir", "ajuda": "Ayuda"},
        "erro": {"generico": "Algo salió mal."},
        "perfil": {"nome": "Nombre"},
    },
    "de": {  # só 4 chaves, uma vazia, uma órfã, plural inteiro ausente
        "app": {"titulo": "Reisepass"},
        "menu": {"inicio": "Start", "sair": "", "alt": "Alt"},
        "perfil": {"nome": "Name"},
    },
}


def relatorio_demo():
    return auditar(EXEMPLO, base="pt")


# ------------------------------------------------------------ varredura

def ler_json_com_duplicadas(texto):
    """json.loads detectando chaves duplicadas em qualquer nível."""
    duplicadas = []

    def gancho(pares):
        obj = {}
        for chave, valor in pares:
            if chave in obj:
                duplicadas.append(chave)
            obj[chave] = valor
        return obj

    dados = json.loads(texto, object_pairs_hook=gancho)
    return dados, sorted(set(duplicadas))


def varrer_pasta(pasta, base="pt"):
    """Lê <pasta>/*.json (um idioma por arquivo) e audita.

    Arquivo ilegível não derruba a varredura: entra em ``erros`` e o
    idioma fica de fora do relatório. Chaves duplicadas viram aviso.
    """
    caminho = Path(pasta)
    if not caminho.is_dir():
        raise ValueError(f"pasta não encontrada: {pasta}")
    arquivos, erros, avisos = {}, [], {}
    for arquivo in sorted(caminho.glob("*.json")):
        idioma = arquivo.stem
        try:
            dados, duplicadas = ler_json_com_duplicadas(
                arquivo.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            erros.append({"arquivo": arquivo.name, "erro": str(exc)})
            continue
        if not isinstance(dados, dict):
            erros.append({"arquivo": arquivo.name,
                          "erro": "o JSON precisa ser um objeto"})
            continue
        arquivos[idioma] = dados
        if duplicadas:
            avisos[idioma] = {"chaves_duplicadas": duplicadas}
    if not arquivos:
        raise ValueError(f"nenhum JSON de idioma legível em {pasta}")
    relatorio = auditar(arquivos, base=base)
    relatorio["pasta"] = str(caminho)
    relatorio["erros"] = erros
    if avisos:
        relatorio["avisos"] = avisos
    return relatorio


# ---------------------------------------------------------------- gráfico

def grafico_svg(relatorio=None):
    """SVG determinístico: cobertura por idioma como carimbos de fronteira."""
    rel = relatorio or relatorio_demo()
    idiomas = rel["idiomas"]
    largura, altura = 820, 460
    marinho, ouro, papel = "#16294d", "#c9a227", "#f6efdd"
    verde, vermelho, tinta = "#1e7a4c", "#b03a2e", "#2b2b26"
    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" '
        f'height="{altura}" viewBox="0 0 {largura} {altura}">',
        f'<rect width="{largura}" height="{altura}" fill="{marinho}"/>',
        f'<rect x="18" y="18" width="{largura - 36}" height="{altura - 36}" '
        f'fill="none" stroke="{ouro}" stroke-width="2"/>',
        f'<rect x="26" y="26" width="{largura - 52}" height="{altura - 52}" '
        f'fill="{papel}"/>',
        f'<text x="{largura // 2}" y="72" text-anchor="middle" '
        f'font-family="Georgia, serif" font-size="30" fill="{marinho}">'
        f'PASSAPORTE · ARA 416</text>',
        f'<text x="{largura // 2}" y="100" text-anchor="middle" '
        f'font-family="Georgia, serif" font-style="italic" font-size="16" '
        f'fill="{tinta}">{xml_escape(SLOGAN)} Cobertura por idioma '
        f'(base {xml_escape(rel["base"])}, {rel["chaves_base"]} chaves).</text>',
    ]
    x0, x1, y = 150, 640, 150
    for item in idiomas:
        cob = item["cobertura"]
        cor = verde if item["carimbo"] == "APROVADO" else vermelho
        if item["eh_base"]:
            cor = marinho
        largura_barra = (x1 - x0) * cob / 100.0
        rotulo = item["idioma"] + (" (base)" if item["eh_base"] else "")
        partes += [
            f'<text x="{x0 - 14}" y="{y + 17}" text-anchor="end" '
            f'font-family="Georgia, serif" font-size="17" fill="{tinta}">'
            f'{xml_escape(rotulo)}</text>',
            f'<rect x="{x0}" y="{y}" width="{x1 - x0}" height="24" '
            f'fill="#e7dcc0"/>',
            f'<rect x="{x0}" y="{y}" width="{largura_barra:.1f}" height="24" '
            f'fill="{cor}"/>',
            f'<text x="{x1 + 14}" y="{y + 17}" font-family="monospace" '
            f'font-size="16" fill="{tinta}">{cob:.1f}%</text>',
        ]
        y += 46
    # linha do limiar de aprovação
    xl = x0 + (x1 - x0) * LIMIAR_APROVACAO / 100.0
    partes += [
        f'<line x1="{xl:.1f}" y1="140" x2="{xl:.1f}" y2="{y - 16}" '
        f'stroke="{ouro}" stroke-width="2" stroke-dasharray="5 4"/>',
        f'<text x="{xl:.1f}" y="136" text-anchor="middle" '
        f'font-family="monospace" font-size="12" fill="{tinta}">'
        f'limiar {LIMIAR_APROVACAO:.0f}%</text>',
        f'<text x="{largura // 2}" y="{altura - 44}" text-anchor="middle" '
        f'font-family="Georgia, serif" font-size="15" fill="{tinta}">'
        f'{rel["resumo"]["aprovados"]} aprovado(s) · '
        f'{rel["resumo"]["negados"]} negado(s) · '
        f'{rel["resumo"]["problemas"]} problema(s) · '
        f'cobertura média {rel["resumo"]["cobertura_media"]:.1f}%</text>',
        "</svg>",
    ]
    return "\n".join(partes) + "\n"


# -------------------------------------------------------------------- UI
# Um objeto só: o passaporte aberto sobre a mesa. À esquerda a capa
# azul-marinho virada com o brasão e a página de identificação (foto,
# campos, perfurações); à direita as páginas pautadas onde cada idioma
# recebe seu carimbo rotacionado. Sem cabeçalho+cartões+tabela, sem CDN.

PAGINA = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ARA 416 — Passaporte</title>
<style>
  * { box-sizing: border-box; }
  body { margin:0; min-height:100vh; font-family: Georgia, 'Times New Roman', serif;
    background:
      repeating-linear-gradient(93deg, rgba(0,0,0,.14) 0 2px, transparent 2px 90px),
      linear-gradient(160deg, #4a3826, #5d4832 55%, #42311f);
    display:flex; align-items:center; justify-content:center; padding:26px 14px; }
  .passaporte { display:flex; width:min(1060px,100%); min-height:640px;
    filter: drop-shadow(0 24px 34px rgba(0,0,0,.55)); }
  /* ---------- capa / página de identificação ---------- */
  .capa { flex:0 0 42%; background:linear-gradient(150deg,#1b3260,#12233f 70%);
    color:#e8cf8a; border-radius:14px 4px 4px 14px; padding:34px 30px 26px;
    position:relative; overflow:hidden; text-align:center;
    box-shadow: inset -18px 0 26px rgba(0,0,0,.45), inset 0 0 0 2px rgba(201,162,39,.55); }
  .capa::after { content:""; position:absolute; inset:12px; border:1px solid rgba(201,162,39,.5);
    border-radius:9px 3px 3px 9px; pointer-events:none; }
  .capa .pais { letter-spacing:.34em; font-size:12px; text-transform:uppercase; }
  .capa h1 { margin:6px 0 2px; font-size:34px; letter-spacing:.22em; font-weight:normal; }
  .capa .slogan { font-style:italic; color:#cdb26a; font-size:15px; margin-bottom:14px; }
  .brasao { width:118px; height:132px; margin:4px auto 10px; display:block; }
  .foto { width:104px; height:128px; margin:8px auto 12px; background:#d9d2bd;
    border:3px solid #e8cf8a; outline:1px solid rgba(0,0,0,.4); position:relative; overflow:hidden; }
  .foto svg { width:100%; height:100%; display:block; }
  .foto .carimbo-foto { position:absolute; right:-16px; bottom:14px; transform:rotate(-18deg);
    border:2px solid rgba(30,122,76,.75); color:rgba(30,122,76,.85); border-radius:50%;
    width:64px; height:64px; font-size:9px; letter-spacing:.12em; display:flex;
    align-items:center; justify-content:center; text-align:center; font-family:monospace; }
  .campos { text-align:left; font-family:monospace; font-size:12.5px; color:#d8c690;
    line-height:1.9; margin:0 auto; max-width:300px; }
  .campos b { color:#f2e2ac; font-weight:normal; }
  .mrz { margin-top:16px; font-family:monospace; font-size:11.5px; letter-spacing:.14em;
    color:#b9a468; word-break:break-all; line-height:1.7; }
  /* ---------- lombada com perfurações ---------- */
  .lombada { flex:0 0 26px; background:linear-gradient(90deg,#0d1c33,#24365a 45%,#e9e0c8 46%,#ded2b2);
    position:relative; }
  .lombada i { position:absolute; left:50%; transform:translateX(-50%); width:11px; height:11px;
    border-radius:50%; background:#3a2c1c; box-shadow: inset 0 2px 3px #000, 0 1px 0 rgba(255,255,255,.5); }
  /* ---------- páginas pautadas ---------- */
  .paginas { flex:1; background:
      repeating-linear-gradient(transparent 0 30px, rgba(90,120,160,.28) 30px 31px),
      linear-gradient(100deg,#efe6cd,#f7f1de 18%,#f3ecd6);
    border-radius:4px 14px 14px 4px; padding:30px 34px 24px; color:#33302a; position:relative;
    box-shadow: inset 16px 0 24px rgba(90,70,30,.25); }
  .paginas h2 { margin:0 0 2px; font-size:19px; letter-spacing:.18em; font-weight:normal;
    text-transform:uppercase; color:#5a4a28; }
  .paginas .sub { font-style:italic; color:#7a6c4c; margin:0 0 14px; font-size:14px; }
  .carimbos { display:flex; flex-wrap:wrap; gap:16px 20px; margin:8px 0 6px; min-height:118px; }
  .carimbo { cursor:pointer; background:transparent; font-family:monospace; text-align:center;
    padding:10px 14px 8px; border:3px double currentColor; border-radius:8px; line-height:1.35;
    opacity:.88; mix-blend-mode:multiply; }
  .carimbo .idioma { font-size:21px; letter-spacing:.2em; display:block; }
  .carimbo .veredito { font-size:15px; letter-spacing:.26em; display:block; }
  .carimbo .cob { font-size:12px; display:block; }
  .carimbo.aprovado { color:#1e7a4c; } .carimbo.negado { color:#b03a2e; }
  .carimbo.base { color:#16294d; border-style:solid; }
  .carimbo.ativo { opacity:1; outline:2px dashed rgba(90,74,40,.55); outline-offset:4px; }
  .entrada { position:absolute; top:22px; right:30px; transform:rotate(9deg); color:#28518f;
    border:2px solid #28518f; border-radius:6px; padding:5px 10px; font-family:monospace;
    font-size:11px; letter-spacing:.14em; text-align:center; opacity:.8; mix-blend-mode:multiply; }
  .detalhe { font-family:monospace; font-size:13px; line-height:31px; white-space:pre-wrap;
    word-break:break-word; min-height:186px; }
  .detalhe .falta { color:#b03a2e; } .detalhe .ok { color:#1e7a4c; }
  .controles { display:flex; gap:10px; flex-wrap:wrap; align-items:center; margin-top:6px; }
  .controles button { font-family:Georgia,serif; font-size:14px; cursor:pointer;
    background:#16294d; color:#e8cf8a; border:1px solid #c9a227; border-radius:4px; padding:7px 16px; }
  .controles button:hover { background:#1e3a68; }
  .controles label { font-size:13px; color:#5a4a28; }
  .controles input { width:64px; font-family:monospace; padding:6px; border:1px solid #b3a37c;
    background:#fffdf4; border-radius:3px; }
  textarea { width:100%; height:92px; margin-top:10px; font-family:monospace; font-size:12px;
    background:rgba(255,253,244,.75); border:1px solid #b3a37c; border-radius:3px; padding:8px;
    color:#33302a; }
  .rodape-pag { display:flex; justify-content:space-between; color:#8a7a55; font-size:12px;
    margin-top:12px; font-style:italic; }
  @media (max-width:760px){ .passaporte{flex-direction:column} .capa{flex:none}
    .lombada{flex:0 0 18px} .lombada i{display:none} }
</style>
</head>
<body>
<main class="passaporte" aria-label="Passaporte aberto do ARA 416">
  <section class="capa">
    <div class="pais">República das Traduções</div>
    <h1>PASSAPORTE</h1>
    <div class="slogan">Nenhuma chave sem visto.</div>
    <svg class="brasao" viewBox="0 0 118 132" role="img" aria-label="Brasão desenhado">
      <path d="M59 6 L104 20 V62 C104 96 84 116 59 126 C34 116 14 96 14 62 V20 Z"
        fill="none" stroke="#c9a227" stroke-width="3"/>
      <path d="M59 16 L94 27 V61 C94 89 78 106 59 114 C40 106 24 89 24 61 V27 Z"
        fill="rgba(201,162,39,.12)" stroke="#c9a227" stroke-width="1.4"/>
      <circle cx="59" cy="58" r="24" fill="none" stroke="#e8cf8a" stroke-width="2"/>
      <ellipse cx="59" cy="58" rx="11" ry="24" fill="none" stroke="#e8cf8a" stroke-width="1.4"/>
      <line x1="35" y1="58" x2="83" y2="58" stroke="#e8cf8a" stroke-width="1.4"/>
      <path d="M41 42 Q59 50 77 42 M41 74 Q59 66 77 74" fill="none" stroke="#e8cf8a" stroke-width="1.4"/>
      <path d="M59 22 l3.2 6.6 7.3 1 -5.3 5.1 1.3 7.2 -6.5-3.4 -6.5 3.4 1.3-7.2 -5.3-5.1 7.3-1 Z"
        fill="#c9a227"/>
      <path d="M26 104 q-8-16 -4-34 M92 104 q8-16 4-34" fill="none" stroke="#c9a227" stroke-width="2"/>
      <text x="59" y="104" text-anchor="middle" font-family="monospace" font-size="13"
        fill="#e8cf8a" letter-spacing="3">416</text>
    </svg>
    <div class="foto" aria-label="Foto do titular">
      <svg viewBox="0 0 104 128">
        <rect width="104" height="128" fill="#c8cfd6"/>
        <circle cx="52" cy="48" r="21" fill="#8a97a3"/>
        <path d="M14 128 C20 94 36 84 52 84 C68 84 84 94 90 128 Z" fill="#5d6b78"/>
        <text x="52" y="122" text-anchor="middle" font-family="monospace" font-size="9"
          fill="#e8eef2">i18n</text>
      </svg>
      <div class="carimbo-foto">ENTRADA<br>416</div>
    </div>
    <div class="campos">
      TITULAR / HOLDER<br><b>ARA 416 — AUDITOR DE i18n</b><br>
      TIPO / TYPE &nbsp;<b>P</b> &nbsp; PAÍS / COUNTRY &nbsp;<b>LOC</b><br>
      Nº / No. &nbsp;<b>4160 · 127.0.0.1</b><br>
      VALIDADE &nbsp;<b>ENQUANTO HOUVER CHAVE</b>
    </div>
    <div class="mrz">P&lt;LOCARA416&lt;&lt;AUDITOR&lt;DE&lt;I18N&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;<br>
    4160LOCAL&lt;&lt;127001&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;&lt;04</div>
  </section>
  <div class="lombada" id="lombada" aria-hidden="true"></div>
  <section class="paginas">
    <div class="entrada">VISTO DE ENTRADA<br>LOCAL · SEM NUVEM</div>
    <h2>Vistos por idioma</h2>
    <p class="sub" id="resumo">carregando o exemplo embutido…</p>
    <div class="carimbos" id="carimbos"></div>
    <div class="detalhe" id="detalhe"></div>
    <div class="controles">
      <button id="btn-exemplo" type="button">Carimbar o exemplo</button>
      <button id="btn-auditar" type="button">Auditar o JSON abaixo</button>
      <label>base <input id="base" value="pt" maxlength="12"></label>
    </div>
    <textarea id="entrada" spellcheck="false"
      aria-label="JSON com um objeto por idioma"></textarea>
    <div class="rodape-pag"><span>ARA 416 · Passaporte</span>
      <span>página 416 — clique num carimbo para ver o visto</span></div>
  </section>
</main>
<script>
const $ = id => document.getElementById(id);
for (let i = 0; i < 9; i++) {
  const furo = document.createElement('i');
  furo.style.top = (36 + i * 72) + 'px';
  $('lombada').appendChild(furo);
}
let relatorio = null;
const rotacoes = [-7, 5, -4, 8, -9, 3, -6, 7];
function esc(s){ return String(s).replace(/[&<>"]/g, c =>
  ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function lista(titulo, itens, classe) {
  if (!itens.length) return '';
  return titulo + ' (' + itens.length + '): ' +
    itens.map(i => '<span class="' + classe + '">' + esc(i) + '</span>').join(', ') + '\n';
}
function mostrar(item) {
  document.querySelectorAll('.carimbo').forEach(c =>
    c.classList.toggle('ativo', c.dataset.idioma === item.idioma));
  let txt = '';
  if (item.eh_base) {
    txt = 'idioma base — ' + item.chaves_base + ' chaves de referência.\n' +
      'todos os outros vistos são conferidos contra esta página.';
  } else {
    txt = item.idioma + ': cobertura ' + item.cobertura.toFixed(1) + '% (' +
      item.validas + '/' + item.chaves_base + ' chaves válidas) — ' +
      item.carimbo + '\n';
    txt += lista('faltantes', item.faltantes, 'falta');
    txt += lista('órfãs (não existem na base)', item.orfas, 'falta');
    txt += lista('vazias', item.vazias, 'falta');
    txt += lista('inválidas (não são texto)', item.invalidas, 'falta');
    txt += lista('plural ausente', item.plural_ausente, 'falta');
    for (const d of item.placeholders_divergentes) {
      txt += 'placeholder ' + esc(d.chave) + ': esperado {' +
        d.esperados.join('}, {') + '}, obtido {' + d.obtidos.join('}, {') + '}\n';
    }
    txt += lista('suspeitas de não traduzidas',
      item.suspeitas_nao_traduzidas, 'falta');
    if (!item.problemas) txt += '<span class="ok">nenhum problema — visto concedido.</span>';
  }
  $('detalhe').innerHTML = txt;
}
function renderizar(rel) {
  relatorio = rel;
  const r = rel.resumo;
  $('resumo').textContent = 'base ' + rel.base + ' · ' + rel.chaves_base +
    ' chaves · ' + r.aprovados + ' aprovado(s), ' + r.negados +
    ' negado(s) · ' + r.problemas + ' problema(s) · cobertura média ' +
    r.cobertura_media.toFixed(1) + '% (limiar ' + rel.limiar_aprovacao + '%)';
  const caixa = $('carimbos');
  caixa.innerHTML = '';
  rel.idiomas.forEach((item, i) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'carimbo ' + (item.eh_base ? 'base' :
      item.carimbo === 'APROVADO' ? 'aprovado' : 'negado');
    b.dataset.idioma = item.idioma;
    b.style.transform = 'rotate(' + rotacoes[i % rotacoes.length] + 'deg)';
    b.innerHTML = '<span class="idioma">' + esc(item.idioma) + '</span>' +
      '<span class="veredito">' + (item.eh_base ? 'BASE' : item.carimbo) + '</span>' +
      '<span class="cob">' + item.cobertura.toFixed(1) + '% · ' +
      item.problemas + ' problema(s)</span>';
    b.addEventListener('click', () => mostrar(item));
    caixa.appendChild(b);
  });
  mostrar(rel.idiomas.find(i => !i.eh_base) || rel.idiomas[0]);
}
async function carregarExemplo() {
  const resp = await fetch('/api/demo');
  renderizar(await resp.json());
}
$('btn-exemplo').addEventListener('click', carregarExemplo);
$('btn-auditar').addEventListener('click', async () => {
  let arquivos;
  try { arquivos = JSON.parse($('entrada').value); }
  catch (e) { $('detalhe').textContent = 'JSON inválido: ' + e.message; return; }
  const resp = await fetch('/api/auditar', { method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ base: $('base').value.trim() || 'pt', arquivos }) });
  const dados = await resp.json();
  if (!resp.ok) { $('detalhe').textContent = 'erro ' + resp.status + ': ' + dados.erro; return; }
  renderizar(dados);
});
$('entrada').value = JSON.stringify({
  pt: { saudacao: 'Olá, {nome}!', sair: 'Sair' },
  en: { saudacao: 'Hello, {name}!' }
}, null, 2);
carregarExemplo();
</script>
</body>
</html>
"""


# --------------------------------------------------------------- servidor

class Manipulador(BaseHTTPRequestHandler):
    server_version = f"ARA416/{VERSAO}"

    def log_message(self, *args):  # silêncio: ferramenta local
        pass

    def _enviar(self, codigo, corpo, tipo="application/json; charset=utf-8"):
        dados = corpo if isinstance(corpo, bytes) else corpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(dados)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(dados)

    def _json(self, codigo, obj):
        self._enviar(codigo, json.dumps(obj, ensure_ascii=False, indent=2))

    def _erro(self, codigo, mensagem):
        self._json(codigo, {"erro": mensagem})

    def do_GET(self):
        rota = urlparse(self.path).path
        if rota == "/":
            self._enviar(200, PAGINA, "text/html; charset=utf-8")
        elif rota == "/api/saude":
            self._json(200, {"ok": True, "versao": VERSAO, "slogan": SLOGAN})
        elif rota == "/api/demo":
            self._json(200, relatorio_demo())
        elif rota == "/api/grafico.svg":
            self._enviar(200, grafico_svg(), "image/svg+xml; charset=utf-8")
        else:
            self._erro(404, f"rota não encontrada: {rota}")

    def do_POST(self):
        rota = urlparse(self.path).path
        if rota != "/api/auditar":
            self._erro(404, f"rota não encontrada: {rota}")
            return
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            tamanho = 0
        if tamanho <= 0 or tamanho > LIMITE_CORPO:
            self._erro(400, "corpo vazio ou grande demais (máx. 1 MB)")
            return
        try:
            pedido = json.loads(self.rfile.read(tamanho).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._erro(400, f"JSON inválido: {exc}")
            return
        if not isinstance(pedido, dict) or "arquivos" not in pedido:
            self._erro(400, 'esperado {"base": "pt", "arquivos": '
                            '{"pt": {...}, "en": {...}}}')
            return
        base = pedido.get("base", "pt")
        if not isinstance(base, str) or not base:
            self._erro(400, "'base' precisa ser o código do idioma base")
            return
        try:
            self._json(200, auditar(pedido["arquivos"], base=base))
        except ValueError as exc:
            self._erro(400, str(exc))

    def _metodo_nao_permitido(self):
        self._erro(405, f"método não permitido: {self.command}")

    do_PUT = _metodo_nao_permitido
    do_DELETE = _metodo_nao_permitido
    do_PATCH = _metodo_nao_permitido


def criar_servidor(porta=PORTA_PADRAO):
    """Servidor só em 127.0.0.1 — nada é exposto à rede."""
    return ThreadingHTTPServer((HOST, porta), Manipulador)


def servir(porta=PORTA_PADRAO):
    servidor = criar_servidor(porta)
    print(f"ARA 416 Passaporte em http://{HOST}:{porta} (Ctrl+C para parar)")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


# -------------------------------------------------------------------- CLI

AJUDA = f"""ARA 416 — Passaporte · {SLOGAN}
Auditor de i18n local: compara arquivos JSON de tradução com o idioma base.

Uso:
  ara416 demo                 audita o exemplo embutido (pt/fr/en/es/de)
  ara416 scan <pasta> [--base pt] [--json]
                              audita <pasta>/*.json (um idioma por arquivo);
                              sai 1 se algum idioma for NEGADO ou houver erro
  ara416 serve [--porta {PORTA_PADRAO}]   passaporte aberto em http://{HOST}:{PORTA_PADRAO}
  ara416 grafico              imprime o SVG de cobertura (assets/grafico.svg)
  ara416 help                 esta ajuda
  ara416 --version            versão

Cobertura = chaves presentes e não vazias / chaves da base.
Carimbo APROVADO exige cobertura >= {LIMIAR_APROVACAO:.0f}%.
Tudo roda na sua máquina: nenhum arquivo de tradução sai dela.
"""


def imprimir_relatorio(rel):
    print(f"ARA 416 — Passaporte · {SLOGAN}")
    print(f"base {rel['base']} · {rel['chaves_base']} chaves · "
          f"limiar de aprovação {rel['limiar_aprovacao']:.0f}%")
    for item in rel["idiomas"]:
        marca = "BASE    " if item["eh_base"] else item["carimbo"].ljust(8)
        print(f"\n[{marca}] {item['idioma']} — cobertura "
              f"{item['cobertura']:.1f}% ({item['validas']}/"
              f"{item['chaves_base']} válidas, {item['problemas']} problema(s))")
        if item["eh_base"]:
            continue
        for rotulo, chave in (("faltantes", "faltantes"),
                              ("órfãs", "orfas"),
                              ("vazias", "vazias"),
                              ("inválidas", "invalidas"),
                              ("plural ausente", "plural_ausente"),
                              ("suspeitas não traduzidas",
                               "suspeitas_nao_traduzidas")):
            if item[chave]:
                print(f"  {rotulo} ({len(item[chave])}): "
                      + ", ".join(item[chave]))
        for div in item["placeholders_divergentes"]:
            print(f"  placeholder {div['chave']}: esperado "
                  f"{{{', '.join(div['esperados'])}}}, obtido "
                  f"{{{', '.join(div['obtidos'])}}}")
    r = rel["resumo"]
    print(f"\nresumo: {r['aprovados']} aprovado(s), {r['negados']} negado(s), "
          f"{r['problemas']} problema(s), cobertura média "
          f"{r['cobertura_media']:.1f}%")
    for erro in rel.get("erros", []):
        print(f"erro ao ler {erro['arquivo']}: {erro['erro']}")


def _opcao(args, nome, padrao=None):
    if nome in args:
        i = args.index(nome)
        if i + 1 < len(args):
            return args[i + 1]
    return padrao


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("help", "--help", "-h"):
        print(AJUDA)
        return 0
    comando, resto = args[0], args[1:]
    if comando in ("--version", "version"):
        print(f"ara416 {VERSAO}")
        return 0
    if comando == "demo":
        imprimir_relatorio(relatorio_demo())
        return 0
    if comando == "grafico":
        sys.stdout.write(grafico_svg())
        return 0
    if comando == "serve":
        porta = _opcao(resto, "--porta", str(PORTA_PADRAO))
        try:
            porta = int(porta)
        except ValueError:
            print(f"porta inválida: {porta}", file=sys.stderr)
            return 2
        return servir(porta)
    if comando == "scan":
        posicionais = [a for a in resto if not a.startswith("--")]
        # --base consome o valor seguinte; ele não é posicional
        base = _opcao(resto, "--base", "pt")
        if base in posicionais and "--base" in resto:
            posicionais.remove(base)
        if not posicionais:
            print("uso: ara416 scan <pasta> [--base pt] [--json]",
                  file=sys.stderr)
            return 2
        try:
            rel = varrer_pasta(posicionais[0], base=base)
        except ValueError as exc:
            print(f"erro: {exc}", file=sys.stderr)
            return 2
        if "--json" in resto:
            print(json.dumps(rel, ensure_ascii=False, indent=2))
        else:
            imprimir_relatorio(rel)
        return 1 if (rel["resumo"]["negados"] or rel.get("erros")) else 0
    print(f"comando desconhecido: {comando}\n\n{AJUDA}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
