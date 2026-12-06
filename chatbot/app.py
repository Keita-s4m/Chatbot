import os  # Biblioteca para acessar variáveis de ambiente
import re  # Expressões regulares, usadas para encontrar perguntas nos trechos dos guias
import csv  # Usado para salvar as avaliações (👍/👎) das respostas
import difflib  # Compara textos, para não sugerir uma pergunta igual à que o usuário fez
from datetime import datetime  # Data e hora das avaliações e do arquivo da conversa
import streamlit as st  # Framework para criar a interface web do chatbot
from dotenv import load_dotenv  # Função que carrega as variáveis do arquivo .env

# Motor do chatbot (RAG), que fica no arquivo rag.py
from rag import (
    iniciar_buscador,      # Banco vetorial + busca híbrida + reranker
    criar_llm,             # Modelo de linguagem (Groq)
    reescrever_pergunta,   # Completa perguntas de continuação usando o histórico
    montar_contexto,       # Junta os trechos recuperados para enviar ao LLM
    listar_fontes,         # Lista documento e página de cada trecho
    tratar_sem_resposta,   # Acrescenta os links oficiais quando não há resposta
    INSTRUCOES,            # Instruções (prompt de sistema) do assistente
)


# 0. CONFIGURAÇÃO DA PÁGINA E DO MENU (3 pontinhos)

# Precisa ser o primeiro comando do Streamlit no arquivo.
# A troca de tema da página usa o seletor de temas do próprio Streamlit, que fica
# dentro do menu de 3 pontinhos. Por isso o menu continua existindo, mas fica
# ESCONDIDO pelo CSS abaixo. Com toolbarMode = "minimal" (.streamlit/config.toml),
# o menu só é criado se houver pelo menos um item; por isso existe o "About".
st.set_page_config(
    page_title="Assistente Receita Federal, MEI e Sebrae",
    page_icon="💼",
    menu_items={"About": "Assistente sobre Receita Federal, MEI e Sebrae."},
)

# CSS que esconde o botão de 3 pontinhos e a janela do menu
st.markdown(
    """
    <style>

    [data-testid="stMainMenu"],

    div:has(> [data-testid="stMainMenuList"]) {

        display: none !important;

    }

    </style>

    """,

    unsafe_allow_html=True,

)





# 1. CONFIGURAÇÃO DA API GROQ



# Carrega as variáveis armazenadas no arquivo .env

load_dotenv()



# Procura a chave primeiro nos Secrets do Streamlit (uso em nuvem)

# e depois nas variáveis de ambiente / arquivo .env (uso local)

try:

    if "GROQ_API_KEY" in st.secrets:

        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]

except Exception:

    pass  # Sem arquivo secrets.toml: segue usando o .env



if not os.getenv("GROQ_API_KEY"):

    st.error("Configure a chave GROQ_API_KEY no arquivo .env")

    st.stop()





# 2. INTERFACE INICIAL



# Temas disponíveis: chave interna -> (texto do botão, nome do tema no Streamlit)

TEMAS = {

    "claro": ("☀️ Claro", "Light"),

    "escuro": ("🌙 Escuro", "Dark"),

}



# Na primeira execução, começa com o tema que o navegador já está usando

if "tema" not in st.session_state:

    st.session_state.tema = "escuro" if st.context.theme.type == "dark" else "claro"

    st.session_state.tema_aplicado = st.session_state.tema



# Histórico da conversa e identificador da conversa atual

# (o identificador muda no botão "Nova conversa" e deixa as chaves dos widgets únicas)

if "mensagens" not in st.session_state:

    st.session_state.mensagens = []

    st.session_state.conversa_id = 0



# Barra fixa no canto superior direito (Nova conversa, Baixar conversa e tema).

# Ela é criada aqui, mas preenchida no FINAL do arquivo (seção 8), para que o

# botão "Baixar conversa" já inclua a última resposta.

barra_superior = st.container(key="barra_superior")



# "position: fixed" deixa a barra parada no canto, mesmo quando a conversa rola.

# O Streamlit cria a classe "st-key-barra_superior" a partir do key do container.

st.markdown(

    """

    <style>

    .st-key-barra_superior {

        position: fixed;

        top: 0.75rem;

        right: 1rem;

        width: auto;

        z-index: 1000000;

    }

    </style>

    """,

    unsafe_allow_html=True,

)



st.title("Assistente Receita Federal, MEI e Sebrae")



