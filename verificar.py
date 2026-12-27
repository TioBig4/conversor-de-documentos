"""Autoverificação: confere se cada peça do programa funciona neste computador.

    python gesto.py --verificar            (ou:  ConversorDeDocumentos.exe --verificar)

Serve para quem gerou o .exe (conferir se o empacotamento deu certo) e para
quem recebe o programa: se algo não funcionar, o resultado mostra exatamente
qual peça falhou, e esse texto pode ser enviado a quem passou o programa.
"""
import importlib
import io
import os
import platform
import tempfile

import sistema_windows as sistema


class Aviso(Exception):
    """Algo que não impede o programa de funcionar, mas limita um recurso."""


def _importar(*modulos):
    def conferir():
        versoes = []
        for nome in modulos:
            modulo = importlib.import_module(nome)
            versao = getattr(modulo, "__version__", "")
            if versao:
                versoes.append(str(versao))
        return " ".join(versoes)
    return conferir


def _leitura_dos_icones():
    from pywinauto import Desktop

    Desktop(backend="uia").from_point(0, 0)  # só pergunta o que há no canto da tela: não clica em nada
    return ""


def _area_de_trabalho():
    existentes, tentadas = sistema.pastas_da_area_de_trabalho()
    if not existentes:
        raise OSError(f"não encontrei a pasta ({tentadas[0] if tentadas else 'sem resposta do Windows'})")
    return "; ".join(existentes)


def _pasta_de_registros():
    os.makedirs(sistema.PASTA_DE_DADOS, exist_ok=True)
    with tempfile.TemporaryFile(dir=sistema.PASTA_DE_DADOS):
        pass  # só prova que dá para gravar ali
    return sistema.PASTA_DE_DADOS


def _documento_word():
    from docx import Document

    Document()  # abrir o modelo interno do python-docx prova que ele veio junto
    return ""


def _pdf_de_teste():
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    memoria = io.BytesIO()
    SimpleDocTemplate(memoria).build([Paragraph("teste", getSampleStyleSheet()["BodyText"])])
    return memoria.getvalue()


def _criar_pdf():
    _pdf_de_teste()
    return ""


def _desenhar_pagina():
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    pagina = pymupdf.open(stream=_pdf_de_teste(), filetype="pdf")[0]
    pixmap = pagina.get_pixmap()
    return f"página desenhada ({pixmap.width}x{pixmap.height})"


def _word_instalado():
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CLSID"))
    except FileNotFoundError:
        raise Aviso("Microsoft Word não encontrado") from None
    return "encontrado"


# (o que é conferido, como conferir, é essencial?, o que acontece se faltar)
PECAS = [
    ("Janelas (tkinter)", _importar("tkinter"), True, ""),
    ("Imagens (Pillow)", _importar("PIL.Image", "PIL.ImageTk"), True, ""),
    ("Vigia do mouse e do teclado (pynput)", _importar("pynput.mouse", "pynput.keyboard"), True, ""),
    ("Ícone perto do relógio (pystray)", _importar("pystray"), True, ""),
    ("Leitura dos ícones do Desktop (pywinauto)", _leitura_dos_icones, True, ""),
    ("Área de Trabalho", _area_de_trabalho, True, ""),
    ("Pasta de registros", _pasta_de_registros, True, ""),
    ("PDF: ler (pypdf)", _importar("pypdf"), True, ""),
    ("Word: criar documentos (python-docx)", _documento_word, True, ""),
    ("PDF: criar (reportlab)", _criar_pdf, True, ""),
    ("PDF: desenhar páginas (PyMuPDF)", _desenhar_pagina, True, ""),
    ("PDF para DOCX com layout (pdf2docx)", _importar("pdf2docx"), False,
     "PDF -> DOCX sairá só com o texto."),
    ("Microsoft Word (DOCX para PDF/imagem fiel)", _word_instalado, False,
     "DOCX -> PDF/imagem sairá só com o texto."),
]


def montar_relatorio(pecas=None):
    """Confere cada peça. Devolve (texto do relatório, quantas peças essenciais falharam)."""
    pecas = PECAS if pecas is None else pecas
    como_exe = "sim" if sistema.executando_como_exe() else "não (rodando pelo Python)"
    linhas = [f"Verificação do {sistema.NOME_DO_PROGRAMA}",
              f"Python {platform.python_version()} | {platform.platform()} | .exe: {como_exe}", ""]
    falhas = avisos = 0
    for descricao, funcao, essencial, consequencia in pecas:
        try:
            detalhe = funcao()
            linhas.append(f"[OK]      {descricao}" + (f" - {detalhe}" if detalhe else ""))
        except Aviso as aviso:
            avisos += 1
            linhas.append(f"[AVISO]   {descricao}: {aviso}. {consequencia}".rstrip())
        except Exception as erro:
            motivo = f"{type(erro).__name__}: {erro}"
            if essencial:
                falhas += 1
                linhas.append(f"[FALHOU]  {descricao}: {motivo}")
            else:
                avisos += 1
                linhas.append(f"[AVISO]   {descricao}: {motivo}. {consequencia}".rstrip())

    linhas.append("")
    if falhas:
        linhas.append(f"Resultado: {falhas} peça(s) essencial(is) com defeito. O programa pode não "
                      "funcionar direito. Envie este texto a quem lhe passou o programa.")
    elif avisos:
        linhas.append("Resultado: o essencial funciona. Os avisos acima só limitam alguns recursos.")
    else:
        linhas.append("Resultado: tudo funcionando.")
    return "\n".join(linhas), falhas


def executar():
    texto, falhas = montar_relatorio()
    if sistema.rodando_no_terminal():
        print(texto)
    else:  # o .exe não tem janela de terminal: mostra numa caixa (e grava no registro)
        sistema.mostrar_mensagem(texto, "erro" if falhas else "info")
