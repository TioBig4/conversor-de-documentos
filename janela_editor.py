"""Janela do editor de imagem: a parte que você vê e clica.

A lógica de verdade (riscar, cortar, desfazer...) está em imagem_editavel.py.
Aqui só ligamos botões e mouse a essas funções.
"""
import math
import os
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, simpledialog

from PIL import Image, ImageTk

import tema_roxo as tema
from imagem_editavel import ImagemEditavel
from tema_roxo import BotaoDeCor, BotaoDeFerramenta, BotaoRedondo, ControleDeslizante

FERRAMENTAS = [
    ("caneta", "Caneta"),
    ("marca", "Marca-texto"),
    ("linha", "Linha"),
    ("retangulo", "Retângulo"),
    ("texto", "Texto"),
    ("cortar", "Cortar"),
]
CORES = ["#000000", "#e53935", "#1e88e5", "#43a047", "#fb8c00", "#8e24aa", "#ffffff"]
CORES_MARCA_TEXTO = ["#fff200", "#7cfc00", "#ff69b4", "#00e5ff", "#ffb347"]
ESPESSURA_INICIAL = {"caneta": 4, "marca": 24, "linha": 4, "retangulo": 4, "texto": 4, "cortar": 1}
ZOOM_MINIMO, ZOOM_MAXIMO = 0.05, 4.0

_janelas_abertas = []  # mantém as janelas vivas enquanto estiverem abertas


