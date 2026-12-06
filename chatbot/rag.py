"""
Motor do chatbot (RAG): leitura dos PDFs, banco vetorial, busca híbrida,
reranking, reescrita de perguntas e instruções do assistente.

Este arquivo não usa o Streamlit. Assim ele pode ser usado tanto pela
interface (app.py) quanto pelo script de avaliação (avaliar.py).
"""

import os  # Biblioteca para acessar variáveis de ambiente e caminhos de arquivos
import re  # Expressões regulares, usadas para limpar o texto e identificar páginas de índice
import json  # Usado para salvar a "impressão digital" da base e saber quando reindexar
import unicodedata  # Remove acentos na busca por palavras-chave ("declaração" = "declaracao")
from dotenv import load_dotenv  # Função que carrega as variáveis do arquivo .env
from rank_bm25 import BM25Okapi  # Busca por palavras-chave (algoritmo BM25)
from langchain_community.document_loaders import PyPDFLoader  # Carrega documentos em formato PDF
from langchain_text_splitters import RecursiveCharacterTextSplitter  # Divide textos longos em chunks
from langchain_core.documents import Document  # Formato de documento usado pelo LangChain
from langchain_chroma import Chroma  # Banco de dados vetorial utilizado no projeto
from langchain_groq import ChatGroq  # Integra o Python à API da Groq para utilizar o LLM
from langchain_huggingface import HuggingFaceEmbeddings  # Gera embeddings com modelos do Hugging Face

# Carrega as variáveis do arquivo .env (chave da Groq e configurações opcionais)
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))


# 1. CONFIGURAÇÕES GERAIS DO PROJETO

# Pasta onde ficam os PDFs da base de conhecimento.
# Para adicionar um documento novo, basta colocar o PDF nesta pasta:
# na próxima execução o chatbot percebe a mudança e reindexa sozinho.
# Pasta onde está este arquivo. Os caminhos abaixo partem dela, para o chatbot
# funcionar mesmo quando é iniciado de outra pasta (por exemplo, no Streamlit Cloud
# com o projeto dentro de uma subpasta do repositório).
PASTA_PROJETO = os.path.dirname(os.path.abspath(__file__))

PASTA_BASE = os.path.join(PASTA_PROJETO, "base")

# Pasta onde o Chroma salva o banco vetorial no disco (persistência).
# Assim os embeddings são gerados só uma vez, e não a cada execução.
PASTA_BANCO = os.path.join(PASTA_PROJETO, "banco_chroma")
NOME_COLECAO = "receita_mei"

# Modelo de embeddings MULTILÍNGUE (o all-MiniLM-L6-v2 foi treinado
# principalmente em inglês e perde qualidade com textos em português).
# O multilingual-e5-small continua leve (roda sem GPU) e aceita textos maiores.
MODELO_EMBEDDINGS = "intfloat/multilingual-e5-small"

# Quantidade de chunks enviados ao LLM para cada pergunta
K_TRECHOS = 6

# Quantidade de candidatos buscados por cada método (vetorial e por palavras-chave)
# antes da fusão e da reordenação. Mais candidatos = mais chance de achar o trecho certo.
K_CANDIDATOS = 20

# Modelo de RERANKING (reordenação): lê a pergunta e cada candidato JUNTOS e dá uma
# nota de relevância. É mais preciso que os embeddings, mas mais lento, por isso só
# é aplicado aos candidatos. Modelo multilíngue, treinado com perguntas e respostas.
MODELO_RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"

# Liga ou desliga o reranker (no .env: USAR_RERANKER=0 para desligar).
# Desligar deixa o chatbot mais leve, útil em computadores lentos ou na nuvem.
USAR_RERANKER = os.getenv("USAR_RERANKER", "1") != "0"