# Quando o usuário troca o tema, um pequeno JavaScript abre o menu escondido,

# clica na opção de tema correspondente e fecha o menu.

if st.session_state.tema != st.session_state.tema_aplicado:

    tema_streamlit = TEMAS[st.session_state.tema][1]

    st.html(

        f"""

        <script>

        (function () {{

          let tentativas = 0;

          function aplicarTema() {{

            const opcao = document.querySelector('[data-testid="stMainMenuItem-theme-{tema_streamlit}"]');

            if (opcao) {{

              opcao.click();

              setTimeout(function () {{

                if (document.querySelector('[data-testid="stMainMenuList"]')) {{

                  document.querySelector('[data-testid="stMainMenuButton"]').click();

                }}

              }}, 50);

              return;

            }}

            const botaoMenu = document.querySelector('[data-testid="stMainMenuButton"]');

            if (botaoMenu && tentativas === 0) botaoMenu.click();

            if (++tentativas < 40) setTimeout(aplicarTema, 50);

          }}

          aplicarTema();

        }})();

        </script>

        """,

        unsafe_allow_javascript=True,

    )

    st.session_state.tema_aplicado = st.session_state.tema



st.write(

    "Tire dúvidas sobre MEI, Simei, Simples Nacional, Imposto de Renda Pessoa Física e Dirf. "

    "As respostas são baseadas nos guias oficiais de perguntas e respostas."

)

st.caption(

    "ℹ️ As respostas têm caráter orientativo e não substituem a consulta à Receita Federal, "

    "ao Sebrae ou a um contador."

)



# Para testar: python -m streamlit run app.py

# ctrl c para parar a execução do streamlit





# 3. EXIBIÇÃO DAS FONTES



def exibir_fontes(fontes, consulta=None):

    if fontes:

        with st.expander("Fontes consultadas"):

            # Quando a pergunta foi reescrita, mostra como a busca foi feita

            if consulta:

                st.caption(f"Busca realizada como: “{consulta}”")

            for fonte in fontes:

                st.markdown(fonte)





# 4. INICIALIZAÇÃO DO CHATBOT



# st.cache_resource: o buscador e o LLM são criados uma vez e reaproveitados

@st.cache_resource

def iniciar_rag():

    return iniciar_buscador(), criar_llm()





try:

    with st.spinner("Preparando o chatbot... Na primeira execução a base é indexada e os "

                    "modelos são baixados, o que pode levar alguns minutos."):

        buscador, llm = iniciar_rag()

except Exception as erro:

    st.error(f"Erro ao iniciar: {erro}")

    st.stop()



# Se o reranker não pôde ser carregado, avisa uma vez (o chatbot funciona sem ele)

if buscador.aviso and not st.session_state.get("aviso_mostrado"):

    st.toast(buscador.aviso, icon="ℹ️")

    st.session_state.aviso_mostrado = True





# 5. FUNÇÕES DA EXPERIÊNCIA DO USUÁRIO



# Perguntas sugeridas na tela inicial (clicar envia a pergunta)

PERGUNTAS_INICIAIS = [

    "Quem pode se formalizar como MEI?",

    "Qual o prazo para entregar a DASN-Simei?",

    "Posso ser MEI e ter carteira assinada?",

    "Quem é obrigado a declarar o Imposto de Renda?",

    "Como parcelar débitos do MEI?",

    "O MEI com débitos pode ser excluído do Simples Nacional?",

]



# Encontra perguntas numeradas dentro dos trechos dos guias, como

# "054 — Quem é obrigado a declarar?" ou "3.9. Qual o prazo...?"

PADRAO_PERGUNTA = re.compile(

    r"(?:^|\n)\s*(?:\d{3}\s*[—–-]|\d{1,2}(?:\.\d{1,2})+\.?|\d{1,2}\.)\s+"

    r"([A-ZÁÉÍÓÚÂÊÔÃÕÇ][^?\n]*(?:\n[^?\n]*){0,3}\?)"

)





