#!/usr/bin/env python3
"""Gera assets/demo.gif e assets/print.png (820x460) com Pillow.

Desenha o passaporte aberto sobre a mesa de madeira: capa azul-marinho
com brasão dourado e foto à esquerda, lombada perfurada no meio e, à
direita, as páginas pautadas recebendo um carimbo rotacionado por
idioma (fr APROVADO; en/es/de NEGADO) — os valores reais da demo.
Determinístico: mesmos dados, mesmos pixels.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

RAIZ = Path(__file__).resolve().parent.parent
LARGURA, ALTURA = 820, 460

MESA = (84, 62, 40)
MESA_ESCURA = (66, 48, 30)
MARINHO = (22, 41, 77)
MARINHO_ESCURO = (15, 30, 58)
OURO = (201, 162, 39)
OURO_CLARO = (232, 207, 138)
PAPEL = (246, 239, 221)
PAUTA = (170, 190, 215)
TINTA = (51, 48, 42)
VERDE = (30, 122, 76)
VERMELHO = (176, 58, 46)
AZUL_CARIMBO = (40, 81, 143)

SERIF = "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf"
SERIF_B = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
SERIF_I = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf"
MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"


def fonte(caminho, tamanho):
    return ImageFont.truetype(caminho, tamanho)


# (idioma, veredito, cobertura, cor, rotação) — valores reais da demo
CARIMBOS = [
    ("fr", "APROVADO", "100.0%", VERDE, -6),
    ("en", "NEGADO", "83.3%", VERMELHO, 5),
    ("es", "NEGADO", "66.7%", VERMELHO, -8),
    ("de", "NEGADO", "25.0%", VERMELHO, 7),
]


def brasao(d, cx, cy):
    d.polygon([(cx, cy - 46), (cx + 36, cy - 34), (cx + 36, cy + 8),
               (cx + 20, cy + 34), (cx, cy + 44), (cx - 20, cy + 34),
               (cx - 36, cy + 8), (cx - 36, cy - 34)],
              outline=OURO, width=3)
    d.ellipse([cx - 21, cy - 24, cx + 21, cy + 18], outline=OURO_CLARO, width=2)
    d.ellipse([cx - 9, cy - 24, cx + 9, cy + 18], outline=OURO_CLARO, width=1)
    d.line([cx - 21, cy - 3, cx + 21, cy - 3], fill=OURO_CLARO, width=1)
    d.polygon([(cx, cy - 40), (cx + 3, cy - 33), (cx + 10, cy - 32),
               (cx + 5, cy - 27), (cx + 6, cy - 20), (cx, cy - 24),
               (cx - 6, cy - 20), (cx - 5, cy - 27), (cx - 10, cy - 32),
               (cx - 3, cy - 33)], fill=OURO)


def carimbo(idioma, veredito, cobertura, cor, rotacao):
    """Um carimbo de fronteira como camada RGBA rotacionada."""
    camada = Image.new("RGBA", (148, 88), (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    rgba = cor + (225,)
    d.rounded_rectangle([4, 4, 144, 84], radius=9, outline=rgba, width=3)
    d.rounded_rectangle([11, 11, 137, 77], radius=6, outline=rgba, width=1)
    d.text((74, 27), idioma, font=fonte(MONO_B, 26), fill=rgba, anchor="mm")
    d.text((74, 53), veredito, font=fonte(MONO_B, 17), fill=rgba, anchor="mm")
    d.text((74, 71), cobertura, font=fonte(MONO, 13), fill=rgba, anchor="mm")
    return camada.rotate(rotacao, resample=Image.BICUBIC, expand=True)


def quadro(revelados):
    img = Image.new("RGB", (LARGURA, ALTURA), MESA)
    d = ImageDraw.Draw(img)
    for x in range(0, LARGURA, 118):  # tábuas da mesa
        d.line([x, 0, x - 26, ALTURA], fill=MESA_ESCURA, width=3)

    # sombra e corpo do passaporte aberto
    d.rounded_rectangle([66, 42, 766, 430], radius=16, fill=(40, 28, 16))
    d.rounded_rectangle([58, 32, 758, 420], radius=16, fill=PAPEL)
    # capa azul-marinho (esquerda)
    d.rounded_rectangle([58, 32, 392, 420], radius=16, fill=MARINHO)
    d.rectangle([360, 32, 392, 420], fill=MARINHO)
    d.rectangle([330, 32, 392, 420], fill=MARINHO_ESCURO)
    d.rounded_rectangle([72, 46, 378, 406], radius=11, outline=OURO, width=2)
    d.text((225, 72), "REPÚBLICA DAS TRADUÇÕES", font=fonte(SERIF, 12),
           fill=OURO_CLARO, anchor="mm")
    d.text((225, 102), "PASSAPORTE", font=fonte(SERIF_B, 31),
           fill=OURO_CLARO, anchor="mm")
    d.text((225, 130), "Nenhuma chave sem visto.", font=fonte(SERIF_I, 15),
           fill=(205, 178, 106), anchor="mm")
    brasao(d, 225, 196)
    # foto do titular com carimbo de entrada por cima
    d.rectangle([182, 256, 268, 362], fill=(200, 207, 214),
                outline=OURO_CLARO, width=3)
    d.ellipse([206, 276, 244, 314], fill=(138, 151, 163))
    d.polygon([(188, 362), (202, 328), (248, 328), (262, 362)],
              fill=(93, 107, 120))
    d.text((225, 386), "ARA 416 · i18n · base pt · 12 chaves",
           font=fonte(MONO, 12), fill=OURO_CLARO, anchor="mm")

    # lombada com perfurações
    d.rectangle([392, 32, 414, 420], fill=(222, 210, 178))
    for i in range(6):
        y = 66 + i * 62
        d.ellipse([397, y, 409, y + 12], fill=(58, 44, 28))

    # páginas pautadas (direita)
    for y in range(96, 412, 30):
        d.line([430, y, 742, y], fill=PAUTA, width=1)
    d.text((436, 62), "VISTOS POR IDIOMA", font=fonte(SERIF, 18),
           fill=(90, 74, 40))
    d.text((436, 86), "1 aprovado · 3 negados · 19 problemas",
           font=fonte(SERIF_I, 14), fill=(122, 108, 76))
    # carimbo de entrada no canto da página
    entrada = carimbo("ENTRADA", "LOCAL", "sem nuvem", AZUL_CARIMBO, 8)
    entrada = entrada.resize((int(entrada.width * 0.52),
                              int(entrada.height * 0.52)))
    img.paste(entrada, (652, 34), entrada)

    posicoes = [(434, 114), (592, 120), (438, 230), (594, 236)]
    for i in range(revelados):
        idioma, veredito, cobertura, cor, rot = CARIMBOS[i]
        camada = carimbo(idioma, veredito, cobertura, cor, rot)
        img.paste(camada, posicoes[i], camada)

    if revelados == len(CARIMBOS):
        d = ImageDraw.Draw(img)
        d.text((436, 372), "en: {nome} virou {name} · falta menu.ajuda",
               font=fonte(MONO, 12), fill=TINTA)
        d.text((436, 398), "es: plural itens_one ausente · de: 25.0%",
               font=fonte(MONO, 12), fill=TINTA)
    return img


def main():
    quadros = [quadro(n) for n in range(len(CARIMBOS) + 1)]
    quadros[-1].save(RAIZ / "assets" / "print.png")
    quadros[0].save(
        RAIZ / "assets" / "demo.gif", save_all=True,
        append_images=quadros[1:] + [quadros[-1]] * 3,
        duration=[700, 650, 650, 650, 650, 900, 900, 1400], loop=0)
    print("assets/demo.gif e assets/print.png gerados (820x460)")


if __name__ == "__main__":
    main()
