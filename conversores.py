"""Parte 'back' do projeto: só conversões, sem interface e sem mouse.

Teste direto pelo terminal, sem o balão:
    python conversores.py "C:\\caminho\\do\\arquivo.pdf"
Isso converte o arquivo para todos os outros formatos.
"""
import csv
import io
import os
import re
import sys
from html.parser import HTMLParser

# Ordem em que as opções aparecem no balão
FORMATOS = ["pdf", "docx", "txt", "csv", "html", "png", "jpeg"]

# Formatos de imagem: depois de converter para um destes, o editor abre
FORMATOS_DE_IMAGEM = ("png", "jpeg")

# Extensões que são o mesmo formato
APELIDOS = {"htm": "html", "jpg": "jpeg"}

# Nome do módulo que falta -> nome do pacote para o pip
PACOTES = {
    "docx": "python-docx",
    "fitz": "pymupdf",
    "pymupdf": "pymupdf",
    "pythoncom": "pywin32",
    "PIL": "pillow",
}


# ---------- Utilidades de leitura ----------

def formato_do_arquivo(caminho):
    extensao = os.path.splitext(caminho)[1].lower().lstrip(".")
    return APELIDOS.get(extensao, extensao)


def opcoes_de_conversao(caminho):
    """Só oferece destinos que existem para o formato DESTE arquivo."""
    origem = formato_do_arquivo(caminho)
    return [f for f in FORMATOS if (origem, f) in CONVERSORES]


def ler_texto(caminho):
    """Lê um arquivo de texto tentando as codificações mais comuns no Brasil."""
    for codificacao in ("utf-8-sig", "cp1252"):
        try:
            with open(caminho, encoding=codificacao) as arquivo:
                return arquivo.read()
        except UnicodeDecodeError:
            continue
    with open(caminho, encoding="utf-8", errors="replace") as arquivo:
        return arquivo.read()


def ler_csv(caminho):
    """Devolve o CSV como lista de linhas (cada linha é uma lista de células)."""
    texto = ler_texto(caminho)
    try:
        dialeto = csv.Sniffer().sniff(texto[:4096], delimiters=",;\t|")
    except csv.Error:
        dialeto = csv.excel
    return list(csv.reader(io.StringIO(texto, newline=""), dialeto))


def gravar_csv(linhas, destino):
    # ';' + utf-8-sig: é o que o Excel em português abre sem bagunçar acentos
    with open(destino, "w", encoding="utf-8-sig", newline="") as arquivo:
        csv.writer(arquivo, delimiter=";").writerows(linhas)


def separar_colunas(texto):
    """Acha uma tabela dentro de um texto simples. Devolve [] se não houver.

    Só conta como tabela se houver 2 ou mais linhas e TODAS tiverem o mesmo
    separador, o mesmo número de vezes. Assim uma frase com vírgulas não
    vira tabela por engano.
    """
    linhas = [l for l in texto.splitlines() if l.strip()]
    if len(linhas) < 2:
        return []
    for separador in ("\t", ";", "|", ","):
        contagens = {l.count(separador) for l in linhas}
        if len(contagens) == 1 and 0 not in contagens:
            return [[c.strip() for c in l.split(separador)] for l in linhas]
    return []


# ---------- Listas e tabelas (para a conversão em CSV) ----------

class ConversaoDescartada(Exception):
    """Levantada quando a conversão não faz sentido: nenhum arquivo é criado."""


# Marcadores de lista: bolinhas, traços, asterisco e as bolinhas "escondidas"
# que alguns PDFs usam (\uf0b7 etc.)
MARCADORES = r"•●▪◦·‣⁃\uf0b7\uf0a7\uf076*\-–—"
SO_MARCADOR = re.compile(r"^\s*[" + MARCADORES + r"]\s*$")
ITEM_DE_LISTA = re.compile(
    r"^\s*(?:[" + MARCADORES + r"]|\d{1,2}[.)]|[a-zA-Z]\))\s+(\S.*)$"
)


def itens_de_lista(linhas):
    """Devolve só o texto dos itens de lista, sem o marcador."""
    itens = []
    marcador_solto = False  # PDFs às vezes põem a bolinha numa linha e o texto na próxima
    for linha in linhas:
        if SO_MARCADOR.match(linha):
            marcador_solto = True
            continue
        if marcador_solto and linha.strip():
            itens.append(linha.strip())
            marcador_solto = False
            continue
        achou = ITEM_DE_LISTA.match(linha)
        if achou:
            itens.append(achou.group(1).strip())
    return itens