def perguntas_relacionadas(documentos, pergunta, limite=3):

    """

    Sugere perguntas relacionadas usando as próprias perguntas dos guias

    que aparecem nos trechos recuperados. Assim a sugestão sempre tem

    resposta na base, e não é preciso fazer outra chamada ao LLM.

    """

    sugestoes = []

    for doc in documentos:

        for encontrada in PADRAO_PERGUNTA.findall(doc.page_content):

            texto = " ".join(encontrada.split())                       # Junta as linhas

            texto = re.split(r"\s\d{1,2}(?:\.\d{1,2})+\.\s", texto)[-1]   # Tira títulos de seção grudados

            texto = re.sub(r"(\w) -(\w)", r"\1-\2", texto)            # "ex -cônjuge" -> "ex-cônjuge"

            if not 15 <= len(texto) <= 160:

                continue

            parecida = difflib.SequenceMatcher(None, texto.lower(), pergunta.lower()).ratio() > 0.75

            repetida = any(texto.lower() == s.lower() for s in sugestoes)

            if not parecida and not repetida:

                sugestoes.append(texto)

            if len(sugestoes) == limite:

                return sugestoes

    return sugestoes





def enviar_pergunta(texto):

    """Usada pelos botões de sugestão: guarda a pergunta para ser respondida."""

    st.session_state.pergunta_pendente = texto





def nova_conversa():

    """Apaga o histórico e começa uma conversa nova."""

    st.session_state.mensagens = []

    st.session_state.conversa_id += 1





ARQUIVO_AVALIACOES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "avaliacoes.csv")





def salvar_avaliacao(indice):

    """Salva a avaliação (👍/👎) de uma resposta no arquivo avaliacoes.csv."""

    chave = f"avaliacao_{st.session_state.conversa_id}_{indice}"

    valor = st.session_state.get(chave)

    if valor is None:

        return  # O usuário desmarcou a avaliação

    resposta = st.session_state.mensagens[indice]

    pergunta = st.session_state.mensagens[indice - 1]["content"] if indice > 0 else ""

    novo_arquivo = not os.path.exists(ARQUIVO_AVALIACOES)

    with open(ARQUIVO_AVALIACOES, "a", newline="", encoding="utf-8-sig") as f:

        escritor = csv.writer(f, delimiter=";")

        if novo_arquivo:

            escritor.writerow(["data_hora", "avaliacao", "pergunta", "resposta"])

        escritor.writerow([

            datetime.now().strftime("%d/%m/%Y %H:%M"),

            "positiva" if valor == 1 else "negativa",

            pergunta,

            resposta["content"],

        ])

    st.toast("Obrigado pela avaliação!", icon="✅")





def conversa_em_texto():

    """Monta o texto da conversa para o botão "Baixar conversa"."""

    linhas = [

        "Conversa com o Assistente Receita Federal, MEI e Sebrae",

        datetime.now().strftime("%d/%m/%Y %H:%M"),

        "",

    ]

    for m in st.session_state.mensagens:

        autor = "Você" if m["role"] == "user" else "Assistente"

        linhas += [f"{autor}:", m["content"]]

        if m.get("fontes"):

            linhas.append("Fontes: " + "; ".join(f.replace("**", "") for f in m["fontes"]))

        linhas.append("")

    return "\n".join(linhas)





MARCACAO = "[SEM_RESPOSTA]"





def esconder_marcacao(texto):

    """

    Durante o streaming, esconde a marcação [SEM_RESPOSTA], inclusive quando

    ela ainda está chegando pela metade (por exemplo, "[SEM_RES").

    """

    texto = texto.replace(MARCACAO, "")

    for tamanho in range(len(MARCACAO) - 1, 0, -1):

        if texto.endswith(MARCACAO[:tamanho]):

            return texto[:-tamanho]

    return texto





def mensagem_de_erro(erro):

    """Traduz os erros mais comuns para uma mensagem amigável."""

    texto = str(erro).lower()

    if "429" in texto or "rate limit" in texto or "rate_limit" in texto:

        return ("O limite de uso do serviço de IA foi atingido por alguns instantes. "

                "Aguarde cerca de um minuto e envie a pergunta novamente.")

    return f"Não foi possível gerar a resposta agora. Tente novamente. (Detalhe: {erro})"





# 6. HISTÓRICO DE MENSAGENS



ultima = len(st.session_state.mensagens) - 1



for indice, mensagem in enumerate(st.session_state.mensagens):

    with st.chat_message(mensagem["role"]):

        st.markdown(mensagem["content"])



        if mensagem["role"] == "assistant":

            exibir_fontes(mensagem.get("fontes"), mensagem.get("consulta"))



            # Avaliação da resposta (👍/👎)

            st.feedback(

                "thumbs",

                key=f"avaliacao_{st.session_state.conversa_id}_{indice}",

                on_change=salvar_avaliacao,

                args=(indice,),

            )



            # Perguntas relacionadas: aparecem só na última resposta

            if indice == ultima and mensagem.get("relacionadas"):

                st.caption("Perguntas relacionadas:")

                for j, sugestao in enumerate(mensagem["relacionadas"]):

                    st.button(

                        sugestao,

                        key=f"relacionada_{st.session_state.conversa_id}_{indice}_{j}",

                        on_click=enviar_pergunta,

                        args=(sugestao,),

                        type="tertiary",

                        icon="💬",

                    )