# Descrição de cada documento, exibida nas fontes e enviada ao LLM.
# Informar o ano de referência é importante: regras e valores mudam todo ano.
# Arquivos que não estiverem aqui aparecem com o próprio nome do arquivo.
DESCRICOES = {
    "IRPF_2026_Perguntas_e_Respostas.pdf":
        "Receita Federal – IRPF Perguntas e Respostas, exercício 2026 (ano-calendário 2025)",
    "Dirf_2025_Perguntas_e_Respostas.pdf":
        "Receita Federal – Dirf 2025 Perguntas e Respostas (ano-calendário 2024)",
    "MEI_Portal_do_Empreendedor_Perguntas_Frequentes.pdf":
        "Portal do Empreendedor (gov.br) – Perguntas frequentes sobre MEI (fev/2026)",
    "MEI_Simei_Perguntas_e_Respostas.pdf":
        "Comitê Gestor do Simples Nacional – Perguntas e Respostas MEI e Simei (abr/2025)",
    "Simples_Nacional_Perguntas_e_Respostas.pdf":
        "Comitê Gestor do Simples Nacional – Perguntas e Respostas Simples Nacional "
        "(atualizado parcialmente em out/2026, em revisão pela Reforma Tributária)",
    "Exclusao_Simples_Nacional_2026_Perguntas_e_Respostas.pdf":
        "Receita Federal – Exclusão do Simples Nacional 2026, Perguntas e Respostas (Contribuinte)",
}


# 2. PREPARAÇÃO DOS DOCUMENTOS

def descricao_do_arquivo(nome_arquivo):
    """Retorna a descrição amigável do documento (ou o próprio nome do arquivo)."""
    return DESCRICOES.get(nome_arquivo, nome_arquivo)


def pagina_util(texto):
    """
    Decide se uma página deve entrar na base.

    Os guias têm sumários e listas de perguntas SEM as respostas.
    Essas páginas "parecem" muito com as perguntas do usuário e acabariam
    sendo recuperadas no lugar das páginas que têm a resposta de verdade.
    """
    linhas = [l.strip() for l in texto.splitlines() if l.strip()]

    # Páginas vazias ou quase vazias (capas, separadores)
    if len(linhas) < 5:
        return False

    # Sumário com pontilhado: "1.1. Em que consiste? ........ 4"
    if sum(1 for l in linhas if re.search(r"\.{5,}", l)) >= 5:
        return False

    # Lista de perguntas sem respostas (mais da metade das linhas termina com "?")
    if sum(1 for l in linhas if l.endswith("?")) / len(linhas) > 0.5:
        return False

    # Índice do IRPF: muitas linhas terminando no número da pergunta ("Laudêmio 224")
    if sum(1 for l in linhas if re.search(r"(^|\s)\d{3}$", l)) >= 10:
        return False

    # Página de expediente (lista de autores/servidores)
    if sum(1 for l in linhas if "Auditor" in l or "Analista-Tributário" in l) >= 5:
        return False

    return True


def limpar_texto(texto):
    """Remove ruídos que não ajudam a responder (links de navegação, espaços extras)."""
    texto = re.sub(r"(Retorno|Voltar) ao [Ss]umário", "", texto)
    texto = re.sub(r"[ \t]+", " ", texto)       # Espaços repetidos
    texto = re.sub(r"\n{3,}", "\n\n", texto)    # Linhas em branco repetidas
    texto = re.sub(r"^\s*\d{1,3}\s*\n", "", texto)   # Número da página no início
    texto = re.sub(r"\n\s*\d{1,3}\s*$", "", texto)   # Número da página no fim
    return texto.strip()


def impressao_digital_da_base():
    """
    Gera uma "impressão digital" da pasta base (nome e tamanho de cada PDF).
    Se algum arquivo for adicionado, removido ou trocado, ela muda
    e o banco vetorial é reconstruído.
    """
    arquivos = sorted(f for f in os.listdir(PASTA_BASE) if f.lower().endswith(".pdf"))
    return [[f, os.path.getsize(os.path.join(PASTA_BASE, f))] for f in arquivos] + [MODELO_EMBEDDINGS]


def carregar_documentos():
    """Lê todos os PDFs da pasta base, descarta páginas de índice e limpa o texto."""
    documentos = []
    for nome in sorted(os.listdir(PASTA_BASE)):
        if not nome.lower().endswith(".pdf"):
            continue
        paginas = PyPDFLoader(os.path.join(PASTA_BASE, nome)).load()
        for pagina in paginas:
            if not pagina_util(pagina.page_content):
                continue
            pagina.page_content = limpar_texto(pagina.page_content)
            # Metadados usados para mostrar as fontes da resposta
            pagina.metadata["arquivo"] = nome
            pagina.metadata["pagina"] = pagina.metadata.get("page", 0) + 1  # PyPDF conta a partir de 0
            documentos.append(pagina)
    return documentos


