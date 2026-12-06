# Assistente Receita Federal, MEI e Sebrae

Chatbot com inteligência artificial que responde dúvidas sobre **MEI, Simei, Simples Nacional, Imposto de Renda (IRPF), Dirf e Sebrae**. As respostas são geradas a partir de guias oficiais de perguntas e respostas, e cada uma mostra o documento e a página de onde a informação saiu.

O projeto foi desenvolvido no estágio supervisionado do curso de Ciência da Computação da FMU. A primeira versão respondia sobre o edital do programa Trabalho Garantido e depois foi adaptada para o tema atual.

> As respostas têm caráter orientativo e não substituem a consulta à Receita Federal, ao Sebrae ou a um contador.

## Funcionalidades
- Respostas baseadas **somente** nos documentos da base (arquitetura RAG), com as **fontes** (documento e página) de cada resposta.
- **Busca híbrida:** busca por significado (embeddings + Chroma) somada à busca por palavras-chave (BM25), com **reranking** dos trechos.
- **Reescrita de perguntas de continuação** ("e se eu tiver um empregado?") usando o histórico da conversa.
- Quando a resposta não está na base, mostra os **links oficiais** do Sebrae, do Portal do Empreendedor e da Receita Federal.
- Resposta em tempo real (streaming), perguntas sugeridas, perguntas relacionadas, avaliação 👍/👎, botão para baixar a conversa e temas claro e escuro.
- Script de **avaliação automática** da busca (`avaliar.py`), com 31 perguntas de teste.

## Tecnologias
Python · Streamlit · LangChain · Chroma · Hugging Face (`intfloat/multilingual-e5-small` e `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`) · rank_bm25 · Groq (`openai/gpt-oss-120b`)

## Base de conhecimento
Os PDFs ficam em `chatbot/base/`:
- Receita Federal: Perguntas e Respostas IRPF 2026 (ano-calendário 2025)
- Receita Federal: Dirf 2025 (ano-calendário 2024)
- Receita Federal: Exclusão do Simples Nacional 2026
- Comitê Gestor do Simples Nacional: Perguntas e Respostas MEI e Simei
- Comitê Gestor do Simples Nacional: Perguntas e Respostas Simples Nacional
- Portal do Empreendedor (gov.br): Perguntas frequentes sobre MEI
- Sebrae: materiais sobre MEI e precificação no Contrata+Brasil

## Estrutura
```
chatbot/
├── app.py                 # Interface (Streamlit)
├── rag.py                 # Motor: PDFs, banco vetorial, busca híbrida, reranking e prompt
├── avaliar.py             # Avaliação automática da busca
├── perguntas_teste.csv    # Perguntas de teste com documento e página esperados
├── requirements.txt
├── .env.exemplo
├── .streamlit/config.toml # Configurações visuais
└── base/                  # PDFs da base de conhecimento
```

## Como rodar
Pré-requisitos: **Python 3.11 ou 3.12** e uma chave da Groq, criada em [console.groq.com/keys](https://console.groq.com/keys).

```bash
git clone https://github.com/Keita-s4m/Chatbot.git
cd Chatbot/chatbot

python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux/Mac:
source venv/bin/activate

python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Copie o `.env.exemplo` para `.env` e coloque a sua chave:
```
GROQ_API_KEY=gsk_sua_chave_aqui
```

Inicie o chatbot:
```bash
python -m streamlit run app.py
```

Na primeira execução, os modelos (cerca de 1 GB) são baixados e os PDFs são indexados, o que leva alguns minutos. As próximas execuções são rápidas.

Para medir a qualidade da busca (não usa a Groq):
```bash
python avaliar.py
```

## Configurações opcionais
| Variável no `.env` | Efeito |
|---|---|
| `USAR_RERANKER=0` | Desliga o reranker, o que deixa o chatbot mais leve (útil em computadores lentos ou na nuvem) |

Para atualizar a base, basta colocar ou trocar os PDFs em `chatbot/base/` e reiniciar o chatbot. Ele percebe a mudança e reindexa sozinho.
