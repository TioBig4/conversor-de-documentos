"""Parte do programa que conversa com o Windows.

- log em arquivo (sem janela de terminal, os print() não teriam onde aparecer)
- instância única (não deixa abrir o programa duas vezes)
- início automático junto com o Windows
- ícone perto do relógio, com o menu "Sair"

Tudo que é específico do Windows fica aqui. Para levar o projeto para Mac ou
Linux, só este arquivo precisa ser trocado.

Uso pelo terminal:
    python gesto.py --instalar    liga o início automático e já inicia em segundo plano
    python gesto.py --remover     desliga o início automático
"""
import ctypes
import functools
import os
import sys
from datetime import datetime

NOME_DO_PROGRAMA = "Conversor de documentos"
NOME_NO_REGISTRO = "ConversorDocumentosEmTempoReal"
CHAVE_RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
NOME_DO_MUTEX = "Local\\ConversorDocumentosEmTempoReal"
ERRO_JA_EXISTE = 183
DIREITO_SINCRONIZAR = 0x00100000

def executando_como_exe():
    """True quando o programa roda como .exe (gerado pelo PyInstaller), e não por 'python gesto.py'."""
    return bool(getattr(sys, "frozen", False))


def _pasta_do_programa():
    if executando_como_exe():
        return os.path.dirname(sys.executable)  # dentro do .exe, __file__ aponta para um lugar interno
    return os.path.dirname(os.path.abspath(__file__))


PASTA_DO_PROGRAMA = _pasta_do_programa()
SCRIPT = os.path.join(PASTA_DO_PROGRAMA, "gesto.py")
PASTA_DE_DADOS = os.path.join(os.environ.get("LOCALAPPDATA", PASTA_DO_PROGRAMA),
                              "ConversorDocumentos")
ARQUIVO_DE_LOG = os.path.join(PASTA_DE_DADOS, "conversor.log")

_mutex = None  # precisa ficar guardado enquanto o programa roda


# ---------- Terminal e log ----------

def rodando_no_terminal():
    """True se o programa foi iniciado por um terminal (python gesto.py)."""
    original = sys.__stdout__
    return original is not None and original.isatty()


def configurar_log():
    """Sem terminal, guarda tudo que seria impresso num arquivo de log.

    Devolve o caminho do log, ou None se estiver rodando no terminal.
    """
    if rodando_no_terminal():
        return None
    os.makedirs(PASTA_DE_DADOS, exist_ok=True)
    grande = os.path.exists(ARQUIVO_DE_LOG) and os.path.getsize(ARQUIVO_DE_LOG) > 1_000_000
    arquivo = open(ARQUIVO_DE_LOG, "w" if grande else "a", encoding="utf-8", buffering=1)
    sys.stdout = arquivo
    sys.stderr = arquivo
    print(f"\n=== Iniciado em {datetime.now():%d/%m/%Y %H:%M:%S} ===")
    return ARQUIVO_DE_LOG


def mostrar_mensagem(texto, tipo="info"):
    """Caixa de mensagem do Windows (aparece mesmo sem terminal).

    tipo: "erro", "aviso" ou "info". A chamada espera o usuário fechar a
    caixa, então use numa thread à parte se não quiser travar o programa.
    """
    print(texto)
    icones = {"erro": 0x10, "aviso": 0x30, "info": 0x40}
    sempre_na_frente = 0x10000 | 0x40000  # em primeiro plano e no topo
    ctypes.windll.user32.MessageBoxW(None, texto, NOME_DO_PROGRAMA,
                                     icones.get(tipo, 0x40) | sempre_na_frente)


def area_do_monitor(x, y):
    """(esquerda, topo, direita, base) da área útil do monitor onde está o ponto (x, y).

    Com mais de um monitor, é isso que impede o balão de abrir "no meio" de dois.
    """
    from ctypes import wintypes

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                    ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    user32 = ctypes.WinDLL("user32")
    user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    user32.MonitorFromPoint.restype = wintypes.HANDLE
    user32.GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(MONITORINFO)]

    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    monitor = user32.MonitorFromPoint(wintypes.POINT(int(x), int(y)), 2)  # 2 = o mais próximo
    user32.GetMonitorInfoW(monitor, ctypes.byref(info))
    area = info.rcWork
    return area.left, area.top, area.right, area.bottom