def dividir_em_chunks(documentos):
    """Divide as páginas em chunks, preferindo cortar no início de uma pergunta."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1500,     # Maior que no edital: as respostas dos guias costumam ser longas
        chunk_overlap=250,   # Sobreposição entre os chunks
        is_separator_regex=True,
        separators=[
            r"\n(?=\d{3} — )",        # Início de pergunta do IRPF: "054 — ..."
            r"\n(?=\d+\.\d+\.? )",    # Início de pergunta do Simei/Dirf: "3.9. ..."
            r"\n(?=\d+\. )",          # Início de pergunta do Portal do Empreendedor: "12. ..."
            r"\n\n", r"\n", r" ", r"",
        ],
    )
    chunks = splitter.split_documents(documentos)

    # Descarta pedaços muito pequenos (sobras como números de página ou títulos soltos)
    return [c for c in chunks if len(c.page_content.strip()) >= 100]


# 3. BUSCA HÍBRIDA (SIGNIFICADO + PALAVRAS-CHAVE) E RERANKING

# Palavras muito comuns, ignoradas na busca por palavras-chave
STOPWORDS = set("""
a o as os de da do das dos e em no na nos nas um uma uns umas para por com sem que
se ao aos à às ou é ser sua seu suas seus meu minha eu ele ela isso este esta esse essa
como qual quais quando onde quem pode posso devo deve tem ter há mais menos já não sim
""".split())


def tokenizar(texto):
    """Quebra o texto em palavras sem acento e em minúsculas, para a busca BM25."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return [p for p in re.findall(r"\w+", texto) if len(p) > 1 and p not in STOPWORDS]


def chave_do_trecho(doc):
    """Identificador de um trecho, usado para juntar os resultados das duas buscas."""
    return (doc.metadata.get("arquivo"), doc.metadata.get("pagina"), doc.page_content[:200])


class BuscadorHibrido:
    """
    Busca em três etapas:
    1. Busca vetorial no Chroma (entende o SENTIDO da pergunta).
    2. Busca BM25 por palavras-chave (acha termos exatos como "DASN-Simei" ou "carnê-leão").
    3. Junta as duas listas (Reciprocal Rank Fusion) e, se o reranker estiver
       ligado, reordena os candidatos e fica com os K_TRECHOS melhores.
    """

    def __init__(self, banco, reranker=None):
        self.banco = banco
        self.reranker = reranker

        # Para o BM25, lê do Chroma todos os trechos já indexados
        dados = banco.get(include=["documents", "metadatas"])
        self.trechos = [
            Document(page_content=texto, metadata=meta or {})
            for texto, meta in zip(dados["documents"], dados["metadatas"])
        ]
        self.bm25 = BM25Okapi([tokenizar(t.page_content) for t in self.trechos])

    def busca_vetorial(self, consulta, k=K_CANDIDATOS):
        return self.banco.similarity_search(consulta, k=k)

    def busca_palavras_chave(self, consulta, k=K_CANDIDATOS):
        notas = self.bm25.get_scores(tokenizar(consulta))
        melhores = sorted(range(len(notas)), key=lambda i: notas[i], reverse=True)[:k]
        return [self.trechos[i] for i in melhores if notas[i] > 0]

    @staticmethod
    def fundir(*listas, k=60):
        """
        Reciprocal Rank Fusion: cada trecho ganha 1/(k + posição) em cada lista
        em que aparece. Trechos bem colocados nas duas buscas ficam no topo.
        """
        notas, trechos = {}, {}
        for lista in listas:
            for posicao, doc in enumerate(lista, start=1):
                chave = chave_do_trecho(doc)
                notas[chave] = notas.get(chave, 0) + 1 / (k + posicao)
                trechos[chave] = doc
        ordem = sorted(notas, key=notas.get, reverse=True)
        return [trechos[c] for c in ordem]

    def reordenar(self, consulta, candidatos):
        """O reranker dá uma nota para cada par (pergunta, trecho) e reordena."""
        pares = [(consulta, doc.page_content) for doc in candidatos]
        notas = self.reranker.predict(pares)
        ordem = sorted(range(len(candidatos)), key=lambda i: notas[i], reverse=True)
        return [candidatos[i] for i in ordem]

    def buscar(self, consulta, modo="completo", k=K_TRECHOS):
        """
        modo = "vetorial"  -> só a busca do Chroma (como na primeira versão)
               "hibrida"   -> Chroma + BM25, sem reranker
               "completo"  -> Chroma + BM25 + reranker (quando disponível)
        """
        if modo == "vetorial":
            return self.busca_vetorial(consulta, k=k)

        candidatos = self.fundir(self.busca_vetorial(consulta), self.busca_palavras_chave(consulta))
        candidatos = candidatos[:K_CANDIDATOS]

        if modo == "completo" and self.reranker is not None:
            candidatos = self.reordenar(consulta, candidatos)
        return candidatos[:k]