class JanelaEditor:
    def __init__(self, raiz, nome=""):
        """Abre a janela na hora, ainda sem imagem ("Convertendo...").
        A imagem chega depois, em carregar()."""
        self.ed = None
        self.cancelada = False
        self._nome = nome
        self._controles = []  # botões que ficam desativados até a imagem chegar
        self._amostras_da_caneta = []  # as amostras de cor (para marcar a escolhida)
        self._amostras_do_marca_texto = []

        self.janela = tk.Toplevel(raiz)
        self.janela.protocol("WM_DELETE_WINDOW", self._fechar)

        self.ferramenta = tk.StringVar(master=self.janela, value="caneta")
        self.cor_caneta = "#e53935"
        self.cor_marca = "#fff200"
        self.espessuras = dict(ESPESSURA_INICIAL)

        self.escala = 1.0              # zoom: 1.0 = 100%
        self._tamanho_exibido = None
        self._foto = None              # precisa ficar guardada, senão a imagem some
        self._pontos = []              # pontos do traço em andamento (em pixels da imagem)
        self._ultimo = (0, 0)          # último ponto do traço na tela
        self._inicio = None            # onde o mouse foi apertado (pixels da imagem)
        self._selecao = None           # área marcada para cortar (pixels da imagem)

        self._montar_interface()
        self._habilitar(False)
        self._mostrar_carregando()
        self._trazer_para_frente()
        _janelas_abertas.append(self)

    # ------------------------------------------------------------------
    # Janela aberta antes da imagem: carregar / cancelar
    # ------------------------------------------------------------------

    def _mostrar_carregando(self):
        self.janela.title(f"Editor de imagem - convertendo {self._nome}...")
        largura = int(self.canvas.cget("width"))
        altura = int(self.canvas.cget("height"))
        self.canvas.create_text(largura / 2, altura / 2, text="Convertendo...",
                                fill=tema.ROXO_700, font=(tema.FONTE, 18))
        self._mensagem("Preparando a imagem...")

    def _habilitar(self, ativo):
        estado = "normal" if ativo else "disabled"
        for controle in self._controles:
            controle.config(state=estado)

    def carregar(self, ed):
        """A imagem ficou pronta: ativa os controles e mostra a imagem."""
        if self.cancelada:
            return
        self.ed = ed
        self._habilitar(True)
        self.btn_cortar.config(state="disabled")  # só liga quando houver área marcada
        self._ligar_eventos()
        self.janela.update_idletasks()
        self._ajustar()
        self._ao_trocar_ferramenta()
        self._atualizar_botoes()
        self._atualizar_titulo()
        self._trazer_para_frente()

    def cancelar(self):
        """Fecha a janela sem perguntar (a conversão falhou ou não gerou nada)."""
        if self.cancelada:
            return
        self.cancelada = True
        try:
            self.janela.destroy()
        except tk.TclError:
            pass
        if self in _janelas_abertas:
            _janelas_abertas.remove(self)

    # ------------------------------------------------------------------
    # Montagem da janela
    # ------------------------------------------------------------------

    def _montar_interface(self):
        j = self.janela
        j.configure(bg=tema.FUNDO_JANELA)

        # Linha 1: ferramentas, desfazer e refazer
        linha1 = self._linha(j, pady=(10, 4))
        for valor, texto in FERRAMENTAS:
            botao = BotaoDeFerramenta(linha1, texto, self.ferramenta, valor,
                                      comando=self._ao_trocar_ferramenta)
            botao.pack(side="left", padx=2)
            self._controles.append(botao)
        tema.separador(linha1)
        self.btn_desfazer = self._botao(linha1, "Desfazer", self._desfazer)
        self.btn_refazer = self._botao(linha1, "Refazer", self._refazer)

        # Linha 2: corte, tamanho, giro, zoom e salvar
        linha2 = self._linha(j, pady=(0, 4))
        self.btn_cortar = self._botao(linha2, "Aplicar corte", self._aplicar_corte)
        self.btn_cortar.config(state="disabled")
        self._botao(linha2, "Redimensionar...", self._dialogo_redimensionar)
        self._botao(linha2, "Girar direita", lambda: self._girar(True))
        self._botao(linha2, "Girar esquerda", lambda: self._girar(False))
        tema.separador(linha2)
        self._botao(linha2, "−", lambda: self._zoom(1 / 1.25), largura_minima=38)
        self._botao(linha2, "Ajustar", self._ajustar)
        self._botao(linha2, "100%", lambda: self._definir_escala(1.0))
        self._botao(linha2, "+", lambda: self._zoom(1.25), largura_minima=38)
        tema.separador(linha2)
        self._botao(linha2, "Salvar", self._salvar, estilo="destaque")
        self._botao(linha2, "Salvar como...", self._salvar_como)

        # Linha 3: cores, marca-texto e espessura
        linha3 = self._linha(j, pady=(0, 10))
        tema.rotulo(linha3, "Cor").pack(side="left", padx=(0, 6))
        for cor in CORES:
            self._botao_de_cor(linha3, cor, self._escolher_cor_caneta, self._amostras_da_caneta)
        self._botao(linha3, "Outra...", self._cor_personalizada)
        tema.separador(linha3)
        tema.rotulo(linha3, "Marca-texto").pack(side="left", padx=(0, 6))
        for cor in CORES_MARCA_TEXTO:
            self._botao_de_cor(linha3, cor, self._escolher_cor_marca, self._amostras_do_marca_texto)
        tema.separador(linha3)
        tema.rotulo(linha3, "Espessura").pack(side="left", padx=(0, 6))
        self.controle_espessura = ControleDeslizante(
            linha3, 1, 80, valor=self.espessuras["caneta"], comando=self._ao_mudar_espessura)
        self.controle_espessura.pack(side="left")
        self._controles.append(self.controle_espessura)
        tema.separador(linha3)
        tema.rotulo(linha3, "Cor atual").pack(side="left", padx=(0, 6))
        self.amostra = BotaoDeCor(linha3, self.cor_caneta, clicavel=False, tamanho=30)
        self.amostra.pack(side="left")

        # uma linha fina separa as barras da imagem
        tk.Frame(j, height=1, bg=tema.LINHA).pack(side="top", fill="x")

        # Barra de estado (embaixo) e a área da imagem
        self.status = tk.Label(j, anchor="w", padx=12, pady=5, bg=tema.FUNDO_STATUS,
                               fg=tema.ROXO_800, font=(tema.FONTE, 9))
        self.status.pack(side="bottom", fill="x")

        quadro = tk.Frame(j, bg=tema.FUNDO_JANELA)
        quadro.pack(side="top", fill="both", expand=True)
        largura_tela, altura_tela = j.winfo_screenwidth(), j.winfo_screenheight()
        self.canvas = tk.Canvas(quadro, width=min(1100, int(largura_tela * 0.8)),
                                height=min(620, int(altura_tela * 0.6)),
                                bg=tema.FUNDO_AREA, highlightthickness=0, cursor="crosshair")
        barra_v = tk.Scrollbar(quadro, orient="vertical", command=self.canvas.yview)
        barra_h = tk.Scrollbar(quadro, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(xscrollcommand=barra_h.set, yscrollcommand=barra_v.set)
        quadro.rowconfigure(0, weight=1)
        quadro.columnconfigure(0, weight=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        barra_v.grid(row=0, column=1, sticky="ns")
        barra_h.grid(row=1, column=0, sticky="ew")

    def _linha(self, pai, pady):
        """Uma faixa horizontal da barra de ferramentas."""
        linha = tk.Frame(pai, bg=tema.FUNDO_BARRA, padx=12, pady=0)
        linha.pack(side="top", fill="x", pady=pady)
        return linha

    def _botao(self, pai, texto, comando, estilo="suave", largura_minima=0):
        botao = BotaoRedondo(pai, texto, comando=comando, estilo=estilo,
                             largura_minima=largura_minima)
        botao.pack(side="left", padx=2)
        self._controles.append(botao)
        return botao

    def _botao_de_cor(self, pai, cor, comando, lista):
        botao = BotaoDeCor(pai, cor, comando=comando)
        botao.pack(side="left", padx=1)
        self._controles.append(botao)
        lista.append(botao)
        return botao

    def _ligar_eventos(self):
        c = self.canvas
        c.bind("<ButtonPress-1>", self._ao_apertar)
        c.bind("<B1-Motion>", self._ao_mover)
        c.bind("<ButtonRelease-1>", self._ao_soltar)
        c.bind("<MouseWheel>", self._ao_rolar)

        j = self.janela
        j.bind("<Control-z>", lambda e: self._desfazer())
        j.bind("<Control-y>", lambda e: self._refazer())
        j.bind("<Control-s>", lambda e: self._salvar())
        j.bind("<Escape>", lambda e: self._limpar_selecao())
        j.bind("<Return>", lambda e: self._aplicar_corte())

    def _trazer_para_frente(self):
        # O programa roda em segundo plano e o Windows costuma esconder a janela
        # nova atrás das outras. "topmost" por um instante resolve.
        j = self.janela
        try:
            j.lift()
            j.attributes("-topmost", True)
            j.after(300, self._soltar_topmost)
            j.focus_force()
        except tk.TclError:
            pass

    def _soltar_topmost(self):
        try:
            self.janela.attributes("-topmost", False)
        except tk.TclError:
            pass  # a janela já foi fechada

    # ------------------------------------------------------------------
    # Estado de ferramenta, cor e espessura
    # ------------------------------------------------------------------

    def _espessura(self):
        return self.espessuras[self.ferramenta.get()]

    def _cor_atual(self):
        return self.cor_marca if self.ferramenta.get() == "marca" else self.cor_caneta

    def _ao_trocar_ferramenta(self):
        ferramenta = self.ferramenta.get()
        self.controle_espessura.set(self.espessuras[ferramenta])
        if ferramenta != "cortar":
            self._limpar_selecao()
        self._atualizar_amostra()
        self._atualizar_status()

    def _ao_mudar_espessura(self, valor):
        self.espessuras[self.ferramenta.get()] = max(1, int(float(valor)))

    def _atualizar_amostra(self):
        self.amostra.definir_cor(self._cor_atual())
        # o anel roxo marca a cor escolhida em cada paleta
        for amostra in self._amostras_da_caneta:
            amostra.marcar(amostra.cor.lower() == self.cor_caneta.lower())
        for amostra in self._amostras_do_marca_texto:
            amostra.marcar(amostra.cor.lower() == self.cor_marca.lower())

    def _escolher_cor_caneta(self, cor):
        self.cor_caneta = cor
        if self.ferramenta.get() in ("marca", "cortar"):
            self.ferramenta.set("caneta")
            self._ao_trocar_ferramenta()
        else:
            self._atualizar_amostra()

    def _escolher_cor_marca(self, cor):
        self.cor_marca = cor
        self.ferramenta.set("marca")
        self._ao_trocar_ferramenta()

    def _cor_personalizada(self):
        _, escolhida = colorchooser.askcolor(color=self._cor_atual(), parent=self.janela,
                                             title="Escolher cor")
        if escolhida:
            if self.ferramenta.get() == "marca":
                self._escolher_cor_marca(escolhida)
            else:
                self._escolher_cor_caneta(escolhida)

    # ------------------------------------------------------------------
    # Mouse
    # ------------------------------------------------------------------

    def _posicao(self, evento):
        """Devolve (posição na imagem, posição na tela do canvas)."""
        cx = self.canvas.canvasx(evento.x)
        cy = self.canvas.canvasy(evento.y)
        largura, altura = self.ed.tamanho
        x = min(max(cx / self.escala, 0), largura)
        y = min(max(cy / self.escala, 0), altura)
        return (x, y), (cx, cy)

    def _estilo_do_traco(self):
        estilo = {"fill": self._cor_atual(), "capstyle": "round",
                  "width": max(1, self._espessura() * self.escala)}
        if self.ferramenta.get() == "marca":
            estilo["stipple"] = "gray50"  # prévia "vazada"; o resultado final é o multiplicado
        return estilo

    def _ao_apertar(self, evento):
        self.canvas.focus_set()
        ferramenta = self.ferramenta.get()
        (x, y), (cx, cy) = self._posicao(evento)
        self._inicio = (x, y)

        if ferramenta in ("caneta", "marca"):
            self._pontos = [(x, y)]
            self._ultimo = (cx, cy)
        elif ferramenta == "linha":
            self.canvas.create_line(cx, cy, cx, cy, tags="previa", **self._estilo_do_traco())
        elif ferramenta == "retangulo":
            self.canvas.create_rectangle(cx, cy, cx, cy, tags="previa", outline=self._cor_atual(),
                                         width=max(1, self._espessura() * self.escala))
        elif ferramenta == "cortar":
            self._limpar_selecao()
            self.canvas.create_rectangle(cx, cy, cx, cy, tags="previa", outline="#00e5ff",
                                         dash=(5, 3), width=2)
        elif ferramenta == "texto":
            self._inicio = None
            self._inserir_texto((x, y))

    def _ao_mover(self, evento):
        if self._inicio is None:
            return
        ferramenta = self.ferramenta.get()
        (x, y), (cx, cy) = self._posicao(evento)

        if ferramenta in ("caneta", "marca"):
            ultimo = self._pontos[-1]
            if math.hypot(x - ultimo[0], y - ultimo[1]) < 0.5:
                return  # quase no mesmo lugar: ignora
            self._pontos.append((x, y))
            ux, uy = self._ultimo
            self.canvas.create_line(ux, uy, cx, cy, tags="previa", **self._estilo_do_traco())
            self._ultimo = (cx, cy)
        elif ferramenta in ("linha", "retangulo", "cortar"):
            ix, iy = self._inicio
            self.canvas.coords("previa", ix * self.escala, iy * self.escala, cx, cy)

    def _ao_soltar(self, evento):
        if self._inicio is None:
            return
        ferramenta = self.ferramenta.get()
        (x, y), _ = self._posicao(evento)
        inicio, self._inicio = self._inicio, None
        fim = (x, y)
        pontos, self._pontos = self._pontos, []
        self.canvas.delete("previa")

        dx, dy = abs(fim[0] - inicio[0]), abs(fim[1] - inicio[1])

        if ferramenta == "caneta":
            self.ed.riscar(pontos, self.cor_caneta, self._espessura())
        elif ferramenta == "marca":
            self.ed.marcar(pontos, self.cor_marca, self._espessura())
        elif ferramenta == "linha" and max(dx, dy) >= 2:
            self.ed.linha(inicio, fim, self.cor_caneta, self._espessura())
        elif ferramenta == "retangulo" and dx >= 2 and dy >= 2:
            self.ed.retangulo(inicio, fim, self.cor_caneta, self._espessura())
        elif ferramenta == "cortar":
            if dx >= 2 and dy >= 2:
                self._selecao = (min(inicio[0], fim[0]), min(inicio[1], fim[1]),
                                 max(inicio[0], fim[0]), max(inicio[1], fim[1]))
                self.btn_cortar.config(state="normal")
                self._desenhar_selecao()
                self._mensagem(f"Área de {round(dx)}×{round(dy)} px marcada. "
                               "Clique em 'Aplicar corte' (ou Enter). Esc cancela.")
            return

        self._atualizar_apos_edicao()

    def _ao_rolar(self, evento):
        para_cima = evento.delta > 0
        if evento.state & 0x0004:      # Ctrl + roda: zoom
            self._zoom(1.1 if para_cima else 1 / 1.1)
        elif evento.state & 0x0001:    # Shift + roda: rolar para os lados
            self.canvas.xview_scroll(-3 if para_cima else 3, "units")
        else:
            self.canvas.yview_scroll(-3 if para_cima else 3, "units")

    def _inserir_texto(self, ponto):
        conteudo = simpledialog.askstring("Texto", "Digite o texto:", parent=self.janela)
        if conteudo:
            tamanho = 10 + self._espessura() * 3
            self.ed.texto(ponto, conteudo, self.cor_caneta, tamanho)
            self._atualizar_apos_edicao()

    # ------------------------------------------------------------------
    # Desenhar a imagem na tela, zoom e seleção
    # ------------------------------------------------------------------

    def _redesenhar(self):
        largura, altura = self.ed.tamanho
        lw = max(1, round(largura * self.escala))
        lh = max(1, round(altura * self.escala))
        if (lw, lh) == (largura, altura):
            exibida = self.ed.imagem
        else:
            exibida = self.ed.imagem.resize((lw, lh), Image.Resampling.BILINEAR)

        self._foto = ImageTk.PhotoImage(exibida)
        self.canvas.delete("all")
        self.canvas.create_image(0, 0, anchor="nw", image=self._foto)
        self.canvas.configure(scrollregion=(0, 0, lw, lh))
        self._tamanho_exibido = (largura, altura)
        self._desenhar_selecao()
        self._atualizar_status()

    def _ajustar(self):
        """Escolhe o zoom para a imagem caber na janela (ou na largura, se for muito alta)."""
        largura, altura = self.ed.tamanho
        visivel_l = self.canvas.winfo_width()
        visivel_a = self.canvas.winfo_height()
        if visivel_l < 100:
            visivel_l = int(self.canvas.cget("width"))
        if visivel_a < 100:
            visivel_a = int(self.canvas.cget("height"))
        visivel_l -= 4
        visivel_a -= 4

        if altura > 2.5 * largura:  # ex.: PDF com várias páginas empilhadas
            nova = visivel_l / largura
        else:
            nova = min(visivel_l / largura, visivel_a / altura)
        self.escala = min(1.0, max(nova, ZOOM_MINIMO))
        self._redesenhar()

    def _definir_escala(self, nova):
        self.escala = min(max(nova, ZOOM_MINIMO), ZOOM_MAXIMO)
        self._redesenhar()

    def _zoom(self, fator):
        self._definir_escala(self.escala * fator)

    def _desenhar_selecao(self):
        self.canvas.delete("selecao")
        if self._selecao:
            x0, y0, x1, y1 = (v * self.escala for v in self._selecao)
            self.canvas.create_rectangle(x0, y0, x1, y1, outline="#00e5ff", dash=(5, 3),
                                         width=2, tags="selecao")

    def _limpar_selecao(self):
        self._selecao = None
        self.canvas.delete("selecao")
        self.btn_cortar.config(state="disabled")

    def _atualizar_apos_edicao(self):
        """Chamado depois de qualquer alteração na imagem."""
        if self.ed.tamanho != self._tamanho_exibido:
            self._limpar_selecao()
            self._ajustar()  # o tamanho mudou (cortar, redimensionar, girar...)
        else:
            self._redesenhar()
        self._atualizar_botoes()
        self._atualizar_titulo()

    # ------------------------------------------------------------------
    # Ações dos botões
    # ------------------------------------------------------------------

    def _desfazer(self):
        if self.ed.desfazer():
            self._limpar_selecao()
            self._atualizar_apos_edicao()

    def _refazer(self):
        if self.ed.refazer():
            self._limpar_selecao()
            self._atualizar_apos_edicao()

    def _girar(self, horario):
        self.ed.girar(horario)
        self._limpar_selecao()
        self._atualizar_apos_edicao()

    def _aplicar_corte(self):
        if not self._selecao:
            return
        try:
            self.ed.cortar(self._selecao)
        except ValueError as erro:
            messagebox.showwarning("Cortar", str(erro), parent=self.janela)
            return
        self._limpar_selecao()
        self._atualizar_apos_edicao()

    def _dialogo_redimensionar(self):
        largura, altura = self.ed.tamanho
        dialogo = tk.Toplevel(self.janela)
        dialogo.title("Redimensionar")
        dialogo.transient(self.janela)
        dialogo.resizable(False, False)
        dialogo.configure(bg=tema.FUNDO_JANELA)

        var_l = tk.StringVar(master=dialogo, value=str(largura))
        var_a = tk.StringVar(master=dialogo, value=str(altura))
        var_proporcao = tk.BooleanVar(master=dialogo, value=True)

        corpo = tk.Frame(dialogo, bg=tema.FUNDO_JANELA, padx=18, pady=16)
        corpo.pack()
        tema.rotulo(corpo, "Largura (px)").grid(row=0, column=0, sticky="e", pady=4)
        entrada_l = tk.Entry(corpo, textvariable=var_l, width=8)
        tema.estilizar_campo(entrada_l)
        entrada_l.grid(row=0, column=1, padx=8, ipady=3)
        tema.rotulo(corpo, "Altura (px)").grid(row=1, column=0, sticky="e", pady=4)
        entrada_a = tk.Entry(corpo, textvariable=var_a, width=8)
        tema.estilizar_campo(entrada_a)
        entrada_a.grid(row=1, column=1, padx=8, ipady=3)
        caixa = tk.Checkbutton(corpo, text="Manter proporção", variable=var_proporcao)
        tema.estilizar_caixa_de_marcar(caixa)
        caixa.grid(row=2, column=0, columnspan=2, sticky="w", pady=6)

        def acompanhar(origem, destino, razao):
            # Ao digitar um lado, calcula o outro (se "manter proporção" estiver marcado)
            if not var_proporcao.get():
                return
            try:
                valor = int(origem.get())
            except ValueError:
                return
            destino.set(str(max(1, round(valor * razao))))

        entrada_l.bind("<KeyRelease>", lambda e: acompanhar(var_l, var_a, altura / largura))
        entrada_a.bind("<KeyRelease>", lambda e: acompanhar(var_a, var_l, largura / altura))

        def percentual(p):
            var_l.set(str(max(1, round(largura * p / 100))))
            var_a.set(str(max(1, round(altura * p / 100))))

        rapidos = tk.Frame(corpo, bg=tema.FUNDO_JANELA)
        rapidos.grid(row=3, column=0, columnspan=2, pady=6)
        for p in (25, 50, 75, 150, 200):
            BotaoRedondo(rapidos, f"{p}%", comando=lambda p=p: percentual(p),
                         largura_minima=52).pack(side="left", padx=2)

        def aplicar():
            try:
                nova_l, nova_a = int(var_l.get()), int(var_a.get())
            except ValueError:
                messagebox.showwarning("Redimensionar", "Digite números inteiros.", parent=dialogo)
                return
            try:
                self.ed.redimensionar(nova_l, nova_a)
            except ValueError as erro:
                messagebox.showwarning("Redimensionar", str(erro), parent=dialogo)
                return
            dialogo.destroy()
            self._limpar_selecao()
            self._atualizar_apos_edicao()

        botoes = tk.Frame(corpo, bg=tema.FUNDO_JANELA)
        botoes.grid(row=4, column=0, columnspan=2, pady=(10, 0))
        BotaoRedondo(botoes, "Aplicar", comando=aplicar, estilo="destaque",
                     largura_minima=90).pack(side="left", padx=4)
        BotaoRedondo(botoes, "Cancelar", comando=dialogo.destroy,
                     largura_minima=90).pack(side="left", padx=4)

        dialogo.bind("<Return>", lambda e: aplicar())
        dialogo.bind("<Escape>", lambda e: dialogo.destroy())
        entrada_l.focus_set()
        entrada_l.select_range(0, "end")
        dialogo.grab_set()

    def _salvar(self, caminho=None):
        try:
            salvo = self.ed.salvar(caminho)
        except Exception as erro:
            messagebox.showerror("Salvar", f"Não foi possível salvar:\n{erro}", parent=self.janela)
            return False
        print(f"Imagem salva: {salvo}")
        self._atualizar_titulo()
        self._mensagem(f"Salvo em: {salvo}")
        return True

    def _salvar_como(self):
        caminho = filedialog.asksaveasfilename(
            parent=self.janela, title="Salvar como",
            initialdir=os.path.dirname(self.ed.caminho),
            initialfile=os.path.basename(self.ed.caminho),
            defaultextension=".png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg *.jpeg")])
        if caminho:
            self._salvar(caminho)

    def _fechar(self):
        if self.ed is None:  # ainda convertendo: só fecha a janela
            self.cancelar()
            return
        if self.ed.precisa_salvar:
            resposta = messagebox.askyesnocancel(
                "Editor de imagem", "Salvar as alterações antes de fechar?", parent=self.janela)
            if resposta is None:
                return  # cancelou: continua editando
            if resposta and not self._salvar():
                return
        self.janela.destroy()
        if self in _janelas_abertas:
            _janelas_abertas.remove(self)

    # ------------------------------------------------------------------
    # Textos e botões
    # ------------------------------------------------------------------

    def _atualizar_botoes(self):
        self.btn_desfazer.config(state="normal" if self.ed.pode_desfazer else "disabled")
        self.btn_refazer.config(state="normal" if self.ed.pode_refazer else "disabled")

    def _atualizar_titulo(self):
        marca = " *" if self.ed.precisa_salvar else ""
        self.janela.title(f"Editor de imagem - {os.path.basename(self.ed.caminho)}{marca}")

    def _mensagem(self, texto):
        self.status.config(text=texto)

    def _atualizar_status(self):
        largura, altura = self.ed.tamanho
        nome = dict(FERRAMENTAS)[self.ferramenta.get()]
        self._mensagem(f"{largura}×{altura} px   |   Zoom {round(self.escala * 100)}%   |   "
                       f"Ferramenta: {nome}")


def ha_edicao_pendente():
    """True se alguma janela de edição aberta tem alterações não salvas."""
    return any(j.ed is not None and j.ed.precisa_salvar for j in _janelas_abertas)


def abrir_editor_carregando(raiz, nome):
    """Abre a janela na hora, mostrando "Convertendo...". Devolve a janela:
    chame .carregar(ImagemEditavel) quando a imagem estiver pronta, ou .cancelar()."""
    return JanelaEditor(raiz, nome)


def abrir_editor(raiz, caminho):
    """Abre uma janela de edição para um arquivo de imagem que já existe."""
    janela = JanelaEditor(raiz, os.path.basename(caminho))
    janela.carregar(ImagemEditavel(caminho))
    return janela