# ---------- Instância única ----------

def _kernel32():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    return kernel32


def instancia_ativa():
    """True se já existe outra cópia do programa rodando (sem criar nada)."""
    kernel32 = _kernel32()
    handle = kernel32.OpenMutexW(DIREITO_SINCRONIZAR, False, NOME_DO_MUTEX)
    if handle:
        kernel32.CloseHandle(handle)
        return True
    return False


def registrar_instancia():
    """Marca esta cópia como a que está rodando. Devolve False se já havia outra."""
    global _mutex
    kernel32 = _kernel32()
    _mutex = kernel32.CreateMutexW(None, False, NOME_DO_MUTEX)
    return ctypes.get_last_error() != ERRO_JA_EXISTE


# ---------- Início automático ----------

def _executavel_sem_janela():
    """pythonw.exe roda o programa sem abrir a janela preta do terminal."""
    pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    return pythonw if os.path.exists(pythonw) else sys.executable


def _linha_de_comando(argumentos=()):
    """Como abrir o programa: o próprio .exe, ou o pythonw.exe com o gesto.py."""
    if executando_como_exe():
        return [sys.executable, *argumentos]
    return [_executavel_sem_janela(), SCRIPT, *argumentos]


def _comando_de_inicio():
    return " ".join(f'"{parte}"' for parte in _linha_de_comando())


def inicio_automatico_ativo():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN) as chave:
            valor, _ = winreg.QueryValueEx(chave, NOME_NO_REGISTRO)
    except FileNotFoundError:
        return False
    # Só vale se aponta para ESTA pasta (se você mover o projeto, liga de novo)
    return valor == _comando_de_inicio()


def ativar_inicio_automatico():
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE) as chave:
        winreg.SetValueEx(chave, NOME_NO_REGISTRO, 0, winreg.REG_SZ, _comando_de_inicio())


def desativar_inicio_automatico():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CHAVE_RUN, 0, winreg.KEY_SET_VALUE) as chave:
            winreg.DeleteValue(chave, NOME_NO_REGISTRO)
    except FileNotFoundError:
        pass  # já não estava ligado


def aguardar_instancia_anterior(segundos=10):
    """Usado ao reiniciar: espera a cópia antiga terminar antes de seguir."""
    import time

    limite = time.time() + segundos
    while instancia_ativa() and time.time() < limite:
        time.sleep(0.2)


