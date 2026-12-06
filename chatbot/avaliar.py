"""
Avaliação automática da busca do chatbot.

Para cada pergunta do arquivo perguntas_teste.csv, verifica se a busca encontra
o trecho certo (documento e página esperados) entre os trechos enviados ao LLM.
Compara três modos de busca:
  - vetorial: só o Chroma (como na primeira versão)
  - hibrida:  Chroma + BM25 (palavras-chave)
  - completo: Chroma + BM25 + reranker

Não usa a Groq: só testa a busca, então não gasta o limite de uso da API.

Como rodar (com o ambiente virtual ativado):
    python avaliar.py

Resultado: tabela no terminal e o arquivo resultados_avaliacao.csv.
"""

import csv
import os
from rag import iniciar_buscador, K_TRECHOS

PASTA = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_PERGUNTAS = os.path.join(PASTA, "perguntas_teste.csv")
ARQUIVO_RESULTADOS = os.path.join(PASTA, "resultados_avaliacao.csv")
TOLERANCIA_PAGINAS = 1  # Aceita a página vizinha (a resposta pode começar no fim da página anterior)


def ler_perguntas():
    with open(ARQUIVO_PERGUNTAS, encoding="utf-8-sig") as f:
        casos = list(csv.DictReader(f, delimiter=";"))
    for caso in casos:
        caso["paginas"] = [int(p) for p in caso["paginas_esperadas"].split(",")]
    return casos


def posicao_do_acerto(documentos, caso):
    """Posição (1, 2, 3...) do primeiro trecho certo, ou None se não encontrou."""
    for posicao, doc in enumerate(documentos, start=1):
        mesmo_arquivo = doc.metadata.get("arquivo") == caso["arquivo_esperado"]
        pagina = doc.metadata.get("pagina", -100)
        pagina_certa = any(abs(pagina - p) <= TOLERANCIA_PAGINAS for p in caso["paginas"])
        if mesmo_arquivo and pagina_certa:
            return posicao
    return None


def main():
    print("Preparando o buscador (na primeira vez pode demorar)...")
    buscador = iniciar_buscador()
    if buscador.aviso:
        print("Aviso:", buscador.aviso)

    modos = ["vetorial", "hibrida"] + (["completo"] if buscador.reranker else [])
    casos = ler_perguntas()
    linhas, resumo = [], {m: {"acertos": 0, "mrr": 0.0} for m in modos}

    for caso in casos:
        linha = {"pergunta": caso["pergunta"]}
        for modo in modos:
            posicao = posicao_do_acerto(buscador.buscar(caso["pergunta"], modo=modo), caso)
            linha[modo] = posicao or "-"
            if posicao:
                resumo[modo]["acertos"] += 1
                resumo[modo]["mrr"] += 1 / posicao
        linhas.append(linha)

    # Tabela no terminal
    print()
    print(f"{'Pergunta':60} " + " ".join(f"{m:>9}" for m in modos))
    for linha in linhas:
        print(f"{linha['pergunta'][:58]:60} " + " ".join(f"{str(linha[m]):>9}" for m in modos))

    print(f"\nResumo ({len(casos)} perguntas, {K_TRECHOS} trechos por pergunta):")
    for modo in modos:
        taxa = resumo[modo]["acertos"] / len(casos)
        mrr = resumo[modo]["mrr"] / len(casos)
        print(f"  {modo:9}  acerto: {taxa:6.1%}   MRR: {mrr:.3f}")
    print("\nAcerto = o trecho certo estava entre os enviados ao LLM.")
    print("MRR = média de 1/posição do trecho certo (1,0 = sempre em primeiro lugar).")

    with open(ARQUIVO_RESULTADOS, "w", newline="", encoding="utf-8-sig") as f:
        escritor = csv.DictWriter(f, fieldnames=["pergunta"] + modos, delimiter=";")
        escritor.writeheader()
        escritor.writerows(linhas)
    print(f"\nResultados por pergunta salvos em {ARQUIVO_RESULTADOS}")


if __name__ == "__main__":
    main()