def tabela_valida(linhas):
    """Evita falsos positivos: precisa de 2+ linhas, 2+ colunas e algum conteúdo."""
    colunas = max((len(l) for l in linhas), default=0)
    return len(linhas) >= 2 and colunas >= 2 and any(c for l in linhas for c in l)


def paragrafo_e_item_de_lista(paragrafo):
    """No Word: o parágrafo está numa lista com marcadores ou numeração?"""
    estilo = (paragrafo.style.name or "").lower() if paragrafo.style is not None else ""
    if estilo.startswith(("heading", "title")):
        return False  # títulos numerados não são lista
    if estilo.startswith("list"):
        return True  # "List Bullet", "List Number", "List Paragraph"...
    propriedades = paragrafo._p.pPr
    return propriedades is not None and propriedades.numPr is not None


def sem_linhas_vazias_no_fim(linhas):
    while linhas and not any(linhas[-1]):
        linhas.pop()
    return linhas


def normalizar(linhas):
    """Deixa todas as linhas com o mesmo número de colunas."""
    colunas = max((len(l) for l in linhas), default=0)
    return [list(l) + [""] * (colunas - len(l)) for l in linhas]


# ---------- DOCX: leitura em ordem ----------

def blocos_do_docx(documento):
    """Devolve parágrafos e tabelas na ordem em que aparecem no documento."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for filho in documento.element.body.iterchildren():
        if filho.tag.endswith("}p"):
            yield Paragraph(filho, documento)
        elif filho.tag.endswith("}tbl"):
            yield Table(filho, documento)


def linhas_da_tabela(tabela):
    return [[celula.text.strip() for celula in linha.cells] for linha in tabela.rows]


# ---------- PDF: leitura ----------

def texto_das_paginas(origem):
    from pypdf import PdfReader

    leitor = PdfReader(origem)
    return [pagina.extract_text() or "" for pagina in leitor.pages]


def tabelas_do_pdf(origem):
    """Tenta achar tabelas no PDF (usa o PyMuPDF, que o pdf2docx já instala)."""
    try:
        import pymupdf as fitz  # nome novo
    except ImportError:
        try:
            import fitz  # nome antigo, para versões velhas do PyMuPDF
        except ImportError:
            return []

    tabelas = []
    try:
        with fitz.open(origem) as pdf:
            for pagina in pdf:
                for tabela in pagina.find_tables().tables:
                    linhas = [
                        ["" if c is None else str(c).replace("\n", " ").strip() for c in linha]
                        for linha in tabela.extract()
                    ]
                    tabelas.append(linhas)
    except AttributeError:
        return []  # versão antiga do PyMuPDF, sem find_tables
    return tabelas


# ---------- PDF: escrita (reportlab) ----------

def paragrafo_pdf(texto, estilo):
    from reportlab.platypus import Paragraph
    from xml.sax.saxutils import escape

    conteudo = escape(texto).replace("\n", "<br/>") if texto.strip() else "&nbsp;"
    return Paragraph(conteudo, estilo)


def tabela_pdf(linhas):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, Table, TableStyle
    from xml.sax.saxutils import escape

    linhas = normalizar(linhas)
    colunas = len(linhas[0])
    largura_util = A4[0] - 80
    estilo = ParagraphStyle("celula", parent=getSampleStyleSheet()["BodyText"],
                            fontSize=8, leading=10)
    dados = [[Paragraph(escape(c), estilo) for c in linha] for linha in linhas]

    tabela = Table(dados, colWidths=[largura_util / colunas] * colunas, repeatRows=1)
    tabela.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    return tabela


def gerar_pdf(destino, elementos):
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate

    SimpleDocTemplate(destino, pagesize=A4, leftMargin=40, rightMargin=40,
                      topMargin=40, bottomMargin=40).build(elementos)


# ---------- Blocos: um formato "intermediário" ----------
# Em vez de criar uma função para cada par de formatos, lemos a origem como
# uma lista de blocos e escrevemos o destino a partir dela. Cada bloco é:
#   ("h1".."h6", texto)  título
#   ("p", texto)         parágrafo (pode ter "\n" dentro)
#   ("li", texto)        item de lista
#   ("tabela", linhas)   tabela (lista de linhas, cada linha uma lista de células)

# ----- ler: origem -> blocos -----

def txt_para_blocos(texto, detectar_tabela=True):
    if detectar_tabela:
        tabela = separar_colunas(texto)
        if tabela:
            return [("tabela", tabela)]

    blocos = []
    paragrafo = []

    def fechar_paragrafo():
        if paragrafo:
            blocos.append(("p", "\n".join(paragrafo)))
            paragrafo.clear()

    for linha in texto.splitlines():
        if not linha.strip():
            fechar_paragrafo()  # linha em branco separa parágrafos
            continue
        item = ITEM_DE_LISTA.match(linha)
        if item:
            fechar_paragrafo()
            blocos.append(("li", item.group(1).strip()))
        else:
            paragrafo.append(linha.strip())
    fechar_paragrafo()
    return blocos


def docx_para_blocos(origem):
    from docx import Document
    from docx.table import Table

    blocos = []
    for bloco in blocos_do_docx(Document(origem)):
        if isinstance(bloco, Table):
            linhas = linhas_da_tabela(bloco)
            if any(c for linha in linhas for c in linha):
                blocos.append(("tabela", linhas))
            continue

        texto = bloco.text.strip()
        if not texto:
            continue
        estilo = (bloco.style.name or "").lower() if bloco.style is not None else ""
        if estilo.startswith("heading") and estilo[-1:].isdigit():
            nivel = min(max(int(estilo[-1]), 1), 6)
            blocos.append((f"h{nivel}", texto))
        elif estilo == "title":
            blocos.append(("h1", texto))
        elif paragrafo_e_item_de_lista(bloco):
            blocos.append(("li", texto))
        else:
            blocos.append(("p", texto))
    return blocos


def csv_para_blocos(origem):
    linhas = ler_csv(origem)
    if not linhas:
        raise ConversaoDescartada("o CSV está vazio.")
    return [("tabela", linhas)]


def pdf_para_blocos(origem):
    blocos = []
    for pagina in texto_das_paginas(origem):
        blocos.extend(txt_para_blocos(pagina, detectar_tabela=False))
    if not blocos:
        raise ConversaoDescartada("o PDF não tem texto (pode ser um PDF escaneado).")
    return blocos


class LeitorHTML(HTMLParser):
    """Lê um HTML e junta o conteúdo em blocos (ignora scripts, estilos e o <head>)."""

    IGNORADAS = ("script", "style", "head")
    TITULOS = ("h1", "h2", "h3", "h4", "h5", "h6")
    DE_BLOCO = ("p", "div", "ul", "ol", "blockquote", "pre", "section",
                "article", "header", "footer", "main", "br")

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocos = []
        self._texto = []
        self._tipo = "p"
        self._ignorar = 0
        self._tabela = None
        self._linha = None

    def _juntar(self):
        texto = " ".join("".join(self._texto).split())
        self._texto = []
        return texto

    def fechar_bloco(self):
        if self._tabela is not None:
            return  # dentro de uma tabela, o texto pertence às células
        texto = self._juntar()
        if texto:
            self.blocos.append((self._tipo, texto))

    def handle_starttag(self, tag, attrs):
        if tag in self.IGNORADAS:
            self._ignorar += 1
        elif self._ignorar:
            return
        elif tag == "table":
            self.fechar_bloco()
            self._tabela = []
        elif self._tabela is not None:
            if tag == "tr":
                self._linha = []
            elif tag in ("td", "th") and self._linha is not None:
                self._texto = []
        elif tag in self.TITULOS:
            self.fechar_bloco()
            self._tipo = tag
        elif tag == "li":
            self.fechar_bloco()
            self._tipo = "li"
        elif tag in self.DE_BLOCO:
            self.fechar_bloco()
            self._tipo = "p"

    def handle_endtag(self, tag):
        if tag in self.IGNORADAS:
            self._ignorar = max(0, self._ignorar - 1)
        elif self._ignorar:
            return
        elif self._tabela is not None:
            if tag in ("td", "th") and self._linha is not None:
                self._linha.append(self._juntar())
            elif tag == "tr" and self._linha is not None:
                if self._linha:
                    self._tabela.append(self._linha)
                self._linha = None
            elif tag == "table":
                if self._tabela:
                    self.blocos.append(("tabela", self._tabela))
                self._tabela = None
        elif tag in self.TITULOS or tag == "li" or tag in self.DE_BLOCO:
            self.fechar_bloco()
            self._tipo = "p"

    def handle_data(self, data):
        if not self._ignorar:
            self._texto.append(data)


def html_para_blocos(texto):
    leitor = LeitorHTML()
    leitor.feed(texto)
    leitor.close()
    leitor.fechar_bloco()
    return leitor.blocos


# ----- escrever: blocos -> destino -----

def gravar_html(blocos, destino, origem):
    from html import escape

    titulo = os.path.splitext(os.path.basename(origem))[0]
    saida = [
        "<!DOCTYPE html>",
        "<html>",
        "<head>",
        '<meta charset="utf-8">',
        f"<title>{escape(titulo)}</title>",
        "<style>",
        "body { font-family: system-ui, sans-serif; max-width: 800px;"
        " margin: 2rem auto; padding: 0 1rem; line-height: 1.5; }",
        "table { border-collapse: collapse; margin: 1rem 0; }",
        "td, th { border: 1px solid #999; padding: 4px 8px; text-align: left; }",
        "th { background: #eee; }",
        "</style>",
        "</head>",
        "<body>",
    ]
    em_lista = False
    for tipo, valor in blocos:
        if tipo != "li" and em_lista:
            saida.append("</ul>")
            em_lista = False

        if tipo == "li":
            if not em_lista:
                saida.append("<ul>")
                em_lista = True
            saida.append(f"  <li>{escape(valor)}</li>")
        elif tipo == "tabela":
            saida.append("<table>")
            for i, linha in enumerate(normalizar(valor)):
                celula = "th" if i == 0 else "td"
                celulas = "".join(f"<{celula}>{escape(c)}</{celula}>" for c in linha)
                saida.append(f"  <tr>{celulas}</tr>")
            saida.append("</table>")
        elif tipo.startswith("h"):
            saida.append(f"<{tipo}>{escape(valor)}</{tipo}>")
        else:
            saida.append("<p>" + escape(valor).replace("\n", "<br>\n") + "</p>")

    if em_lista:
        saida.append("</ul>")
    saida += ["</body>", "</html>"]

    with open(destino, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(saida))


def blocos_para_texto(blocos):
    saida = []
    anterior = None
    for tipo, valor in blocos:
        if anterior is not None and not (tipo == "li" and anterior == "li"):
            saida.append("")  # linha em branco entre blocos (menos entre itens de lista)
        if tipo == "li":
            saida.append("- " + valor)
        elif tipo == "tabela":
            saida.extend("\t".join(linha) for linha in valor)
        else:
            saida.append(valor)
        anterior = tipo
    return "\n".join(saida)


def blocos_para_docx(blocos, destino):
    from docx import Document

    documento = Document()
    for tipo, valor in blocos:
        if tipo == "li":
            documento.add_paragraph(valor, style="List Bullet")
        elif tipo == "tabela":
            linhas = normalizar(valor)
            if linhas:
                tabela = documento.add_table(rows=len(linhas), cols=len(linhas[0]))
                tabela.style = "Table Grid"
                for i, linha in enumerate(linhas):
                    for j, celula in enumerate(linha):
                        tabela.cell(i, j).text = celula
        elif tipo.startswith("h"):
            documento.add_heading(valor, level=int(tipo[1]))
        else:
            documento.add_paragraph(valor)
    documento.save(destino)


def blocos_para_pdf(blocos, destino):
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.platypus import Paragraph, Spacer
    from xml.sax.saxutils import escape

    estilos = getSampleStyleSheet()
    estilo_item = ParagraphStyle("item", parent=estilos["BodyText"],
                                 leftIndent=18, bulletIndent=6)
    elementos = []
    for tipo, valor in blocos:
        if tipo == "li":
            elementos.append(Paragraph(escape(valor), estilo_item, bulletText="•"))
        elif tipo == "tabela":
            if valor:
                elementos.append(tabela_pdf(valor))
                elementos.append(Spacer(1, 8))
        elif tipo.startswith("h"):
            nivel = min(int(tipo[1]), 3)
            elementos.append(paragrafo_pdf(valor, estilos[f"Heading{nivel}"]))
        else:
            elementos.append(paragrafo_pdf(valor, estilos["BodyText"]))
    gerar_pdf(destino, elementos)


def csv_de_blocos(blocos, nome_do_formato):
    """Só tabelas e listas entram no CSV. Sem nenhuma das duas, descarta."""
    linhas = []
    for tipo, valor in blocos:
        if tipo == "tabela" and any(c for linha in valor for c in linha):
            if linhas and linhas[-1]:
                linhas.append([])  # linha em branco entre blocos
            linhas.extend(valor)
            linhas.append([])
        elif tipo == "li":
            linhas.append([valor])

    linhas = sem_linhas_vazias_no_fim(linhas)
    if not linhas:
        raise ConversaoDescartada(f"o {nome_do_formato} não tem tabelas nem listas.")
    return linhas


# ---------- As conversões ----------
# Cada função LÊ a origem e ESCREVE no destino. Nunca mexe na origem.

# --- vindo de PDF ---

def pdf_para_txt(origem, destino):
    with open(destino, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n\n".join(texto_das_paginas(origem)))


def pdf_para_docx(origem, destino):
    try:
        from pdf2docx import Converter
    except ImportError:
        # Plano B: sem a biblioteca, copia só o texto (perde o layout)
        print("pdf2docx não encontrado, convertendo só o texto.")
        from docx import Document

        documento = Document()
        for pagina in texto_das_paginas(origem):
            for linha in pagina.splitlines():
                documento.add_paragraph(linha)
        documento.save(destino)
        return

    conversor = Converter(origem)
    try:
        conversor.convert(destino)
    finally:
        conversor.close()  # sempre fecha o PDF, mesmo se der erro


def pdf_para_csv(origem, destino):
    linhas = []
    celulas_das_tabelas = set()

    for tabela in tabelas_do_pdf(origem):
        if not tabela_valida(tabela):
            continue
        if linhas:
            linhas.append([])  # linha em branco entre blocos
        linhas.extend(tabela)
        celulas_das_tabelas.update(c for linha in tabela for c in linha)

    texto = "\n".join(texto_das_paginas(origem)).splitlines()
    # um item que já está dentro de uma tabela não entra de novo como lista
    itens = [i for i in itens_de_lista(texto) if i not in celulas_das_tabelas]
    if itens:
        if linhas:
            linhas.append([])
        linhas.extend([item] for item in itens)

    if not linhas:
        raise ConversaoDescartada("o PDF não tem tabelas nem listas.")
    gravar_csv(linhas, destino)


# --- vindo de DOCX ---

def docx_para_txt(origem, destino):
    from docx import Document
    from docx.table import Table

    documento = Document(origem)
    saida = []
    for bloco in blocos_do_docx(documento):
        if isinstance(bloco, Table):
            for linha in linhas_da_tabela(bloco):
                saida.append("\t".join(linha))
        else:
            saida.append(bloco.text)
    with open(destino, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n".join(saida))


def docx_para_pdf(origem, destino):
    # Melhor qualidade: usa o próprio Word (precisa do Word instalado)
    try:
        import pythoncom
        from docx2pdf import convert

        pythoncom.CoInitialize()  # necessário porque rodamos em outra thread
        try:
            convert(origem, destino)
            return
        finally:
            pythoncom.CoUninitialize()
    except Exception as erro:
        print(f"Não deu para usar o Word ({erro}). Plano B: PDF só com o texto.")

    # Plano B: refaz o documento em PDF simples (perde fontes, imagens e layout)
    from docx import Document
    from docx.table import Table
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Spacer

    estilo = getSampleStyleSheet()["BodyText"]
    elementos = []
    for bloco in blocos_do_docx(Document(origem)):
        if isinstance(bloco, Table):
            linhas = linhas_da_tabela(bloco)
            if linhas:
                elementos.append(tabela_pdf(linhas))
                elementos.append(Spacer(1, 8))
        else:
            elementos.append(paragrafo_pdf(bloco.text, estilo))
    gerar_pdf(destino, elementos or [paragrafo_pdf("(documento vazio)", estilo)])


def docx_para_csv(origem, destino):
    gravar_csv(csv_de_blocos(docx_para_blocos(origem), "DOCX"), destino)


# --- vindo de TXT ---

def txt_para_docx(origem, destino):
    from docx import Document

    documento = Document()
    for linha in ler_texto(origem).splitlines():
        documento.add_paragraph(linha)
    documento.save(destino)


def txt_para_pdf(origem, destino):
    from reportlab.lib.styles import getSampleStyleSheet

    estilo = getSampleStyleSheet()["BodyText"]
    elementos = [paragrafo_pdf(l, estilo) for l in ler_texto(origem).splitlines()]
    gerar_pdf(destino, elementos or [paragrafo_pdf("(arquivo vazio)", estilo)])


def txt_para_csv(origem, destino):
    texto = ler_texto(origem)
    linhas = separar_colunas(texto)  # tabela em colunas?
    if not linhas:
        linhas = [[item] for item in itens_de_lista(texto.splitlines())]  # ou lista?
    if not linhas:
        raise ConversaoDescartada("o TXT não tem tabela (colunas) nem lista.")
    gravar_csv(linhas, destino)


# --- vindo de CSV ---

def csv_para_txt(origem, destino):
    with open(destino, "w", encoding="utf-8") as arquivo:
        for linha in ler_csv(origem):
            arquivo.write("\t".join(linha) + "\n")


def csv_para_docx(origem, destino):
    from docx import Document

    linhas = normalizar(ler_csv(origem))
    documento = Document()
    if linhas:
        tabela = documento.add_table(rows=len(linhas), cols=len(linhas[0]))
        tabela.style = "Table Grid"
        for i, linha in enumerate(linhas):
            for j, valor in enumerate(linha):
                tabela.cell(i, j).text = valor
    documento.save(destino)


def csv_para_pdf(origem, destino):
    from reportlab.lib.styles import getSampleStyleSheet

    linhas = ler_csv(origem)
    estilo = getSampleStyleSheet()["BodyText"]
    elementos = [tabela_pdf(linhas)] if linhas else [paragrafo_pdf("(CSV vazio)", estilo)]
    gerar_pdf(destino, elementos)


# --- indo para imagem (PNG / JPEG) ---
# Caminho: origem -> PDF temporário -> imagem das páginas, uma embaixo da outra.

ZOOM_DA_IMAGEM = 2          # 2 = 144 dpi: nítido sem ficar gigante
MAXIMO_DE_PAGINAS = 10      # páginas além deste limite não entram na imagem
ESPACO_ENTRE_PAGINAS = 12   # pixels de separação entre as páginas


def renderizar_pdf(origem):
    """Desenha cada página do PDF como imagem. Devolve uma lista de imagens (Pillow)."""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf  # nome antigo do mesmo pacote
    from PIL import Image

    paginas = []
    with pymupdf.open(origem) as pdf:
        total = len(pdf)
        for numero in range(min(total, MAXIMO_DE_PAGINAS)):
            pixmap = pdf[numero].get_pixmap(
                matrix=pymupdf.Matrix(ZOOM_DA_IMAGEM, ZOOM_DA_IMAGEM), alpha=False)
            paginas.append(Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples))

    if total > MAXIMO_DE_PAGINAS:
        print(f"O documento tem {total} páginas: só as {MAXIMO_DE_PAGINAS} primeiras entraram na imagem.")
    if not paginas:
        raise ConversaoDescartada("o documento não tem páginas.")
    return paginas


def empilhar_paginas(paginas):
    """Junta as páginas numa imagem só, uma embaixo da outra."""
    from PIL import Image

    if len(paginas) == 1:
        return paginas[0]
    largura = max(p.width for p in paginas)
    altura = sum(p.height for p in paginas) + ESPACO_ENTRE_PAGINAS * (len(paginas) - 1)
    folha = Image.new("RGB", (largura, altura), (190, 190, 190))  # cinza entre as páginas
    y = 0
    for pagina in paginas:
        folha.paste(pagina, (0, y))
        y += pagina.height + ESPACO_ENTRE_PAGINAS
    return folha


COMPRESSAO_PNG = 3  # 1 = mais rápido e maior; 9 = mais lento e menor


def gravar_imagem(imagem, destino, formato, ao_pronta=None):
    """Grava a imagem no arquivo.

    ao_pronta(imagem, destino), se existir, é chamada ANTES de gravar: assim
    quem pediu a conversão (o editor) já pode mostrar a imagem enquanto o
    arquivo ainda está sendo escrito no disco.
    """
    if ao_pronta is not None:
        ao_pronta(imagem, destino)
    if formato == "jpeg":
        imagem.convert("RGB").save(destino, "JPEG", quality=92)
    else:
        imagem.save(destino, "PNG", compress_level=COMPRESSAO_PNG)


def pdf_para_imagem(origem, destino, formato, ao_pronta=None):
    gravar_imagem(empilhar_paginas(renderizar_pdf(origem)), destino, formato, ao_pronta)


def via_pdf(para_pdf, origem, destino, formato, ao_pronta=None):
    """Converte primeiro para um PDF temporário (apagado no fim) e desse PDF para imagem."""
    import tempfile

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        pdf_temporario = os.path.join(pasta, "temporario.pdf")
        para_pdf(origem, pdf_temporario)
        pdf_para_imagem(pdf_temporario, destino, formato, ao_pronta)


def pdf_para_png(origem, destino, ao_pronta=None):
    pdf_para_imagem(origem, destino, "png", ao_pronta)


def pdf_para_jpeg(origem, destino, ao_pronta=None):
    pdf_para_imagem(origem, destino, "jpeg", ao_pronta)


def docx_para_png(origem, destino, ao_pronta=None):
    via_pdf(docx_para_pdf, origem, destino, "png", ao_pronta)


def docx_para_jpeg(origem, destino, ao_pronta=None):
    via_pdf(docx_para_pdf, origem, destino, "jpeg", ao_pronta)


def txt_para_png(origem, destino, ao_pronta=None):
    via_pdf(txt_para_pdf, origem, destino, "png", ao_pronta)


def txt_para_jpeg(origem, destino, ao_pronta=None):
    via_pdf(txt_para_pdf, origem, destino, "jpeg", ao_pronta)


# --- indo para HTML ---

def txt_para_html(origem, destino):
    gravar_html(txt_para_blocos(ler_texto(origem)), destino, origem)


def docx_para_html(origem, destino):
    gravar_html(docx_para_blocos(origem), destino, origem)


def csv_para_html(origem, destino):
    gravar_html(csv_para_blocos(origem), destino, origem)


def pdf_para_html(origem, destino):
    gravar_html(pdf_para_blocos(origem), destino, origem)


# --- vindo de HTML ---

def blocos_do_html(origem):
    blocos = html_para_blocos(ler_texto(origem))
    if not blocos:
        raise ConversaoDescartada("o HTML não tem texto, listas nem tabelas.")
    return blocos


def html_para_txt(origem, destino):
    with open(destino, "w", encoding="utf-8") as arquivo:
        arquivo.write(blocos_para_texto(blocos_do_html(origem)))


def html_para_docx(origem, destino):
    blocos_para_docx(blocos_do_html(origem), destino)


def html_para_pdf(origem, destino):
    blocos_para_pdf(blocos_do_html(origem), destino)


def html_para_csv(origem, destino):
    gravar_csv(csv_de_blocos(blocos_do_html(origem), "HTML"), destino)


# (formato de origem, formato de destino) -> função que converte.
# É esta tabela que decide quais opções aparecem no balão para cada formato.
CONVERSORES = {
    ("pdf", "txt"): pdf_para_txt,
    ("pdf", "docx"): pdf_para_docx,
    ("pdf", "csv"): pdf_para_csv,
    ("pdf", "html"): pdf_para_html,
    ("pdf", "png"): pdf_para_png,
    ("pdf", "jpeg"): pdf_para_jpeg,

    ("docx", "txt"): docx_para_txt,
    ("docx", "pdf"): docx_para_pdf,
    ("docx", "csv"): docx_para_csv,
    ("docx", "html"): docx_para_html,
    ("docx", "png"): docx_para_png,
    ("docx", "jpeg"): docx_para_jpeg,

    ("txt", "docx"): txt_para_docx,
    ("txt", "pdf"): txt_para_pdf,
    ("txt", "csv"): txt_para_csv,
    ("txt", "html"): txt_para_html,
    ("txt", "png"): txt_para_png,
    ("txt", "jpeg"): txt_para_jpeg,

    ("csv", "txt"): csv_para_txt,
    ("csv", "docx"): csv_para_docx,
    ("csv", "pdf"): csv_para_pdf,
    ("csv", "html"): csv_para_html,

    ("html", "txt"): html_para_txt,
    ("html", "docx"): html_para_docx,
    ("html", "pdf"): html_para_pdf,
    ("html", "csv"): html_para_csv,
}


# ---------- Pré-carregar bibliotecas ----------

def pre_carregar():
    """Importa de antemão as bibliotecas pesadas.

    Rode numa thread logo ao iniciar: assim a primeira conversão não precisa
    esperar o Python carregar tudo. Se alguma biblioteca não existir, ignora.
    """
    import importlib

    for modulo in ("PIL.Image", "PIL.ImageTk", "pypdf", "docx", "reportlab.platypus",
                   "pymupdf", "pdf2docx", "docx2pdf"):
        try:
            importlib.import_module(modulo)
        except Exception:
            pass


# ---------- Criar a cópia ----------

def caminho_da_copia(caminho_original, formato):
    """Cria um nome novo que ainda não existe, para nunca sobrescrever nada."""
    pasta = os.path.dirname(caminho_original)
    nome_base = os.path.splitext(os.path.basename(caminho_original))[0]

    novo = os.path.join(pasta, f"{nome_base} (convertido).{formato}")
    numero = 2
    while os.path.exists(novo):
        novo = os.path.join(pasta, f"{nome_base} (convertido {numero}).{formato}")
        numero += 1
    return novo


def explicar_erro(erro):
    """Traduz um erro do Python para um motivo que dá para entender."""
    import errno

    nome_do_erro = type(erro).__name__
    if isinstance(erro, PermissionError):
        return ("O arquivo está aberto em outro programa, ou o Windows não deixou "
                "acessá-lo. Feche o arquivo e tente de novo.")
    if isinstance(erro, FileNotFoundError):
        return "O arquivo não foi encontrado. Ele foi movido ou apagado?"
    if isinstance(erro, MemoryError):
        return "Faltou memória para converter este arquivo (ele é muito grande)."
    if isinstance(erro, OSError) and erro.errno == errno.ENOSPC:
        return "Não há espaço livre no disco."
    if nome_do_erro == "FileNotDecryptedError":
        return "O PDF está protegido por senha."
    if nome_do_erro in ("PdfReadError", "PdfStreamError", "PackageNotFoundError",
                        "FileDataError", "EmptyFileError"):
        return "O arquivo parece estar danificado ou não é um documento válido."
    return f"Erro inesperado ({nome_do_erro}): {erro}"


def converter(caminho, formato_destino, ao_pronta=None, ao_problema=None):
    """Converte e devolve o caminho da cópia criada (ou None se não deu).

    ao_pronta(imagem, destino): só para PNG/JPEG. Chamada assim que a imagem
        existe na memória, antes de gravar o arquivo.
    ao_problema(texto, grave): chamada quando algo dá errado, com o motivo.
        grave=True é erro; grave=False é só um aviso (ex.: nada para converter).
        Se não for passada, o motivo só é impresso.
    """
    nome = os.path.basename(caminho)
    destino_em_maiusculas = formato_destino.upper()

    def avisar(texto, grave=True):
        print(texto)
        if ao_problema is not None:
            ao_problema(texto, grave)

    origem = formato_do_arquivo(caminho)
    funcao = CONVERSORES.get((origem, formato_destino))
    if funcao is None:
        avisar(f"Não existe conversão de {origem.upper() or 'este formato'} "
               f"para {destino_em_maiusculas}.")
        return None

    destino = caminho_da_copia(caminho, formato_destino)
    try:
        if ao_pronta is not None and formato_destino in FORMATOS_DE_IMAGEM:
            funcao(caminho, destino, ao_pronta=ao_pronta)
        else:
            funcao(caminho, destino)
    except ConversaoDescartada as motivo:
        _apagar_se_existir(destino)
        texto_do_motivo = str(motivo)
        texto_do_motivo = texto_do_motivo[:1].upper() + texto_do_motivo[1:]
        avisar(f"Nada foi criado ao converter '{nome}' para {destino_em_maiusculas}.\n\n"
               f"{texto_do_motivo}", grave=False)
        return None
    except ImportError as erro:
        _apagar_se_existir(destino)
        pacote = PACOTES.get(erro.name, erro.name)
        if getattr(sys, "frozen", False):  # dentro do .exe não existe "pip install"
            avisar(f"Esta versão do programa não trouxe um componente necessário ('{pacote}') "
                   f"para converter '{nome}' para {destino_em_maiusculas}.\n\n"
                   "Avise quem lhe passou o programa e envie o resultado de: "
                   "ConversorDeDocumentos.exe --verificar")
        else:
            avisar(f"Falta instalar uma biblioteca para converter '{nome}' "
                   f"para {destino_em_maiusculas}.\n\n"
                   f"No Prompt de Comando, rode:\npip install {pacote}\n\n"
                   "Depois, feche o programa (ícone perto do relógio > Sair) e abra de novo.")
        return None
    except Exception as erro:
        _apagar_se_existir(destino)  # apaga só a cópia incompleta, nunca o original
        avisar(f"Não foi possível converter '{nome}' para {destino_em_maiusculas}.\n\n"
               f"Motivo: {explicar_erro(erro)}")
        return None

    print(f"Cópia criada: {destino}")
    return destino


def _apagar_se_existir(caminho):
    if os.path.exists(caminho):
        try:
            os.remove(caminho)
        except OSError:
            pass


# ---------- Teste pelo terminal ----------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print('Uso: python conversores.py "caminho\\do\\arquivo"')
        sys.exit()

    arquivo_teste = sys.argv[1]
    for formato in opcoes_de_conversao(arquivo_teste):
        converter(arquivo_teste, formato)
