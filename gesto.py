import multiprocessing
import sys

import sistema_windows as sistema  # a parte que conversa com o Windows

multiprocessing.freeze_support()  # exigido por programas empacotados em .exe (não faz nada fora deles)

# Esta parte vem ANTES dos outros imports de propósito:
# 1) sem terminal, passa a guardar tudo (inclusive avisos) no arquivo de log
# 2) trata --instalar e --remover sem carregar o resto
# 3) se o programa já está rodando, avisa e sai logo
sistema.configurar_log()
if "--instalar" in sys.argv:
    sistema.instalar()
    sys.exit()
if "--remover" in sys.argv:
    sistema.remover()
    sys.exit()
if "--verificar" in sys.argv:  # confere se cada peça do programa funciona neste computador
    import verificar
    verificar.executar()
    sys.exit()
if "--aguardar" in sys.argv:  # usado pelo "Reiniciar": espera a cópia antiga fechar
    sistema.aguardar_instancia_anterior()
if not sistema.registrar_instancia():
    sistema.mostrar_mensagem("O conversor já está em execução.\n"
                             "Procure o ícone perto do relógio da barra de tarefas.")
    sys.exit()

import os
import queue
import threading
import time
import tkinter as tk
import traceback
from ctypes import windll
from tkinter import messagebox

from pynput import mouse, keyboard
from pywinauto import Desktop

import roleta  # o desenho e a conta da roleta
from conversores import (FORMATOS, FORMATOS_DE_IMAGEM, converter, explicar_erro,
                         formato_do_arquivo, opcoes_de_conversao, pre_carregar)  # o "back"
from imagem_editavel import ImagemEditavel, SalvamentoInicial
from janela_editor import abrir_editor_carregando, ha_edicao_pendente  # o editor de imagem

os.chdir(sistema.PASTA_DO_PROGRAMA)  # iniciado pelo Windows, a pasta atual seria outra

# Faz o tkinter e o pynput usarem as mesmas coordenadas
try:
    windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    pass

TEMPO_SEGURANDO = 0.6  # segundos
# A pasta da Área de Trabalho é descoberta sozinha (o Windows sabe onde ela está,
# mesmo no OneDrive). Só preencha isto se a detecção falhar. Exemplo:
#     PASTA_DESKTOP_MANUAL = r"C:\Users\SeuNome\Desktop"
PASTA_DESKTOP_MANUAL = None

TEXTO_DE_BOAS_VINDAS = (
    "Bem-vindo ao Conversor de documentos!\n\n"
    "Como usar: segure a tecla Shift, clique num arquivo da Área de Trabalho e mantenha o "
    "botão apertado por meio segundo. Uma roleta aparece em volta do mouse: empurre o mouse "
    "na direção do formato desejado e solte. Soltar no centro cancela.\n\n"
    "O programa fica no ícone perto do relógio (botão direito para sair). Ele só observa a "
    "tecla Shift e a posição do mouse: não grava o que você digita nem envia nada pela "
    "internet.\n\n"
    "Quer que ele abra junto com o Windows?")

# Roleta: "auto" usa a transparência suave do Windows (com plano B automático);
# "tk" força o plano B (bordas mais duras, sem translucidez). Se a roleta não
# aparecer, ou aparecer estranha na sua máquina, troque para "tk" e reinicie.
ROLETA_MODO = "auto"

shift_apertado = False
botao_apertado = False
timer = None
ultima_posicao = (0, 0)   # onde o mouse está (atualizada pelo vigia do mouse)
ultimo_aviso_da_pasta = 0.0  # quando avisamos pela última vez que a pasta não existe
fila = queue.Queue()      # ponte entre os vigias/threads e o tkinter


# ---------- Avisos de problema ----------

def avisar_problema(texto, grave=True):
    """Mostra o motivo de um problema numa caixa do Windows.

    Roda numa thread à parte: a caixa espera ser fechada e não pode travar o programa.
    """
    tipo = "erro" if grave else "aviso"
    threading.Thread(target=sistema.mostrar_mensagem, args=(texto, tipo), daemon=True).start()