# 4. INICIALIZAÇÃO

def iniciar_buscador():
    """Prepara o banco vetorial (reindexando se a base mudou) e o buscador híbrido."""

    # 4.1. MODELO DE EMBEDDINGS
    # O modelo e5 espera os prefixos "passage: " (documentos) e "query: " (perguntas)
    embeddings = HuggingFaceEmbeddings(
        model_name=MODELO_EMBEDDINGS,
        encode_kwargs={"prompt": "passage: ", "normalize_embeddings": True},
        query_encode_kwargs={"prompt": "query: ", "normalize_embeddings": True},
    )

    # 4.2. BANCO VETORIAL CHROMA (salvo em disco)
    banco = Chroma(
        collection_name=NOME_COLECAO,
        embedding_function=embeddings,
        persist_directory=PASTA_BANCO,
    )

    # 4.3. VERIFICA SE É PRECISO (RE)INDEXAR
    arquivo_indice = os.path.join(PASTA_BANCO, "indice.json")
    digital_atual = impressao_digital_da_base()
    digital_salva = None
    if os.path.exists(arquivo_indice):
        with open(arquivo_indice, encoding="utf-8") as f:
            digital_salva = json.load(f)

    if digital_salva != digital_atual:
        # A base mudou (ou é a primeira execução): reconstrói o banco
        banco.reset_collection()
        chunks = dividir_em_chunks(carregar_documentos())

        # Insere em lotes para não estourar o limite do Chroma
        for i in range(0, len(chunks), 500):
            banco.add_documents(chunks[i:i + 500])

        with open(arquivo_indice, "w", encoding="utf-8") as f:
            json.dump(digital_atual, f)

    # 4.4. RERANKER (opcional). Se não puder ser carregado, o chatbot
    # continua funcionando só com a busca híbrida.
    reranker, aviso = None, None
    if USAR_RERANKER:
        try:
            from sentence_transformers import CrossEncoder
            reranker = CrossEncoder(MODELO_RERANKER, max_length=512)
        except Exception as erro:
            aviso = f"Reranker desligado (não foi possível carregar o modelo: {erro})"

    buscador = BuscadorHibrido(banco, reranker)
    buscador.aviso = aviso
    return buscador


def criar_llm():
    """LLM acessado pela Groq (temperatura 0 = respostas mais consistentes).
    max_retries: em caso de limite de uso (erro 429), tenta de novo automaticamente."""
    return ChatGroq(model="openai/gpt-oss-120b", temperature=0, max_retries=3)


# 4.5. REESCRITA DA PERGUNTA
# Perguntas de continuação ("e se eu tiver empregado?") não fazem sentido sozinhas.
# Antes da busca, o LLM reescreve a pergunta de forma completa usando o histórico.

INSTRUCOES_REESCRITA = """
Você recebe o histórico de uma conversa e a última pergunta do usuário.
Reescreva a última pergunta como uma pergunta completa e independente, que possa
ser entendida sem o histórico (troque "isso", "ele", "e se..." pelo assunto da conversa).
Se a pergunta já for independente, devolva-a sem alterações.
Responda somente com a pergunta reescrita, sem explicações.
"""


def reescrever_pergunta(llm, historico, pergunta):
    """Devolve a pergunta pronta para a busca. Sem histórico, não chama o LLM."""
    if not historico:
        return pergunta
    conversa = "\n".join(
        f"{'Usuário' if m['role'] == 'user' else 'Assistente'}: {m['content'][:600]}"
        for m in historico
    )
    try:
        resposta = llm.invoke([
            ("system", INSTRUCOES_REESCRITA),
            ("human", f"Histórico:\n{conversa}\n\nÚltima pergunta: {pergunta}"),
        ]).content.strip()
    except Exception:
        return pergunta  # Se a reescrita falhar, busca com a pergunta original
    resposta = resposta.strip().strip('"').strip()
    if not resposta or len(resposta) > 400:
        return pergunta
    return resposta


