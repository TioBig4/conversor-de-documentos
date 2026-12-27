"""Tema visual do editor: paleta do roxo ao branco e controles arredondados.

O Tk não desenha cantos arredondados (nem suaves). Aqui cada botão é uma
imagem desenhada com o Pillow (4x maior e depois reduzida, como na roleta),
e o texto fica por cima. O arquivo tem três partes:

1. Paleta de cores e estilos dos botões
2. Funções de desenho e de cálculo (sem janela: dá para testar)
3. Os controles: BotaoRedondo, BotaoDeFerramenta, BotaoDeCor e ControleDeslizante
"""
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageTk

# ---------------------------------------------------------------------
# 1. Paleta (do roxo mais escuro ao branco)
# ---------------------------------------------------------------------

ROXO_900 = "#2E1065"
ROXO_800 = "#4C1D95"
ROXO_700 = "#5B21B6"
ROXO_600 = "#7C3AED"   # a cor principal
ROXO_500 = "#8B5CF6"
ROXO_400 = "#A78BFA"
ROXO_300 = "#C4B5FD"
ROXO_200 = "#DDD6FE"
ROXO_100 = "#EDE9FE"
ROXO_50 = "#F5F3FF"
BRANCO = "#FFFFFF"

FUNDO_JANELA = ROXO_50
FUNDO_BARRA = ROXO_50
FUNDO_AREA = "#D9D2F2"   # em volta da imagem que está sendo editada
FUNDO_STATUS = ROXO_100
TEXTO = ROXO_900
TEXTO_SUAVE = ROXO_700
LINHA = ROXO_200
FONTE = "Segoe UI"

# Cada estilo tem 4 aparências: (cor do fundo, cor do texto, cor da borda)
ESTILOS = {
    "suave": {
        "normal": (ROXO_100, ROXO_900, ROXO_200),
        "hover": (ROXO_200, ROXO_900, ROXO_300),
        "pressionado": (ROXO_300, ROXO_900, ROXO_400),
        "desativado": ("#F3F0FA", "#B9AFD8", "#E9E4F5"),
    },
    "destaque": {
        "normal": (ROXO_600, BRANCO, ROXO_700),
        "hover": (ROXO_500, BRANCO, ROXO_600),
        "pressionado": (ROXO_700, BRANCO, ROXO_800),
        "desativado": (ROXO_300, ROXO_50, ROXO_300),
    },
}

# ---------------------------------------------------------------------
# 2. Desenho e cálculos (sem janela)
# ---------------------------------------------------------------------

SUPERAMOSTRAGEM = 4  # desenha 4x maior e reduz: bordas suaves


def hex_para_rgb(cor):
    """'#7C3AED' (ou uma tupla) vira (124, 58, 237)."""
    if not isinstance(cor, str):
        return tuple(cor)
    cor = cor.lstrip("#")
    return tuple(int(cor[i:i + 2], 16) for i in (0, 2, 4))


def estado_visual(desativado, pressionado, hover):
    """Qual das 4 aparências usar. Desativado vence; depois apertado; depois hover."""
    if desativado:
        return "desativado"
    if pressionado:
        return "pressionado"
    if hover:
        return "hover"
    return "normal"


def calcular_tamanho_do_botao(largura_do_texto, altura_da_linha, padx, pady, escala,
                              largura_minima=0):
    """Tamanho do botão em pixels, a partir do tamanho do texto e da ampliação da tela."""
    largura = max(round(largura_minima * escala), largura_do_texto + 2 * round(padx * escala))
    altura = altura_da_linha + 2 * round(pady * escala)
    return largura, altura