# ---------- Descobrir o arquivo ----------

def pastas_para_procurar():
    """As pastas onde os arquivos do Desktop estão. Avisa (sem repetir à toa) se a do usuário sumiu."""
    global ultimo_aviso_da_pasta
    if PASTA_DESKTOP_MANUAL:
        tentadas = [PASTA_DESKTOP_MANUAL]
        existentes = [PASTA_DESKTOP_MANUAL] if os.path.isdir(PASTA_DESKTOP_MANUAL) else []
    else:
        existentes, tentadas = sistema.pastas_da_area_de_trabalho()

    if tentadas and tentadas[0] not in existentes and time.time() - ultimo_aviso_da_pasta > 30:
        ultimo_aviso_da_pasta = time.time()
        print(f"Pasta da Área de Trabalho não encontrada: {tentadas[0]}")
        avisar_problema(
            f"Não encontrei a pasta da Área de Trabalho:\n{tentadas[0]}\n\n"
            "Se você usa o OneDrive, confira se ele está aberto e sincronizado "
            "(ícone da nuvem perto do relógio) e tente de novo.\n\n"
            "Se a sua Área de Trabalho fica em outro lugar, escreva o caminho dela em "
            "PASTA_DESKTOP_MANUAL, no começo do arquivo gesto.py.")
    return existentes


def arquivo_sob_cursor(x, y):
    try:
        elemento = Desktop(backend="uia").from_point(x, y)
        nome = elemento.window_text()
        tipo = elemento.element_info.control_type
    except Exception as erro:
        print("Não consegui ler o elemento:", erro)
        return None

    if tipo != "ListItem":
        return None

    exatos = []         # nome idêntico (extensões visíveis no Windows)
    sem_extensao = []   # nome igual só até a extensão (extensões escondidas)
    for pasta in pastas_para_procurar():
        try:
            nomes = os.listdir(pasta)
        except OSError as erro:
            print(f"Não consegui listar '{pasta}': {erro}")
            continue
        for arquivo in nomes:
            caminho = os.path.join(pasta, arquivo)
            if nome == arquivo:
                exatos.append(caminho)
            elif nome == os.path.splitext(arquivo)[0]:
                sem_extensao.append(caminho)

    candidatos = exatos or sem_extensao
    if len(candidatos) == 1:
        return candidatos[0]
    if len(candidatos) > 1:
        nomes_dos_candidatos = [os.path.basename(c) for c in candidatos[:4]]
        print(f"Vários arquivos com o nome '{nome}': {nomes_dos_candidatos}")
        avisar_problema(
            f"Há mais de um arquivo chamado '{nome}' no Desktop "
            f"({', '.join(nomes_dos_candidatos)}) e o Windows está escondendo as extensões, "
            "então não sei qual deles você escolheu.\n\n"
            "Para resolver: no Explorador de Arquivos, clique em Exibir > Mostrar > "
            "Extensões de nomes de arquivos.", grave=False)
    return None


# ---------- Teclado e mouse ----------

def ao_apertar_tecla(tecla):
    global shift_apertado
    if tecla in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
        shift_apertado = True


def ao_soltar_tecla(tecla):
    global shift_apertado
    if tecla in (keyboard.Key.shift, keyboard.Key.shift_l, keyboard.Key.shift_r):
        shift_apertado = False


def gesto_detectado(x, y):
    try:
        caminho = arquivo_sob_cursor(x, y)
        # só abre se o botão ainda estiver apertado e o formato tiver conversões
        if caminho and botao_apertado and opcoes_de_conversao(caminho):
            fila.put(("mostrar", x, y, caminho))
    except Exception as erro:
        # Esta função roda numa thread solta: sem este aviso, o erro só iria para o registro
        traceback.print_exc()
        avisar_problema("Aconteceu um erro ao identificar o arquivo sob o cursor.\n\n"
                        f"Motivo: {explicar_erro(erro)}\n\n"
                        f"Os detalhes estão em: {sistema.ARQUIVO_DE_LOG}")


