"""A roleta: um menu circular em fatias de anel, como os menus de jogo.

Este arquivo só calcula e desenha (não abre janela nem conhece o Windows):
- Medidas: tamanhos do anel, já ajustados à escala da tela
- estado_na_roleta(): dado onde o mouse está, diz qual fatia está sob ele
- obter_imagens(): desenha o anel em cada estado (nada destacado, cada fatia
  destacada, centro = cancelar). Os desenhos ficam guardados para reaproveitar.

Convenção dos ângulos: como na tela (o eixo y cresce para baixo), 0° é a
direita e os ângulos crescem no sentido horário. A 1ª fatia fica no topo (-90°).
"""
import math
import threading

from PIL import Image, ImageDraw, ImageFont

SUPERAMOSTRAGEM = 4   # o desenho é feito 4x maior e depois reduzido: bordas suaves
MOVIMENTO_MINIMO = 8  # px que o mouse precisa andar para valer como escolha

# Cores (r, g, b, transparência). Quanto menor o último número, mais se enxerga o fundo.
COR_FATIA = (30, 32, 38, 228)
COR_DESTAQUE = (30, 136, 229, 250)
COR_SEPARADOR = (10, 10, 14, 215)
COR_TEXTO = (240, 242, 245, 255)
COR_CENTRO = (22, 23, 27, 232)
COR_TEXTO_CENTRO = (175, 181, 193, 255)
COR_CANCELAR = (198, 40, 40, 245)
COR_X = (255, 255, 255, 255)


class Medidas:
    """Tamanhos do anel. 'escala' acompanha a ampliação do Windows (125%, 150%...)."""

    def __init__(self, escala=1.0):
        self.escala = escala
        self.r_ext = round(128 * escala)        # raio externo
        self.r_int = round(46 * escala)         # raio do buraco do meio (zona de cancelar)
        self.crescimento = round(9 * escala)    # quanto a fatia destacada cresce para fora
        self.metade = self.r_ext + self.crescimento + round(6 * escala)
        self.tamanho = 2 * self.metade          # a imagem é um quadrado tamanho x tamanho
        self.alcance = round(1.7 * self.r_ext)  # mais longe que isso: não escolhe nada


def indice_da_fatia(dx, dy, quantidade):
    """Qual fatia (0 = a do topo, seguindo no sentido horário) fica na direção (dx, dy)?"""
    passo = 360 / quantidade
    angulo = (math.degrees(math.atan2(dy, dx)) + 90 + passo / 2) % 360
    return int(angulo // passo) % quantidade


def estado_na_roleta(medidas, quantidade, centro, origem, ponto):
    """O que está sob o mouse?

    Devolve o número da fatia, "centro" (zona de cancelar) ou None (nada).
    centro: onde está o centro do anel na tela. origem: onde o mouse estava
    quando a roleta abriu. ponto: onde o mouse está agora.

    Enquanto o mouse não andou MOVIMENTO_MINIMO px desde a origem, não conta
    nada: assim soltar o botão sem mexer nunca escolhe por engano.
    """
    if math.hypot(ponto[0] - origem[0], ponto[1] - origem[1]) < MOVIMENTO_MINIMO:
        return None
    dx, dy = ponto[0] - centro[0], ponto[1] - centro[1]
    distancia = math.hypot(dx, dy)
    if distancia > medidas.alcance:
        return None
    if distancia < medidas.r_int:
        return "centro"
    return indice_da_fatia(dx, dy, quantidade)


# ---------- Desenho ----------

def _fonte(tamanho):
    for nome in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tamanho)
    except TypeError:  # Pillow antigo, sem o parâmetro size
        return ImageFont.load_default()


def _pontos_do_arco(centro, raio, inicio, fim, escala_ss):
    passos = max(2, int(abs(fim - inicio) / 1.5))
    pontos = []
    for k in range(passos + 1):
        angulo = math.radians(inicio + (fim - inicio) * k / passos)
        pontos.append((centro + raio * escala_ss * math.cos(angulo),
                       centro + raio * escala_ss * math.sin(angulo)))
    return pontos


def _mascara_da_fatia(m, r_ext, inicio, fim):
    """Máscara (preto e branco) de uma fatia de anel, com borda suave."""
    ss = SUPERAMOSTRAGEM
    lado = m.tamanho * ss
    centro = m.metade * ss
    mascara = Image.new("L", (lado, lado), 0)
    externo = _pontos_do_arco(centro, r_ext, inicio, fim, ss)
    interno = _pontos_do_arco(centro, m.r_int, fim, inicio, ss)  # volta pelo lado de dentro
    ImageDraw.Draw(mascara).polygon(externo + interno, fill=255)
    return mascara.resize((m.tamanho, m.tamanho), Image.Resampling.BOX)


def _mascara_do_disco(m, raio):
    ss = SUPERAMOSTRAGEM
    lado = m.tamanho * ss
    c = m.metade * ss
    mascara = Image.new("L", (lado, lado), 0)
    ImageDraw.Draw(mascara).ellipse([c - raio * ss, c - raio * ss, c + raio * ss, c + raio * ss], fill=255)
    return mascara.resize((m.tamanho, m.tamanho), Image.Resampling.BOX)