def iniciar_em_segundo_plano(argumentos=()):
    """Abre o programa sem janela e desligado deste terminal."""
    import subprocess

    ambiente = dict(os.environ)
    if executando_como_exe():
        # Reabrir o próprio .exe: sem isto, no modo "um arquivo só", a cópia nova tentaria
        # usar a pasta temporária da antiga, que some quando a antiga fecha.
        ambiente["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    subprocess.Popen(
        _linha_de_comando(argumentos), cwd=PASTA_DO_PROGRAMA, env=ambiente, close_fds=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def _dizer(linhas):
    """Mostra o texto no terminal; sem terminal (o .exe não tem janela), numa caixa de mensagem."""
    texto = "\n".join(linhas)
    if rodando_no_terminal():
        print(texto)
    else:
        mostrar_mensagem(texto)


def instalar():
    """python gesto.py --instalar"""
    ativar_inicio_automatico()
    linhas = ["Início automático ligado: o programa abrirá sozinho quando você entrar no Windows."]
    if instancia_ativa():
        linhas.append("O programa já está rodando (veja o ícone perto do relógio).")
    else:
        iniciar_em_segundo_plano()
        linhas.append("Programa iniciado em segundo plano. Procure o ícone perto do relógio.")
    linhas.append(f"Se algo der errado, o registro fica em: {ARQUIVO_DE_LOG}")
    _dizer(linhas)


def remover():
    """python gesto.py --remover"""
    desativar_inicio_automatico()
    _dizer(["Início automático desligado.",
            "O programa continua rodando até você clicar em 'Sair' no ícone perto do relógio."])


def primeira_execucao():
    """True só na primeira vez que o programa roda neste computador."""
    marcador = os.path.join(PASTA_DE_DADOS, "primeira_execucao")
    if os.path.exists(marcador):
        return False
    try:
        os.makedirs(PASTA_DE_DADOS, exist_ok=True)
        open(marcador, "w").close()
    except OSError:
        pass  # sem poder gravar, a pergunta volta a aparecer da próxima vez: sem problema
    return True


def perguntar_sim_ou_nao(texto):
    """Caixa com os botões Sim e Não. Devolve True para Sim. Espera a resposta."""
    MB_YESNO, MB_INFORMACAO, EM_PRIMEIRO_PLANO, NO_TOPO = 0x4, 0x40, 0x10000, 0x40000
    resposta = ctypes.windll.user32.MessageBoxW(None, texto, NOME_DO_PROGRAMA,
                                                MB_YESNO | MB_INFORMACAO | EM_PRIMEIRO_PLANO | NO_TOPO)
    return resposta == 6  # IDYES


# ---------- Onde fica a Área de Trabalho ----------

FOLDERID_AREA_DE_TRABALHO = "B4BFCC3A-DB2C-424C-B029-7FE99A87C641"
FOLDERID_AREA_DE_TRABALHO_PUBLICA = "C4AA340D-F20F-4863-AFEF-F87EF2E6BA25"


@functools.lru_cache(maxsize=None)
def _classe_guid():
    """A estrutura GUID do Windows, definida uma única vez (veja _estruturas_do_windows)."""
    class GUID(ctypes.Structure):
        # Tamanhos fixos (4 + 2 + 2 + 8 = 16 bytes), iguais em qualquer sistema
        _fields_ = [("Data1", ctypes.c_uint32), ("Data2", ctypes.c_uint16),
                    ("Data3", ctypes.c_uint16), ("Data4", ctypes.c_ubyte * 8)]

    return GUID


def _guid(texto):
    import uuid

    u = uuid.UUID(texto)
    return _classe_guid()(u.time_low, u.time_mid, u.time_hi_version,
                          (ctypes.c_ubyte * 8)(*u.bytes[8:]))


def pasta_conhecida(guid_texto):
    """Pergunta ao Windows onde fica uma pasta especial (Área de Trabalho, etc.)."""
    from ctypes import wintypes

    GUID = _classe_guid()
    shell32 = ctypes.WinDLL("shell32")
    ole32 = ctypes.WinDLL("ole32")
    shell32.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                                             ctypes.POINTER(ctypes.c_void_p)]
    shell32.SHGetKnownFolderPath.restype = ctypes.c_long
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]

    texto = ctypes.c_void_p()
    resultado = shell32.SHGetKnownFolderPath(ctypes.byref(_guid(guid_texto)), 0, None,
                                             ctypes.byref(texto))
    try:
        if resultado != 0 or not texto.value:
            raise OSError(f"o Windows não informou a pasta (código {resultado})")
        return ctypes.wstring_at(texto.value)
    finally:
        if texto.value:
            ole32.CoTaskMemFree(texto)  # a memória do texto é do Windows: devolve