def ao_mover_mouse(x, y):
    # Só guarda a posição (é chamada centenas de vezes por segundo).
    # A roleta consulta este valor para saber qual fatia está sob o cursor.
    global ultima_posicao
    ultima_posicao = (x, y)


def ao_clicar(x, y, botao, apertou):
    global timer, botao_apertado
    if botao != mouse.Button.left:
        return

    if apertou:
        botao_apertado = True
        if shift_apertado:
            timer = threading.Timer(TEMPO_SEGURANDO, gesto_detectado, args=(x, y))
            timer.start()
    else:
        botao_apertado = False
        if timer:
            timer.cancel()
        fila.put(("soltar", x, y))


# ---------- Converter ----------

def converter_e_abrir(caminho, formato, janela=None):
    """Roda na thread de trabalho.

    Para PNG/JPEG, 'janela' é o editor que já está aberto escrito "Convertendo...":
    assim que a imagem existe na memória ela é entregue a ele, e o arquivo é
    gravado em segundo plano.
    """
    salvamento = SalvamentoInicial()
    entregue = False

    def ao_pronta(imagem, destino):
        nonlocal entregue
        entregue = True
        # A janela só pode ser mexida pela thread principal: manda pela fila.
        # A cópia é porque esta thread ainda vai gravar a imagem original.
        fila.put(("imagem_pronta", janela, imagem.copy(), destino, salvamento))

    destino = None
    try:
        destino = converter(caminho, formato,
                            ao_pronta=ao_pronta if janela is not None else None,
                            ao_problema=avisar_problema)
    finally:
        salvamento.terminar(destino is not None)
        if janela is not None and not entregue:
            fila.put(("cancelar_editor", janela))  # não deu: fecha a janela "Convertendo..."


def escolher(raiz, caminho, formato):
    nome = os.path.basename(caminho)
    print(f"Convertendo '{nome}' para {formato.upper()}...")
    fechar_roleta()
    # O editor abre NA HORA, enquanto a conversão acontece em outra thread
    janela = abrir_editor_carregando(raiz, nome) if formato in FORMATOS_DE_IMAGEM else None
    threading.Thread(target=converter_e_abrir, args=(caminho, formato, janela),
                     daemon=True).start()


# ---------- Roleta (interface) ----------

roleta_janela = None       # a janela flutuante com o anel
roleta_imagens = None      # os desenhos do anel (um para cada estado)
roleta_caminho = None      # o arquivo que está sendo convertido
roleta_formatos = ()       # os destinos, na ordem das fatias
roleta_centro = (0, 0)     # onde está o centro do anel na tela
roleta_origem = (0, 0)     # onde o mouse estava quando a roleta abriu
roleta_estado = None       # o que está sob o mouse: None, "centro" ou o número da fatia
numero_da_roleta = 0       # identifica cada roleta (para o laço do destaque saber a hora de parar)


def fechar_roleta():
    global roleta_janela, roleta_estado
    janela, roleta_janela = roleta_janela, None
    roleta_estado = None
    if janela is not None:
        try:
            janela.fechar()
        except Exception:
            pass


def limitar(valor, minimo, maximo):
    if minimo > maximo:  # a área é menor que o anel: centraliza
        return (minimo + maximo) // 2
    return min(max(valor, minimo), maximo)


def limites_da_tela(raiz, x, y):
    """Área útil do monitor onde está o cursor (com vários monitores, só o dele)."""
    try:
        return sistema.area_do_monitor(x, y)
    except Exception:
        return 0, 0, raiz.winfo_screenwidth(), raiz.winfo_screenheight()