def _pintar(mascara, cor):
    """Uma camada RGBA da cor dada, visível só onde a máscara é branca."""
    camada = Image.new("RGBA", mascara.size, cor[:3] + (0,))
    camada.putalpha(mascara.point(lambda v: v * cor[3] // 255))
    return camada


def _texto_em(camada, ponto, texto, fonte, cor):
    """Escreve 'texto' centralizado em 'ponto' (centro da tinta, não da caixa da fonte)."""
    mascara = Image.new("L", camada.size, 0)
    desenho = ImageDraw.Draw(mascara)
    esquerda, topo, direita, base = desenho.textbbox((0, 0), texto, font=fonte)
    desenho.text((ponto[0] - (esquerda + direita) / 2, ponto[1] - (topo + base) / 2),
                 texto, font=fonte, fill=255)
    camada.paste(Image.new("RGBA", camada.size, cor), (0, 0), mascara)


def _mascara_de_linhas(m, linhas, espessura):
    """Máscara de linhas retas [((x1,y1),(x2,y2)), ...] (coordenadas na escala normal)."""
    ss = SUPERAMOSTRAGEM
    lado = m.tamanho * ss
    mascara = Image.new("L", (lado, lado), 0)
    desenho = ImageDraw.Draw(mascara)
    for (x1, y1), (x2, y2) in linhas:
        desenho.line([(x1 * ss, y1 * ss), (x2 * ss, y2 * ss)], fill=255, width=max(1, round(espessura * ss)))
    return mascara.resize((m.tamanho, m.tamanho), Image.Resampling.BOX)


def _ponto_na_direcao(m, angulo, raio):
    a = math.radians(angulo)
    return m.metade + raio * math.cos(a), m.metade + raio * math.sin(a)


class Imagens:
    """O resultado: as medidas e uma imagem RGBA para cada estado da roleta."""

    def __init__(self, medidas, estados):
        self.medidas = medidas
        self.estados = estados  # {None: ..., "centro": ..., 0: ..., 1: ..., ...}


def _renderizar(formatos, origem, escala):
    m = Medidas(escala)
    n = len(formatos)
    passo = 360 / n
    tamanho = (m.tamanho, m.tamanho)
    fonte_fatia = _fonte(round(15 * escala))
    fonte_centro = _fonte(round(17 * escala))
    raio_do_texto = (m.r_int + m.r_ext) / 2

    base = Image.new("RGBA", tamanho, (0, 0, 0, 0))
    destaques = []
    for i, formato in enumerate(formatos):
        meio = -90 + i * passo  # a 1ª fatia fica no topo
        inicio, fim = meio - passo / 2, meio + passo / 2
        posicao_do_texto = _ponto_na_direcao(m, meio, raio_do_texto)

        normal = _pintar(_mascara_da_fatia(m, m.r_ext, inicio, fim), COR_FATIA)
        _texto_em(normal, posicao_do_texto, formato.upper(), fonte_fatia, COR_TEXTO)
        base = Image.alpha_composite(base, normal)

        # a fatia destacada é maior: "salta" para fora do anel
        grande = _pintar(_mascara_da_fatia(m, m.r_ext + m.crescimento, inicio, fim), COR_DESTAQUE)
        _texto_em(grande, _ponto_na_direcao(m, meio, raio_do_texto + m.crescimento / 2),
                  formato.upper(), fonte_fatia, COR_TEXTO)
        destaques.append(grande)

    if n > 1:  # linhas finas entre as fatias
        linhas = []
        for i in range(n):
            borda = -90 + i * passo - passo / 2
            linhas.append((_ponto_na_direcao(m, borda, m.r_int), _ponto_na_direcao(m, borda, m.r_ext)))
        separadores = _pintar(_mascara_de_linhas(m, linhas, 2 * escala), COR_SEPARADOR)
        base = Image.alpha_composite(base, separadores)

    raio_do_disco = m.r_int - round(5 * escala)
    disco = _mascara_do_disco(m, raio_do_disco)
    centro_normal = _pintar(disco, COR_CENTRO)
    _texto_em(centro_normal, (m.metade, m.metade), origem, fonte_centro, COR_TEXTO_CENTRO)

    centro_cancelar = _pintar(disco, COR_CANCELAR)
    abertura = raio_do_disco * 0.36
    c = m.metade
    xis = _mascara_de_linhas(m, [((c - abertura, c - abertura), (c + abertura, c + abertura)),
                                 ((c - abertura, c + abertura), (c + abertura, c - abertura))],
                             3.2 * escala)
    centro_cancelar.paste(Image.new("RGBA", tamanho, COR_X), (0, 0), xis)

    estados = {
        None: Image.alpha_composite(base, centro_normal),
        "centro": Image.alpha_composite(base, centro_cancelar),
    }
    for i, grande in enumerate(destaques):
        estados[i] = Image.alpha_composite(Image.alpha_composite(base, grande), centro_normal)
    return Imagens(m, estados)


_guardadas = {}
_trava = threading.Lock()


def obter_imagens(formatos, origem, escala=1.0):
    """Devolve as imagens da roleta, desenhando só na primeira vez.

    formatos: os destinos, na ordem das fatias. origem: o texto do centro (ex.: "PDF").
    """
    chave = (tuple(formatos), origem, round(escala, 2))
    with _trava:
        if chave in _guardadas:
            return _guardadas[chave]
    imagens = _renderizar(tuple(formatos), origem, escala)  # demora um pouco: fora da trava
    with _trava:
        _guardadas[chave] = imagens
    return imagens