def pastas_da_area_de_trabalho():
    """Onde ficam os itens que aparecem na Área de Trabalho.

    Pergunta ao Windows (ele sabe se a pasta foi movida para o OneDrive ou
    renomeada) e inclui a Área de Trabalho pública, que também mostra ícones.
    Devolve (existentes, tentadas): a 1ª pasta de 'tentadas' é a do usuário.
    """
    tentadas = []
    for guid in (FOLDERID_AREA_DE_TRABALHO, FOLDERID_AREA_DE_TRABALHO_PUBLICA):
        try:
            caminho = pasta_conhecida(guid)
        except Exception as erro:
            print(f"Não consegui perguntar ao Windows onde fica a Área de Trabalho: {erro}")
            continue
        if caminho and caminho not in tentadas:
            tentadas.append(caminho)
    if not tentadas:  # plano B: os lugares mais comuns
        casa = os.path.expanduser("~")
        tentadas = [os.path.join(casa, "Desktop"), os.path.join(casa, "OneDrive", "Desktop"),
                    os.path.join(casa, "OneDrive", "Área de Trabalho")]
    existentes = [pasta for pasta in tentadas if os.path.isdir(pasta)]
    return existentes, tentadas


# ---------- Janela flutuante com transparência (a roleta) ----------

def escala_da_tela():
    """Quanto o Windows amplia a tela (1.0 = 100%, 1.25 = 125%...)."""
    try:
        dpi = ctypes.windll.user32.GetDpiForSystem()
        return min(3.0, max(1.0, dpi / 96))
    except Exception:
        return 1.0


def para_bgra_premultiplicado(imagem):
    """Converte uma imagem RGBA (Pillow) no formato que o Windows espera:
    bytes na ordem B, G, R, A, com as cores já multiplicadas pela transparência."""
    from PIL import Image, ImageChops

    r, g, b, a = imagem.convert("RGBA").split()
    pronta = Image.merge("RGBA", (ImageChops.multiply(r, a), ImageChops.multiply(g, a),
                                  ImageChops.multiply(b, a), a))
    return pronta.tobytes("raw", "BGRA")


@functools.lru_cache(maxsize=None)
def _estruturas_do_windows():
    """Define as estruturas do Windows UMA ÚNICA VEZ (o resultado fica guardado).

    Importante: cada chamada que criasse as classes de novo daria classes
    diferentes, e o ctypes recusa um BITMAPINFO de uma classe onde espera o de
    outra ("expected LP_BITMAPINFO instance instead of pointer to BITMAPINFO").
    """
    from ctypes import wintypes

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    class BITMAPINFO(ctypes.Structure):
        _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 1)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class SIZE(ctypes.Structure):
        _fields_ = [("cx", wintypes.LONG), ("cy", wintypes.LONG)]

    return BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, wintypes.POINT, SIZE


def _funcoes_de_janela():
    """Carrega as funções do Windows que desenham janelas com transparência por pixel."""
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    BITMAPINFO, _, BLENDFUNCTION, POINT, SIZE = _estruturas_do_windows()

    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.SetWindowPos.restype = wintypes.BOOL
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.UpdateLayeredWindow.argtypes = [
        wintypes.HWND, wintypes.HDC, ctypes.POINTER(POINT), ctypes.POINTER(SIZE), wintypes.HDC,
        ctypes.POINTER(POINT), wintypes.COLORREF, ctypes.POINTER(BLENDFUNCTION), wintypes.DWORD]
    user32.UpdateLayeredWindow.restype = wintypes.BOOL
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.POINTER(BITMAPINFO), wintypes.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    return user32, gdi32