def mostrar_roleta(raiz, x, y, caminho):
    global roleta_janela, roleta_imagens, roleta_caminho, roleta_formatos
    global roleta_centro, roleta_origem, roleta_estado, numero_da_roleta, ultima_posicao
    fechar_roleta()
    formatos = tuple(opcoes_de_conversao(caminho))
    if not formatos:
        return
    print(f"Roleta aberta para: {os.path.basename(caminho)}")

    # Os desenhos ficam guardados: depois da 1ª vez, abrir é instantâneo
    imagens = roleta.obter_imagens(formatos, formato_do_arquivo(caminho).upper(),
                                   sistema.escala_da_tela())
    m = imagens.medidas

    # O centro do anel acompanha o cursor, mas o anel inteiro precisa caber no monitor
    area = limites_da_tela(raiz, x, y)
    centro_x = limitar(x, area[0] + m.metade, area[2] - m.metade)
    centro_y = limitar(y, area[1] + m.metade, area[3] - m.metade)

    roleta_janela = sistema.JanelaFlutuante(raiz, imagens.estados[None],
                                            centro_x - m.metade, centro_y - m.metade,
                                            modo=ROLETA_MODO)
    roleta_imagens, roleta_caminho, roleta_formatos = imagens, caminho, formatos
    roleta_centro, roleta_origem, roleta_estado = (centro_x, centro_y), (x, y), None
    ultima_posicao = (x, y)
    numero_da_roleta += 1
    numero = numero_da_roleta
    raiz.after(20, atualizar_destaque, raiz, numero)
    raiz.after(10000, lambda: fechar_roleta() if numero == numero_da_roleta else None)


def estado_do_mouse(ponto):
    return roleta.estado_na_roleta(roleta_imagens.medidas, len(roleta_formatos),
                                   roleta_centro, roleta_origem, ponto)


def atualizar_destaque(raiz, numero):
    """Acende a fatia sob o mouse. Roda a cada 20 ms enquanto a roleta está aberta.

    Por que não usar o "passar o mouse" normal do Tk? Porque o clique começou no
    Desktop: o Windows entrega todo o movimento ao programa onde o clique
    começou, e a roleta nunca "vê" o cursor. Então perguntamos ao vigia do
    mouse onde ele está e calculamos a fatia pelo ângulo.
    """
    global roleta_estado
    if roleta_janela is None or numero != numero_da_roleta:
        return  # a roleta fechou (ou foi trocada por outra): este laço termina

    estado = estado_do_mouse(ultima_posicao)
    if estado != roleta_estado:
        roleta_estado = estado  # antes de pintar: se pintar falhar, não tenta de novo a cada 20 ms
        try:
            roleta_janela.mostrar(roleta_imagens.estados[estado])
        except Exception:
            traceback.print_exc()
    raiz.after(20, atualizar_destaque, raiz, numero)


def soltou_o_mouse(raiz, x, y):
    if roleta_janela is None:
        return
    estado = estado_do_mouse((x, y))  # a mesma regra do destaque: o que está aceso é o que vale
    caminho, formatos = roleta_caminho, roleta_formatos
    fechar_roleta()
    if isinstance(estado, int):  # uma fatia (None = nada; "centro" = cancelar)
        escolher(raiz, caminho, formatos[estado])


# ---------- Fila de pedidos (thread principal) ----------

def tratar_pedido(raiz, pedido):
    tipo = pedido[0]
    if tipo == "mostrar":
        _, x, y, caminho = pedido
        mostrar_roleta(raiz, x, y, caminho)
    elif tipo == "soltar":
        _, x, y = pedido
        soltou_o_mouse(raiz, x, y)
    elif tipo == "imagem_pronta":
        _, janela, imagem, destino, salvamento = pedido
        janela.carregar(ImagemEditavel(destino, imagem=imagem, salvamento_inicial=salvamento))
    elif tipo == "cancelar_editor":
        pedido[1].cancelar()
    elif tipo == "sair":
        pedir_para_sair(raiz)
    elif tipo == "reiniciar":
        pedir_para_sair(raiz, reiniciar=True)


