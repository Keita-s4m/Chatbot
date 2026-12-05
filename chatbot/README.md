# Assistente Receita Federal, MEI e Sebrae

## Arquivos do projeto
| Arquivo | Para que serve |
|---|---|
| `app.py` | Interface do chatbot (Streamlit) |
| `rag.py` | Motor do chatbot: leitura dos PDFs, banco vetorial, busca híbrida, reranking e prompt |
| `avaliar.py` | Teste automático da qualidade da busca |
| `perguntas_teste.csv` | Perguntas de teste com o documento e a página esperados (pode ser editado) |
| `base/` | PDFs da base de conhecimento |
| `.streamlit/config.toml` | Configurações visuais do Streamlit |

Este chatbot é uma adaptação do chatbot Trabalho Garantido. Ele usa o mesmo RAG: Streamlit, LangChain, Chroma, embeddings do Hugging Face e o GPT-OSS-120B pela Groq.

## Como rodar (Windows + VS Code)

**Pré-requisitos:** Python **3.11 ou 3.12**, com a opção "Add python.exe to PATH" marcada na instalação, e uma chave da Groq, que você cria em console.groq.com/keys.

1. **Extraia o zip** em uma pasta, por exemplo `C:\Users\<seu-usuário>\Desktop\chatbot_receita_mei`.
2. **Abra a pasta no VS Code:** vá em Arquivo → Abrir Pasta... e escolha `chatbot_receita_mei`. Depois abra o terminal em Terminal → Novo Terminal.
3. **Crie e ative o ambiente virtual:**
   ```
   py -3.12 -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
   O terminal deve mostrar `(venv)` no começo da linha. Se o PowerShell bloquear a ativação, rode `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` e tente de novo.
4. **Instale as bibliotecas:**
   ```
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```
5. **Configure a chave:** copie o `.env.exemplo`, renomeie a cópia para `.env` e troque o texto de exemplo pela sua chave: `GROQ_API_KEY=gsk_...`. Não deixe espaços nem aspas.
6. **Rode o chatbot:**
   ```
   python -m streamlit run app.py
   ```
   O navegador abre em `http://localhost:8501`.

A **primeira execução demora alguns minutos**. Nela são baixados o modelo de embeddings e o modelo de reranking, cerca de 1 GB no total, e os cerca de 1.500 trechos dos PDFs são indexados. O banco fica salvo na pasta `banco_chroma/`, então as próximas execuções abrem rápido.

**Para parar,** aperte Ctrl + C no terminal. **Para rodar de novo,** ative o ambiente com `.\venv\Scripts\Activate.ps1` e execute `python -m streamlit run app.py`.

Não use o botão ▶ (Run) do VS Code. O Streamlit precisa ser iniciado pelo comando do passo 6.

### Problemas comuns
| Mensagem | O que fazer |
|---|---|
| `Failed to build 'zstandard'` ou `No module named streamlit` | A versão do Python é nova demais (3.13 ou maior). Apague a pasta `venv`, crie o ambiente de novo com `py -3.12 -m venv venv` e reinstale as bibliotecas |
| "Configure a chave GROQ_API_KEY" | O arquivo deve se chamar exatamente `.env`, e não `.env.txt`, e ficar na mesma pasta do `app.py` |
| `ModuleNotFoundError` | O ambiente virtual não está ativado. Repita o passo 3 |
| Erro 429 ou de rate limit | A conta gratuita da Groq tem limite de uso por minuto. Espere um pouco e pergunte de novo |
| Respostas estranhas depois de trocar PDFs | Apague a pasta `banco_chroma/` e rode de novo |

## Interface
- **Tela inicial:** botões com perguntas sugeridas. Clicar em um deles envia a pergunta.
- **Resposta em tempo real (streaming):** o texto aparece enquanto é gerado.
- **Depois de cada resposta:** a seção "Fontes consultadas", a avaliação 👍/👎 e até 3 perguntas relacionadas. As perguntas relacionadas são tiradas dos próprios guias, então sempre têm resposta na base.
- **Avaliações:** cada 👍/👎 é salvo no arquivo `avaliacoes.csv`, na pasta do projeto. Ele abre no Excel e mostra a data, a avaliação, a pergunta e a resposta.
- **Barra fixa no canto superior direito:** botões "Nova conversa" (apaga o histórico), "Baixar conversa" (arquivo .txt) e **☀️ Claro / 🌙 Escuro**.
- **Erro de limite da Groq:** aparece uma mensagem amigável pedindo para aguardar um minuto.
- O menu de 3 pontinhos do Streamlit fica escondido, e as configurações estão em `.streamlit/config.toml`. Como não há botão Rerun, use **F5** para ver as mudanças feitas no código.
- Cada resposta mostra as **Fontes consultadas**. Quando a resposta não está na base, aparecem os links do Sebrae, do MEI e da Receita Federal.