class JanelaFlutuante:
    """Janela sem borda, sempre no topo, que não rouba o foco nem o clique, e
    que mostra uma imagem RGBA com transparência (a roleta).

    modo="auto": tenta a transparência por pixel do Windows (bordas suaves) e,
    se algo falhar, usa o plano B do Tk (bordas mais "duras" e sem translucidez).
    modo="tk": usa só o plano B.
    Depois de criada, o atributo .modo diz qual dos dois está em uso.
    """

    COR_CHAVE = "#010203"  # cor que o plano B torna invisível (não aparece no desenho)

    def __init__(self, raiz, imagem, esquerda, topo, modo="auto"):
        import tkinter as tk

        self._tk = tk
        self._raiz = raiz
        self.esquerda, self.topo = esquerda, topo
        self.largura, self.altura = imagem.size
        self.janela = self._criar_janela()

        self.modo = None
        self._rotulo = None
        if modo in ("auto", "alpha"):
            try:
                self._preparar_alpha()
                self._pintar_alpha(imagem)
                self.modo = "alpha"
            except Exception as erro:
                print(f"Transparência suave indisponível ({type(erro).__name__}: {erro}). "
                      "Usando o plano B.")
        if self.modo is None:
            # Se a transparência suave falhou no meio, a janela atual já foi marcada
            # como "em camadas" pelo Windows. Melhor começar de novo, com uma limpa.
            self.fechar()
            self.janela = self._criar_janela()
            self._preparar_tk()
            self._pintar_tk(imagem)
            self.modo = "tk"

    def _criar_janela(self):
        janela = self._tk.Toplevel(self._raiz)
        janela.overrideredirect(True)
        janela.attributes("-topmost", True)
        # "+-30" (e não "-30"): "-" sozinho no Tk significa "a partir da borda direita"
        janela.geometry(f"{self.largura}x{self.altura}+{self.esquerda}+{self.topo}")
        janela.update_idletasks()
        return janela

    def mostrar(self, imagem):
        """Troca a imagem exibida (mesmo tamanho e mesma posição)."""
        if self.modo == "alpha":
            self._pintar_alpha(imagem)
        else:
            self._pintar_tk(imagem)

    def fechar(self):
        try:
            self.janela.destroy()
        except self._tk.TclError:
            pass

    # ----- modo "alpha": transparência por pixel -----

    def _preparar_alpha(self):
        GWL_EXSTYLE = -20
        WS_EX_TRANSPARENT = 0x00000020    # o mouse "atravessa" a janela
        WS_EX_TOOLWINDOW = 0x00000080     # não aparece na barra de tarefas
        WS_EX_LAYERED = 0x00080000        # permite transparência por pixel
        WS_EX_NOACTIVATE = 0x08000000     # não rouba o foco
        SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_FRAMECHANGED = 0x1, 0x2, 0x10, 0x20
        GA_ROOT = 2

        self._user32, self._gdi32 = _funcoes_de_janela()
        hwnd = self._user32.GetAncestor(self.janela.winfo_id(), GA_ROOT)
        if not hwnd:
            raise OSError("não achei a janela do Windows")
        estilo = self._user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        self._user32.SetWindowLongW(hwnd, GWL_EXSTYLE, estilo | WS_EX_LAYERED | WS_EX_TRANSPARENT
                                    | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)
        self._user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0,  # -1 = HWND_TOPMOST
                                  SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED)
        self._hwnd = hwnd

    def _pintar_alpha(self, imagem):
        BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, POINT, SIZE = _estruturas_do_windows()
        user32, gdi32 = self._user32, self._gdi32
        dados = para_bgra_premultiplicado(imagem)

        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth = self.largura
        info.bmiHeader.biHeight = -self.altura  # negativo = a 1ª linha é a de cima
        info.bmiHeader.biPlanes = 1
        info.bmiHeader.biBitCount = 32
        info.bmiHeader.biCompression = 0  # BI_RGB

        tela = user32.GetDC(None)
        memoria = gdi32.CreateCompatibleDC(tela)
        try:
            enderecos = ctypes.c_void_p()
            bitmap = gdi32.CreateDIBSection(tela, ctypes.byref(info), 0, ctypes.byref(enderecos), None, 0)
            if not bitmap or not enderecos.value:
                raise OSError("não consegui criar a imagem na memória do Windows")
            try:
                anterior = gdi32.SelectObject(memoria, bitmap)
                ctypes.memmove(enderecos.value, dados, len(dados))
                destino = POINT(self.esquerda, self.topo)
                tamanho = SIZE(self.largura, self.altura)
                origem = POINT(0, 0)
                mistura = BLENDFUNCTION(0, 0, 255, 1)  # AC_SRC_OVER, transparência da própria imagem
                if not user32.UpdateLayeredWindow(self._hwnd, tela, ctypes.byref(destino),
                                                  ctypes.byref(tamanho), memoria, ctypes.byref(origem),
                                                  0, ctypes.byref(mistura), 2):  # 2 = ULW_ALPHA
                    raise OSError(f"UpdateLayeredWindow falhou (erro {ctypes.get_last_error()})")
                gdi32.SelectObject(memoria, anterior)
            finally:
                gdi32.DeleteObject(bitmap)
        finally:
            gdi32.DeleteDC(memoria)
            user32.ReleaseDC(None, tela)

    # ----- modo "tk": plano B -----

    def _preparar_tk(self):
        self.janela.configure(bg=self.COR_CHAVE)
        self.janela.attributes("-transparentcolor", self.COR_CHAVE)
        self._rotulo = self._tk.Label(self.janela, bd=0, highlightthickness=0, bg=self.COR_CHAVE)
        self._rotulo.pack()

    def _pintar_tk(self, imagem):
        from PIL import Image, ImageTk

        chave = tuple(int(self.COR_CHAVE[i:i + 2], 16) for i in (1, 3, 5))
        plano = Image.new("RGB", imagem.size, chave)
        plano.paste(imagem, (0, 0), imagem)  # sem translucidez: mistura com a cor-chave
        self._foto = ImageTk.PhotoImage(plano)  # precisa ficar guardada, senão a imagem some
        self._rotulo.config(image=self._foto)