def pedir_para_sair(raiz, reiniciar=False):
    if ha_edicao_pendente() and not messagebox.askyesno(
            "Sair", "Há imagens com alterações não salvas.\nSair mesmo assim?"):
        return
    if reiniciar:
        sistema.iniciar_em_segundo_plano(["--aguardar"])  # a nova cópia espera esta fechar
    raiz.quit()  # faz o mainloop terminar; o resto acontece em finalizar()


def verificar_fila(raiz):
    try:
        while True:
            pedido = fila.get_nowait()
            try:
                tratar_pedido(raiz, pedido)
            except Exception:
                # Um erro num pedido não pode matar o programa: mostra e segue
                traceback.print_exc()
    except queue.Empty:
        pass
    raiz.after(100, verificar_fila, raiz)


# ---------- Início e fim ----------

ouvinte_teclado = keyboard.Listener(on_press=ao_apertar_tecla, on_release=ao_soltar_tecla)
ouvinte_mouse = mouse.Listener(on_click=ao_clicar, on_move=ao_mover_mouse)
ouvinte_teclado.start()
ouvinte_mouse.start()

raiz = tk.Tk()
raiz.withdraw()
raiz.after(100, verificar_fila, raiz)

# Ícone perto do relógio: é por ele que se encerra (ou reinicia) o programa
icone = sistema.criar_bandeja(ao_sair=lambda: fila.put(("sair",)),
                              ao_reiniciar=lambda: fila.put(("reiniciar",)))
if icone is None and not sistema.rodando_no_terminal():
    # Sem terminal e sem ícone não haveria como fechar o programa
    sistema.mostrar_mensagem("Falta instalar uma biblioteca.\n\nNo Prompt de Comando, rode:\n"
                             "pip install pystray", tipo="erro")
    sys.exit()

def preparar_em_segundo_plano():
    """Deixa tudo pronto antes do primeiro uso: bibliotecas pesadas e desenhos da roleta."""
    pre_carregar()
    escala = sistema.escala_da_tela()
    for formato in FORMATOS:
        opcoes = tuple(opcoes_de_conversao("x." + formato))
        if opcoes:
            roleta.obter_imagens(opcoes, formato.upper(), escala)


threading.Thread(target=preparar_em_segundo_plano, daemon=True).start()


def boas_vindas():
    """Na primeira vez que o .exe abre num computador: explica o uso e pergunta sobre o início automático."""
    if not sistema.executando_como_exe() or not sistema.primeira_execucao():
        return
    if sistema.perguntar_sim_ou_nao(TEXTO_DE_BOAS_VINDAS):
        try:
            sistema.ativar_inicio_automatico()
        except Exception as erro:
            print("Não consegui ligar o início automático:", erro)


threading.Thread(target=boas_vindas, daemon=True).start()  # a caixa espera resposta: não pode travar


def finalizar():
    """Desliga tudo com calma e garante que o processo termina."""
    print("Encerrando o programa...")
    for ouvinte in (ouvinte_mouse, ouvinte_teclado):
        try:
            ouvinte.stop()
        except Exception:
            pass
    if icone is not None:
        try:
            icone.stop()
        except Exception:
            pass
    try:
        raiz.destroy()
    except Exception:
        pass
    for saida in (sys.stdout, sys.stderr):
        try:
            saida.flush()
        except Exception:
            pass
    os._exit(0)  # termina de vez, mesmo que sobre alguma thread


if sistema.rodando_no_terminal():
    print("Programa rodando. Aperte Ctrl + C para encerrar." if icone is None else
          "Programa rodando. Use o ícone perto do relógio (botão direito > Sair) ou Ctrl + C para encerrar.")
else:
    print("Programa rodando em segundo plano.")

try:
    raiz.mainloop()
except KeyboardInterrupt:
    print("Programa encerrado.")
finally:
    finalizar()