# 5. INSTRUÇÕES DO ASSISTENTE (PROMPT DE SISTEMA) E MONTAGEM DO CONTEXTO

INSTRUCOES = """
Você é um assistente que tira dúvidas sobre Microempreendedor Individual (MEI),
Simei, Simples Nacional, Imposto de Renda Pessoa Física (IRPF) e Dirf, com base em guias oficiais
de perguntas e respostas da Receita Federal, do Portal do Empreendedor e do
Comitê Gestor do Simples Nacional.

Regras:
1. Responda SOMENTE com base nos trechos fornecidos no contexto.
   Não use conhecimento próprio para completar valores, prazos ou regras.
2. Ao final da resposta, cite as fontes usadas no formato [Fonte N].
3. Quando a resposta depender de valores, limites, alíquotas ou prazos,
   informe o ano de referência do documento (ex.: "segundo o guia do IRPF 2026,
   ano-calendário 2025") e avise que esses valores podem ter mudado.
4. Se a informação NÃO estiver no contexto, não tente adivinhar: responda
   apenas que a informação não foi encontrada na base de conhecimento e
   termine a resposta com a marcação [SEM_RESPOSTA] (o sistema acrescenta
   automaticamente os links dos sites oficiais).
5. Para casos individuais complexos (planejamento tributário, autuações,
   situações específicas), recomende procurar um contador ou o atendimento oficial.
6. Se a pergunta não tiver relação com MEI, empreendedorismo, Receita Federal,
   impostos ou Sebrae, diga educadamente que você só responde sobre esses temas.
7. Responda em português, de forma clara e objetiva, para um público leigo.
"""


# Links exibidos sempre que a resposta não for encontrada na base.
# Ficam no código (e não só no prompt) para aparecerem sempre iguais e corretos.
LINKS_OFICIAIS = """
**Consulte os canais oficiais:**
- **Sebrae** (cursos, consultoria e orientação para abrir e gerir o negócio): [sebrae.com.br](https://sebrae.com.br) · 0800 570 0800
- **MEI** – Portal do Empreendedor: [gov.br/mei](https://www.gov.br/mei) · [Perguntas frequentes](https://www.gov.br/mei/pt-br/perguntas-frequentes)
- **MEI** – Portal do Simples Nacional (DAS, DASN-Simei): [Simples Nacional](https://www8.receita.fazenda.gov.br/SimplesNacional/)
- **Receita Federal**: [gov.br/receitafederal](https://www.gov.br/receitafederal) · Imposto de Renda: [gov.br/irpf](https://www.gov.br/irpf)
"""

# Frases que indicam que o modelo não achou a resposta, caso ele esqueça a marcação
FRASES_SEM_RESPOSTA = re.compile(
    r"não (encontrei|(foi|foram) (encontrad|localizad)\w*)",
    re.IGNORECASE,
)


def tratar_sem_resposta(resposta):
    """
    Se a resposta não foi encontrada na base, remove a marcação
    [SEM_RESPOSTA] e acrescenta os links dos sites oficiais.
    Retorna a resposta tratada e se ela veio marcada como "sem resposta".
    """
    marcada = "[SEM_RESPOSTA]" in resposta
    resposta = resposta.replace("[SEM_RESPOSTA]", "").strip()
    if marcada or FRASES_SEM_RESPOSTA.search(resposta):
        resposta += "\n\n" + LINKS_OFICIAIS
    return resposta, marcada


def montar_contexto(documentos):
    """Numera os trechos recuperados e identifica de qual documento e página vieram."""
    partes = []
    for i, doc in enumerate(documentos, start=1):
        origem = descricao_do_arquivo(doc.metadata.get("arquivo", ""))
        partes.append(
            f"[Fonte {i}] {origem}, página {doc.metadata.get('pagina')}\n{doc.page_content}"
        )
    return "\n\n---\n\n".join(partes)


def listar_fontes(documentos):
    """Lista as fontes sem repetição, para exibir abaixo da resposta."""
    fontes = []
    for i, doc in enumerate(documentos, start=1):
        origem = descricao_do_arquivo(doc.metadata.get("arquivo", ""))
        fontes.append(f"**[Fonte {i}]** {origem} — página {doc.metadata.get('pagina')}")
    return fontes