# ---------- Ícone perto do relógio ----------

def desenhar_icone(tamanho=64):
    from PIL import Image, ImageDraw

    e = tamanho / 64
    imagem = Image.new("RGBA", (tamanho, tamanho), (0, 0, 0, 0))
    d = ImageDraw.Draw(imagem)
    azul = (30, 136, 229, 255)
    d.rounded_rectangle([2 * e, 2 * e, 62 * e, 62 * e], radius=12 * e, fill=azul)
    # folha de papel com a pontinha dobrada
    d.polygon([(14 * e, 9 * e), (34 * e, 9 * e), (42 * e, 17 * e), (42 * e, 55 * e),
               (14 * e, 55 * e)], fill=(255, 255, 255, 255))
    d.polygon([(34 * e, 9 * e), (34 * e, 17 * e), (42 * e, 17 * e)], fill=(176, 206, 240, 255))
    for y in (24, 31, 38):
        d.rectangle([19 * e, y * e, 37 * e, (y + 3) * e], fill=azul)
    # seta de conversão
    d.polygon([(36 * e, 43 * e), (48 * e, 43 * e), (48 * e, 37 * e), (60 * e, 47 * e),
               (48 * e, 57 * e), (48 * e, 51 * e), (36 * e, 51 * e)],
              fill=(255, 193, 7, 255), outline=azul)
    return imagem


def criar_bandeja(ao_sair, ao_reiniciar=None):
    """Cria o ícone perto do relógio. Devolve o ícone, ou None se faltar o pystray.

    ao_sair / ao_reiniciar: funções chamadas pelos itens do menu. Elas rodam na
    thread do ícone, então devem só avisar o programa principal.
    """
    try:
        import pystray
    except ImportError:
        return None

    def alternar_inicio(icone, item):
        try:
            if inicio_automatico_ativo():
                desativar_inicio_automatico()
            else:
                ativar_inicio_automatico()
        except Exception as erro:
            print("Não consegui mudar o início automático:", erro)
        icone.update_menu()

    menu = pystray.Menu(
        pystray.MenuItem(f"{NOME_DO_PROGRAMA} (ativo)", lambda icone, item: None, enabled=False),
        pystray.MenuItem("Iniciar com o Windows", alternar_inicio,
                         checked=lambda item: inicio_automatico_ativo()),
        pystray.Menu.SEPARATOR,
        *([pystray.MenuItem("Reiniciar", lambda icone, item: ao_reiniciar())]
          if ao_reiniciar else []),
        pystray.MenuItem("Sair", lambda icone, item: ao_sair()),
    )
    icone = pystray.Icon("conversor", desenhar_icone(), NOME_DO_PROGRAMA, menu)
    icone.run_detached()  # roda o ícone em segundo plano, sem prender o programa
    return icone
