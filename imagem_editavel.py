"""Lógica do editor de imagem: riscar, marca-texto, formas, texto, cortar,
redimensionar, girar, desfazer/refazer e salvar.

Não tem janela nem mouse: só trabalha com a imagem. A janela fica em
janela_editor.py e chama estas funções. Todas as posições são em PIXELS DA
IMAGEM (não da tela).
"""
import math
import os
import threading

from PIL import Image, ImageChops, ImageDraw, ImageFont

LIMITE_LADO = 20000                    # px: maior largura/altura permitida
LIMITE_MEMORIA_DESFAZER = 400_000_000  # bytes guardados para o "desfazer"
LIMITE_AREA_SUAVIZACAO = 25_000_000    # px da máscara usada para suavizar o traço


def _rgb(cor):
    """Aceita '#rrggbb' ou uma tupla (r, g, b) e devolve (r, g, b)."""
    if isinstance(cor, str):
        cor = cor.lstrip("#")
        return tuple(int(cor[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(cor)


def _fonte(tamanho):
    for nome in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=tamanho)
    except TypeError:  # Pillow antigo, sem o parâmetro size
        return ImageFont.load_default()


class SalvamentoInicial:
    """Acompanha a gravação do arquivo que acontece em segundo plano enquanto
    o editor já está aberto (a imagem chega pela memória, antes de ir pro disco)."""

    def __init__(self):
        self.concluido = threading.Event()
        self.falhou = False

    def terminar(self, deu_certo):
        self.falhou = not deu_certo
        self.concluido.set()

    def esperar(self, segundos=60):
        self.concluido.wait(segundos)


def _para_rgb(arquivo):
    """Converte para RGB; transparência vira fundo branco."""
    if arquivo.mode in ("RGBA", "LA", "P"):
        rgba = arquivo.convert("RGBA")
        fundo = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        return Image.alpha_composite(fundo, rgba).convert("RGB")
    return arquivo.convert("RGB")


class ImagemEditavel:
    def __init__(self, caminho, imagem=None, salvamento_inicial=None):
        """Abre o arquivo em 'caminho', ou usa 'imagem' (já na memória) se vier.

        Com 'imagem', o arquivo pode ainda não existir: salvamento_inicial
        avisa quando ele terminar de ser gravado.
        """
        self.caminho = caminho
        self.salvamento_inicial = salvamento_inicial
        if imagem is not None:
            self.imagem = _para_rgb(imagem)
        else:
            with Image.open(caminho) as arquivo:
                self.imagem = _para_rgb(arquivo)
        self._desfazer = []
        self._refazer = []
        self.alterada = False

    @property
    def precisa_salvar(self):
        """True se há alterações a salvar, ou se a gravação inicial falhou."""
        falhou = self.salvamento_inicial is not None and self.salvamento_inicial.falhou
        return self.alterada or falhou

    # ---------- Informações ----------

    @property
    def tamanho(self):
        return self.imagem.size

    @property
    def pode_desfazer(self):
        return bool(self._desfazer)

    @property
    def pode_refazer(self):
        return bool(self._refazer)

    # ---------- Desfazer / refazer ----------

    def _guardar(self):
        """Chamado ANTES de cada alteração: guarda uma cópia para o desfazer."""
        self._desfazer.append(self.imagem.copy())
        self._refazer.clear()
        bytes_por_copia = max(1, self.imagem.width * self.imagem.height * 3)
        limite = max(3, min(30, LIMITE_MEMORIA_DESFAZER // bytes_por_copia))
        while len(self._desfazer) > limite:
            self._desfazer.pop(0)
        self.alterada = True

    def desfazer(self):
        if not self._desfazer:
            return False
        self._refazer.append(self.imagem)
        self.imagem = self._desfazer.pop()
        self.alterada = True
        return True

    def refazer(self):
        if not self._refazer:
            return False
        self._desfazer.append(self.imagem)
        self.imagem = self._refazer.pop()
        self.alterada = True
        return True

    # ---------- Traços ----------

    def _mascara_do_traco(self, pontos, espessura):
        """Desenha o traço numa máscara em preto e branco, já suavizado.

        Devolve (mascara, (x0, y0)) ou None se o traço ficou fora da imagem.
        A máscara só cobre a área do traço, não a imagem inteira.
        """
        largura, altura = self.imagem.size
        raio = espessura / 2
        xs = [p[0] for p in pontos]
        ys = [p[1] for p in pontos]
        x0 = max(0, int(math.floor(min(xs) - raio)) - 2)
        y0 = max(0, int(math.floor(min(ys) - raio)) - 2)
        x1 = min(largura, int(math.ceil(max(xs) + raio)) + 2)
        y1 = min(altura, int(math.ceil(max(ys) + raio)) + 2)
        if x1 <= x0 or y1 <= y0:
            return None

        w, h = x1 - x0, y1 - y0
        area = w * h
        # Desenha maior e depois reduz: é isso que tira o serrilhado das bordas
        ampliacao = 3 if area * 9 <= LIMITE_AREA_SUAVIZACAO else 2 if area * 4 <= LIMITE_AREA_SUAVIZACAO else 1

        mascara = Image.new("L", (w * ampliacao, h * ampliacao), 0)
        desenho = ImageDraw.Draw(mascara)
        deslocados = [((x - x0) * ampliacao, (y - y0) * ampliacao) for x, y in pontos]
        if len(deslocados) > 1:
            desenho.line(deslocados, fill=255, width=max(1, round(espessura * ampliacao)))
        r = espessura * ampliacao / 2
        for x, y in deslocados:  # bolinha em cada ponto: pontas e curvas arredondadas
            desenho.ellipse([x - r, y - r, x + r, y + r], fill=255)

        if ampliacao > 1:
            # BOX = média simples da área: suaviza a borda sem criar "halo" em volta
            mascara = mascara.resize((w, h), Image.Resampling.BOX)
        return mascara, (x0, y0)

    def riscar(self, pontos, cor, espessura):
        """Caneta: traço sólido passando por todos os pontos."""
        resultado = self._mascara_do_traco(pontos, espessura)
        if resultado is None:
            return
        mascara, (x0, y0) = resultado
        self._guardar()
        cor_cheia = Image.new("RGB", mascara.size, _rgb(cor))
        self.imagem.paste(cor_cheia, (x0, y0), mascara)

    def marcar(self, pontos, cor, espessura):
        """Marca-texto: multiplica a cor com o que já existe, então o texto
        por baixo continua preto e legível (como um marca-texto de verdade)."""
        resultado = self._mascara_do_traco(pontos, espessura)
        if resultado is None:
            return
        mascara, (x0, y0) = resultado
        self._guardar()
        regiao = self.imagem.crop((x0, y0, x0 + mascara.width, y0 + mascara.height))
        tingida = ImageChops.multiply(regiao, Image.new("RGB", regiao.size, _rgb(cor)))
        self.imagem.paste(tingida, (x0, y0), mascara)

    def linha(self, a, b, cor, espessura):
        self.riscar([a, b], cor, espessura)

    def retangulo(self, a, b, cor, espessura):
        pontos = [a, (b[0], a[1]), b, (a[0], b[1]), a]
        self.riscar(pontos, cor, espessura)

    def texto(self, ponto, conteudo, cor, tamanho):
        if not conteudo or not conteudo.strip():
            return
        self._guardar()
        desenho = ImageDraw.Draw(self.imagem)
        desenho.multiline_text(ponto, conteudo, fill=_rgb(cor), font=_fonte(int(tamanho)))

    # ---------- Cortar, redimensionar, girar ----------

    def cortar(self, caixa):
        """caixa = (x0, y0, x1, y1) em pixels da imagem, em qualquer ordem."""
        x0, y0, x1, y1 = caixa
        largura, altura = self.imagem.size
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        x0, y0 = max(0, int(round(x0))), max(0, int(round(y0)))
        x1, y1 = min(largura, int(round(x1))), min(altura, int(round(y1)))
        if x1 - x0 < 2 or y1 - y0 < 2:
            raise ValueError("A área de corte é pequena demais.")
        self._guardar()
        self.imagem = self.imagem.crop((x0, y0, x1, y1))

    def redimensionar(self, largura, altura):
        largura, altura = int(largura), int(altura)
        if largura < 1 or altura < 1:
            raise ValueError("Largura e altura precisam ser maiores que zero.")
        if largura > LIMITE_LADO or altura > LIMITE_LADO:
            raise ValueError(f"O tamanho máximo de cada lado é {LIMITE_LADO} pixels.")
        self._guardar()
        self.imagem = self.imagem.resize((largura, altura), Image.Resampling.LANCZOS)

    def girar(self, horario=True):
        self._guardar()
        sentido = Image.Transpose.ROTATE_270 if horario else Image.Transpose.ROTATE_90
        self.imagem = self.imagem.transpose(sentido)

    # ---------- Salvar ----------

    def salvar(self, caminho=None):
        """Salva em PNG ou JPEG, conforme a extensão. Devolve o caminho usado."""
        if self.salvamento_inicial is not None:
            self.salvamento_inicial.esperar()  # não escreve junto com a gravação inicial
        caminho = caminho or self.caminho
        extensao = os.path.splitext(caminho)[1].lower()
        if extensao not in (".png", ".jpg", ".jpeg"):
            caminho += ".png"
            extensao = ".png"
        if extensao in (".jpg", ".jpeg"):
            self.imagem.save(caminho, "JPEG", quality=92)
        else:
            self.imagem.save(caminho, "PNG", compress_level=3)
        self.caminho = caminho
        self.alterada = False
        self.salvamento_inicial = None  # o arquivo agora está gravado de qualquer jeito
        return caminho