# Tela inicial: sugestões de perguntas enquanto a conversa está vazia

if not st.session_state.mensagens and "pergunta_pendente" not in st.session_state:

    st.caption("Experimente perguntar:")

    with st.container(horizontal=True):

        for j, sugestao in enumerate(PERGUNTAS_INICIAIS):

            st.button(sugestao, key=f"inicial_{j}", on_click=enviar_pergunta, args=(sugestao,))





# 7. RECEBER A PERGUNTA E GERAR A RESPOSTA



# A pergunta pode vir do campo de texto ou de um botão de sugestão

pergunta = st.chat_input("Digite sua pergunta...")

if not pergunta:

    pergunta = st.session_state.pop("pergunta_pendente", None)



if pergunta:



    with st.chat_message("user"):

        st.markdown(pergunta)



    # Guarda as últimas mensagens ANTES de adicionar a pergunta atual

    # (usadas para o modelo entender perguntas de continuação, como "e se eu tiver empregado?")

    historico_recente = [

        {"role": m["role"], "content": m["content"]} for m in st.session_state.mensagens[-4:]

    ]



    with st.chat_message("assistant"):

        try:

            with st.spinner("Consultando a base..."):

                # Perguntas de continuação são reescritas antes da busca

                consulta = reescrever_pergunta(llm, historico_recente, pergunta)

                # Busca híbrida (significado + palavras-chave) com reranking

                documentos = buscador.buscar(consulta)

            contexto = montar_contexto(documentos)



            # Mensagens enviadas ao LLM: instruções + histórico + pergunta com contexto

            mensagens_llm = [("system", INSTRUCOES)]

            for m in historico_recente:

                mensagens_llm.append(("human" if m["role"] == "user" else "ai", m["content"]))

            mensagens_llm.append((

                "human",

                f"Contexto:\n{contexto}\n\nPergunta:\n{pergunta}",

            ))



            # STREAMING: a resposta aparece na tela enquanto é gerada

            area_resposta = st.empty()

            resposta = ""

            with st.spinner("Escrevendo a resposta..."):

                for parte in llm.stream(mensagens_llm):

                    resposta += parte.content or ""

                    area_resposta.markdown(esconder_marcacao(resposta) + " ▌")



            # Se não achou na base: acrescenta os links oficiais e não mostra

            # as fontes (os trechos recuperados não continham a resposta)

            resposta, sem_resposta = tratar_sem_resposta(resposta)

            area_resposta.markdown(resposta)



            st.session_state.mensagens.append({"role": "user", "content": pergunta})

            st.session_state.mensagens.append({

                "role": "assistant",

                "content": resposta,

                "fontes": [] if sem_resposta else listar_fontes(documentos),

                "relacionadas": [] if sem_resposta else perguntas_relacionadas(documentos, pergunta),

                "consulta": consulta if consulta != pergunta else None,

            })



            # Recarrega a tela para mostrar fontes, avaliação e perguntas relacionadas

            st.rerun()



        except Exception as erro:

            st.error(mensagem_de_erro(erro))





# 8. BARRA SUPERIOR (preenchida por último, já com a conversa atualizada)



with barra_superior:

    with st.container(horizontal=True, vertical_alignment="center", gap="small"):

        if st.session_state.mensagens:

            st.button("Nova conversa", icon="🗑️", on_click=nova_conversa, key="botao_nova_conversa")

            st.download_button(

                "Baixar conversa",

                data=conversa_em_texto(),

                file_name=f"conversa_{datetime.now().strftime('%Y-%m-%d_%H-%M')}.txt",

                mime="text/plain",

                icon="⬇️",

                on_click="ignore",          # Baixar não recarrega a página

                key="botao_baixar",

            )

        st.segmented_control(

            "Tema",

            options=list(TEMAS),

            format_func=lambda tema: TEMAS[tema][0],

            key="tema",

            required=True,               # Sempre um tema selecionado

            label_visibility="collapsed",

        )