## Qualidade das respostas
- **Reescrita da pergunta:** perguntas de continuação, como "e se eu tiver um empregado?", são reescritas pelo LLM de forma completa antes da busca. A pergunta usada aparece em "Fontes consultadas".
- **Busca híbrida:** junta a busca por significado (Chroma) com a busca por palavras-chave (BM25), que acha termos exatos como "DASN-Simei" e "carnê-leão".
- **Reranking:** um modelo multilíngue relê os 20 melhores candidatos junto com a pergunta e escolhe os 6 mais relevantes. Para desligar (computador lento ou publicação na nuvem), coloque `USAR_RERANKER=0` no `.env`.

### Como medir a qualidade
Com o ambiente virtual ativado, rode:
```
python avaliar.py
```
O script testa as 31 perguntas de `perguntas_teste.csv` nos três modos de busca (vetorial, híbrida e completa, com reranker) e mostra:
- **Acerto:** em quantas perguntas o trecho certo estava entre os 6 enviados ao LLM.
- **MRR:** em que posição o trecho certo apareceu (1,0 = sempre em primeiro).

O teste não usa a Groq, então não gasta o limite de uso. Os resultados por pergunta ficam em `resultados_avaliacao.csv`. Para testar outras perguntas, edite o `perguntas_teste.csv` com a pergunta, o arquivo e a página onde está a resposta.

## Como publicar na internet (Streamlit Community Cloud, gratuito)
1. Crie uma conta no GitHub e um repositório novo. Envie a pasta do projeto **sem** o `.env`, o `venv` e o `banco_chroma`. O `.gitignore` já deixa esses arquivos de fora.
2. Acesse share.streamlit.io, entre com a conta do GitHub e clique em **Create app**.
3. Escolha o repositório, a branch `main` e o arquivo `app.py`.
4. Em **Advanced settings**:
   - Python: **3.12**.
   - Secrets:
     ```
     GROQ_API_KEY = "gsk_sua_chave"
     USAR_RERANKER = "0"
     ```
     Recomendo desligar o reranker na nuvem, porque a conta gratuita tem pouca memória.
5. Clique em **Deploy**. A primeira abertura demora, porque o servidor baixa o modelo e indexa os PDFs. Depois disso você recebe um link para compartilhar.

A chave da Groq fica nos Secrets e nunca vai para o GitHub. As avaliações 👍/👎 gravadas na nuvem são apagadas quando o servidor reinicia.

## Como adicionar ou trocar documentos
- Coloque os PDFs na pasta `base/`. Na próxima execução o chatbot percebe a mudança e reindexa tudo sozinho.
- Para que um documento apareça com um nome amigável nas fontes, adicione o arquivo ao dicionário `DESCRICOES` no `app.py`. Informe também o ano de referência do documento, porque o assistente usa esse ano para avisar quando um valor pode estar desatualizado.
- Para forçar a reindexação, apague a pasta `banco_chroma/`.

## O que mudou em relação ao Trabalho Garantido
| Antes | Agora |
|---|---|
| 1 PDF fixo | Todos os PDFs da pasta `base/` |
| Banco recriado a cada execução | Banco salvo em disco e reindexado só quando a base muda |
| `all-MiniLM-L6-v2`, treinado principalmente em inglês | `intfloat/multilingual-e5-small`, multilíngue e ainda leve |
| Chunks de 1000/200 caracteres | Chunks de 1500/250, cortados de preferência no início de cada pergunta |
| Sumários e índices dos PDFs entravam na base | Páginas de sumário e índice são descartadas, porque só têm a pergunta e não a resposta |
| k = 5 | k = 6 |
| Busca só por significado (Chroma) | Busca híbrida (Chroma + BM25) com reranking |
| Sem teste de qualidade | `avaliar.py` mede o acerto da busca com 31 perguntas |
| Sem fontes | Cada resposta mostra o documento e a página |
| Prompt simples | Regras novas: citar as fontes, avisar o ano de referência e recusar perguntas fora do tema |
| "Não localizado no edital" | Quando a resposta não está na base, o bot mostra os links do Sebrae, do MEI e da Receita Federal (definidos em `LINKS_OFICIAIS`) |
| Sem memória | As últimas 4 mensagens vão para o modelo, e perguntas de continuação são reescritas antes da busca |