def imagem_do_botao(largura, altura, raio, cor_fundo, cor_pai, cor_borda=None, borda=1):
    """Retângulo de cantos arredondados, com borda suave, sobre a cor do 'pai'.

    O fundo da imagem é a cor do pai (e não transparente): assim as bordas
    suavizadas se misturam com a cor certa, sem "halo".
    """
    ss = SUPERAMOSTRAGEM
    raio = max(0, min(raio, largura // 2, altura // 2))
    imagem = Image.new("RGB", (largura * ss, altura * ss), hex_para_rgb(cor_pai))
    desenho = ImageDraw.Draw(imagem)
    caixa = [0, 0, largura * ss - 1, altura * ss - 1]
    if cor_borda:
        desenho.rounded_rectangle(caixa, radius=raio * ss, fill=hex_para_rgb(cor_borda))
        e = max(1, borda) * ss
        desenho.rounded_rectangle([e, e, largura * ss - 1 - e, altura * ss - 1 - e],
                                  radius=max(0, raio * ss - e), fill=hex_para_rgb(cor_fundo))
    else:
        desenho.rounded_rectangle(caixa, radius=raio * ss, fill=hex_para_rgb(cor_fundo))
    return imagem.resize((largura, altura), Image.Resampling.BOX)


def imagem_da_cor(tamanho, cor, cor_pai, marcado=False, hover=False, desativado=False):
    """Uma amostra de cor redonda. 'marcado' põe o anel roxo de selecionado."""
    ss = SUPERAMOSTRAGEM
    lado = tamanho * ss
    centro = lado / 2
    pai = hex_para_rgb(cor_pai)
    imagem = Image.new("RGB", (lado, lado), pai)
    desenho = ImageDraw.Draw(imagem)

    def disco(fracao, preenchimento):
        r = lado * fracao / 2
        desenho.ellipse([centro - r, centro - r, centro + r, centro + r],
                        fill=hex_para_rgb(preenchimento))

    if marcado:
        disco(0.98, ROXO_600)
        disco(0.80, BRANCO)
        disco(0.66, cor)
    else:
        grande = 0.86 if hover else 0.76
        disco(grande, ROXO_400)           # borda, para o branco também aparecer no fundo claro
        disco(grande - 0.11, cor)
    if desativado:
        imagem = Image.blend(imagem, Image.new("RGB", imagem.size, pai), 0.55)
    return imagem.resize((tamanho, tamanho), Image.Resampling.BOX)


def imagem_do_controle(largura, altura, fracao, cor_pai, escala=1.0, desativado=False):
    """O seletor de espessura: trilho arredondado, parte cheia em roxo e o botão redondo."""
    ss = SUPERAMOSTRAGEM
    L, A = largura * ss, altura * ss
    pai = hex_para_rgb(cor_pai)
    imagem = Image.new("RGB", (L, A), pai)
    desenho = ImageDraw.Draw(imagem)

    raio_do_botao = A * 0.34
    espessura = A * 0.20
    x0, x1 = raio_do_botao, L - raio_do_botao
    meio = A / 2
    xk = x0 + (x1 - x0) * max(0.0, min(1.0, fracao))

    desenho.rounded_rectangle([x0, meio - espessura / 2, x1, meio + espessura / 2],
                              radius=espessura / 2, fill=hex_para_rgb(ROXO_200))
    if xk > x0:
        desenho.rounded_rectangle([x0, meio - espessura / 2, xk, meio + espessura / 2],
                                  radius=espessura / 2, fill=hex_para_rgb(ROXO_600))
    desenho.ellipse([xk - raio_do_botao, meio - raio_do_botao, xk + raio_do_botao, meio + raio_do_botao],
                    fill=hex_para_rgb(ROXO_600))
    e = 2.4 * escala * ss
    desenho.ellipse([xk - raio_do_botao + e, meio - raio_do_botao + e,
                     xk + raio_do_botao - e, meio + raio_do_botao - e], fill=hex_para_rgb(BRANCO))
    if desativado:
        imagem = Image.blend(imagem, Image.new("RGB", imagem.size, pai), 0.55)
    return imagem.resize((largura, altura), Image.Resampling.BOX)


def escala_do_tk(widget):
    """Quanto o Windows amplia a tela (1.0 = 100%), segundo o próprio Tk."""
    try:
        return min(3.0, max(1.0, float(widget.tk.call("tk", "scaling")) * 72 / 96))
    except Exception:
        return 1.0


def cor_do_pai(widget):
    """A cor de fundo do widget, como (r, g, b) de 0 a 255."""
    try:
        r, g, b = widget.winfo_rgb(widget.cget("bg"))
        return (r // 257, g // 257, b // 257)
    except Exception:
        return hex_para_rgb(FUNDO_JANELA)


# ---------------------------------------------------------------------
# 3. Os controles
# ---------------------------------------------------------------------

class _Envoltorio:
    """Guarda um widget do Tk em self.w e repassa para ele o que não for tratado aqui
    (pack, grid, bind, winfo_*, destroy...). Assim os nossos controles se usam
    como os do Tk: botao.pack(side="left")."""

    def __getattr__(self, nome):
        w = self.__dict__.get("w")
        if w is None:
            raise AttributeError(nome)
        return getattr(w, nome)


class BotaoRedondo(_Envoltorio):
    """Botão de cantos arredondados que muda de cor ao passar o mouse e ao apertar.

    estilo: "suave" (lilás claro) ou "destaque" (roxo forte).
    Aceita config(state="disabled"/"normal", text=..., command=...), como os do Tk.
    """

    PADX, PADY = 14, 6

    def __init__(self, pai, texto, comando=None, estilo="suave", largura_minima=0):
        self.texto = texto
        self.comando = comando
        self.estilo = estilo
        self.desativado = False
        self.hover = False
        self.pressionado = False
        self._largura_minima = largura_minima
        self._escala = escala_do_tk(pai)
        self._cor_pai = cor_do_pai(pai)
        self._fonte = tkfont.Font(family=FONTE, size=10)
        self._fotos = {}
        self.w = tk.Label(pai, bd=0, highlightthickness=0, padx=0, pady=0, compound="center",
                          font=self._fonte, cursor="hand2", bg=pai.cget("bg"))
        self._medir()
        self._aplicar()
        self.w.bind("<Enter>", self._entrou)
        self.w.bind("<Leave>", self._saiu)
        self.w.bind("<ButtonPress-1>", self._apertou)
        self.w.bind("<ButtonRelease-1>", self._soltou)

    def _estilo_atual(self):
        return self.estilo

    def _medir(self):
        self._largura, self._altura = calcular_tamanho_do_botao(
            self._fonte.measure(self.texto), self._fonte.metrics("linespace"),
            self.PADX, self.PADY, self._escala, self._largura_minima)
        self._raio = round(self._altura * 0.42)  # bem arredondado, quase em forma de pílula
        self._fotos.clear()

    def _aplicar(self):
        estilo = self._estilo_atual()
        estado = estado_visual(self.desativado, self.pressionado, self.hover)
        fundo, cor_do_texto, borda = ESTILOS[estilo][estado]
        foto = self._fotos.get((estilo, estado))
        if foto is None:
            imagem = imagem_do_botao(self._largura, self._altura, self._raio, fundo,
                                     self._cor_pai, borda, max(1, round(self._escala)))
            foto = self._fotos[(estilo, estado)] = ImageTk.PhotoImage(imagem)
        self.w.config(image=foto, text=self.texto, fg=cor_do_texto,
                      cursor="arrow" if self.desativado else "hand2")

    # ----- mouse -----

    def _entrou(self, evento):
        self.hover = True
        self._aplicar()

    def _saiu(self, evento):
        self.hover = False
        self.pressionado = False  # arrastar para fora cancela o clique
        self._aplicar()

    def _apertou(self, evento):
        if self.desativado:
            return
        self.pressionado = True
        self._aplicar()

    def _soltou(self, evento):
        if self.desativado:
            return
        dentro = 0 <= evento.x < self._largura and 0 <= evento.y < self._altura
        foi_clique = self.pressionado and dentro
        self.pressionado = False
        self._aplicar()
        if foi_clique and self.comando:
            self.comando()

    def invoke(self):
        if not self.desativado and self.comando:
            self.comando()

    # ----- configuração, como nos botões do Tk -----

    def config(self, cnf=None, **opcoes):
        opcoes = {**(cnf or {}), **opcoes}
        refazer = False
        if "state" in opcoes:
            self.desativado = opcoes.pop("state") == "disabled"
            refazer = True
        if "text" in opcoes:
            self.texto = opcoes.pop("text")
            self._medir()
            refazer = True
        if "command" in opcoes:
            self.comando = opcoes.pop("command")
        if opcoes:
            self.w.config(**opcoes)
        if refazer:
            self._aplicar()

    configure = config

    def cget(self, chave):
        if chave == "state":
            return "disabled" if self.desativado else "normal"
        if chave == "text":
            return self.texto
        return self.w.cget(chave)


class BotaoDeFerramenta(BotaoRedondo):
    """Botão de escolher uma ferramenta (como um Radiobutton): fica roxo quando é o
    escolhido. Vários botões compartilham a mesma 'variavel' e só um fica marcado."""

    def __init__(self, pai, texto, variavel, valor, comando=None):
        self.variavel = variavel
        self.valor = valor
        self._comando_extra = comando
        super().__init__(pai, texto, comando=self._escolher, estilo="suave")
        variavel.trace_add("write", self._variavel_mudou)

    def _estilo_atual(self):
        return "destaque" if self.variavel.get() == self.valor else "suave"

    def _escolher(self):
        self.variavel.set(self.valor)
        if self._comando_extra:
            self._comando_extra()

    def _variavel_mudou(self, *argumentos):
        try:
            self._aplicar()
        except tk.TclError:
            pass  # a janela já foi fechada


class BotaoDeCor(_Envoltorio):
    """Amostra de cor redonda. 'marcar(True)' põe o anel roxo de selecionada.

    Ao clicar, chama comando(cor). Com clicavel=False serve só de mostrador."""

    TAMANHO = 28

    def __init__(self, pai, cor, comando=None, clicavel=True, tamanho=None):
        self.cor = cor
        self.comando = comando
        self.marcado = False
        self.hover = False
        self.desativado = False
        self._escala = escala_do_tk(pai)
        self._cor_pai = cor_do_pai(pai)
        self._lado = round((tamanho or self.TAMANHO) * self._escala)
        self._foto = None
        self.w = tk.Label(pai, bd=0, highlightthickness=0, padx=0, pady=0, bg=pai.cget("bg"),
                          cursor="hand2" if clicavel else "arrow")
        self._aplicar()
        if clicavel:
            self.w.bind("<Enter>", self._entrou)
            self.w.bind("<Leave>", self._saiu)
            self.w.bind("<ButtonRelease-1>", self._soltou)

    def _aplicar(self):
        imagem = imagem_da_cor(self._lado, self.cor, self._cor_pai, self.marcado,
                               self.hover and not self.desativado, self.desativado)
        self._foto = ImageTk.PhotoImage(imagem)  # precisa ficar guardada
        self.w.config(image=self._foto)

    def definir_cor(self, cor):
        self.cor = cor
        self._aplicar()

    def marcar(self, marcado):
        if marcado != self.marcado:
            self.marcado = marcado
            self._aplicar()

    def _entrou(self, evento):
        self.hover = True
        self._aplicar()

    def _saiu(self, evento):
        self.hover = False
        self._aplicar()

    def _soltou(self, evento):
        if self.desativado:
            return
        if 0 <= evento.x < self._lado and 0 <= evento.y < self._lado and self.comando:
            self.comando(self.cor)

    def config(self, cnf=None, **opcoes):
        opcoes = {**(cnf or {}), **opcoes}
        if "state" in opcoes:
            self.desativado = opcoes.pop("state") == "disabled"
            self._aplicar()
        if opcoes:
            self.w.config(**opcoes)

    configure = config


class ControleDeslizante(_Envoltorio):
    """Seletor de um número entre 'minimo' e 'maximo': arraste o botão redondo.
    O valor aparece escrito à direita. comando(valor) é chamado ao arrastar."""

    def __init__(self, pai, minimo, maximo, valor=None, comando=None, largura=150, altura=30):
        self.minimo, self.maximo = minimo, maximo
        self.valor = minimo if valor is None else valor
        self.comando = comando
        self.desativado = False
        self._escala = escala_do_tk(pai)
        self._cor_pai = cor_do_pai(pai)
        self._trilho = round(largura * self._escala)
        self._altura = round(altura * self._escala)
        self._area_do_numero = round(36 * self._escala)
        self._raio_do_botao = self._altura * 0.34
        self._foto = None
        self.w = tk.Canvas(pai, width=self._trilho + self._area_do_numero, height=self._altura,
                           bg=pai.cget("bg"), highlightthickness=0, bd=0, cursor="hand2")
        self._id_imagem = self.w.create_image(0, 0, anchor="nw")
        self._id_numero = self.w.create_text(
            self._trilho + self._area_do_numero - round(4 * self._escala), self._altura / 2,
            anchor="e", fill=ROXO_800, font=(FONTE, 10, "bold"))
        self.w.bind("<ButtonPress-1>", self._arrastar)
        self.w.bind("<B1-Motion>", self._arrastar)
        self._desenhar()

    def _fracao(self):
        if self.maximo == self.minimo:
            return 0.0
        return (self.valor - self.minimo) / (self.maximo - self.minimo)

    def _valor_em(self, x):
        margem = self._raio_do_botao
        fracao = (x - margem) / max(1.0, self._trilho - 2 * margem)
        fracao = max(0.0, min(1.0, fracao))
        return round(self.minimo + fracao * (self.maximo - self.minimo))

    def _desenhar(self):
        imagem = imagem_do_controle(self._trilho, self._altura, self._fracao(), self._cor_pai,
                                    self._escala, self.desativado)
        self._foto = ImageTk.PhotoImage(imagem)  # precisa ficar guardada
        self.w.itemconfig(self._id_imagem, image=self._foto)
        self.w.itemconfig(self._id_numero, text=str(self.valor),
                          fill=ROXO_300 if self.desativado else ROXO_800)

    def _arrastar(self, evento):
        if self.desativado:
            return
        novo = self._valor_em(evento.x)
        if novo != self.valor:
            self.valor = novo
            self._desenhar()
            if self.comando:
                self.comando(novo)

    def set(self, valor):
        """Muda o valor sem chamar o comando (como se fosse o programa, não o usuário)."""
        self.valor = max(self.minimo, min(self.maximo, int(valor)))
        self._desenhar()

    def get(self):
        return self.valor

    def config(self, cnf=None, **opcoes):
        opcoes = {**(cnf or {}), **opcoes}
        if "state" in opcoes:
            self.desativado = opcoes.pop("state") == "disabled"
            self.w.config(cursor="arrow" if self.desativado else "hand2")
            self._desenhar()
        if opcoes:
            self.w.config(**opcoes)

    configure = config


# ---------------------------------------------------------------------
# Pequenos ajudantes para os widgets comuns do Tk (rótulos, campos, etc.)
# ---------------------------------------------------------------------

def rotulo(pai, texto, **opcoes):
    """Texto pequeno em roxo, no fundo do pai."""
    padrao = dict(bg=pai.cget("bg"), fg=TEXTO_SUAVE, font=(FONTE, 9, "bold"))
    padrao.update(opcoes)
    return tk.Label(pai, text=texto, **padrao)


def separador(pai):
    """Uma linhazinha vertical entre grupos de botões."""
    linha = tk.Frame(pai, width=2, bg=LINHA)
    linha.pack(side="left", fill="y", padx=8, pady=3)
    return linha


def estilizar_campo(campo):
    """Campo de texto branco com borda lilás (roxa quando em foco)."""
    campo.config(bg=BRANCO, fg=TEXTO, relief="flat", highlightthickness=1,
                 highlightbackground=ROXO_200, highlightcolor=ROXO_600,
                 insertbackground=TEXTO, font=(FONTE, 10))


def estilizar_caixa_de_marcar(caixa):
    caixa.config(bg=caixa.master.cget("bg"), fg=TEXTO, activebackground=caixa.master.cget("bg"),
                 activeforeground=TEXTO, selectcolor=BRANCO, font=(FONTE, 9))
