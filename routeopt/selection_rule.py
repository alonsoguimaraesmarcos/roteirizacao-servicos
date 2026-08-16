"""
Regra de ponderação "completude x valor".

Especificação original do usuário (literal):

    "O roteiro selecionado deverá ser aquele que traga o maior valor
    agregado (soma dos valor do retorno esperado). Se devido a alguma UC
    com valor muito alto em área mais dispersa e o total de serviços não
    completar, deve ser feita uma ponderação: Se o valor agregado daquele
    roteiro incompleto for até 20% menor do que o próximo roteiro com maior
    valor e mais completo, o roteiro mais completo deve ser priorizado e
    assim por diante."

INTERPRETAÇÃO ADOTADA (ver README, seção "Premissas assumidas" para a
discussão completa): a frase, lida literalmente, é auto-contraditória (ela
compara o valor do roteiro incompleto com "o próximo roteiro... de maior
valor", o que tornaria a comparação trivial). A leitura que faz sentido de
negócio — e que é consistente com a frase anterior ("deve ser feita uma
ponderação" quando um outlier de alto valor impede completar o roteiro — é:

    Por padrão, escolha o roteiro de MAIOR valor agregado (RE total).
    EXCETO: se existir uma alternativa mais completa (mais serviços /
    maior fração de w) cujo valor total seja "só um pouco menor" — no
    máximo `threshold` (20%) menor que o valor do roteiro de maior valor —
    então a alternativa MAIS COMPLETA vence, mesmo tendo valor
    (ligeiramente) menor.
    Só quando a perda de valor ao optar pela rota mais completa ULTRAPASSA
    o threshold é que o roteiro de maior valor (ainda que incompleto)
    prevalece.

Isso é aplicado de forma encadeada ("e assim por diante") quando há mais de
duas alternativas: percorre-se as opções da MAIS completa para a MENOS
completa, e a cada passo decide-se se vale a pena "descer" para uma opção
menos completa em troca de mais valor.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, List, Sequence, TypeVar

T = TypeVar("T")


@dataclass
class Candidato(Generic[T]):
    item: T
    valor: float       # valor agregado (ex.: soma de RE)
    completude: float  # fração de w atingida (0 a 1), ou nº de serviços


def escolher_por_completude_x_valor(
    candidatos: Sequence[Candidato[T]],
    threshold: float = 0.20,
) -> Candidato[T]:
    """Aplica a regra descrita acima. `candidatos` deve conter >= 1 opção.

    Algoritmo:
        1. Ordena os candidatos por completude DESCENDENTE (mais completo
           primeiro). Em empate de completude, valor descendente.
        2. Começa com o mais completo como "escolhido".
        3. Percorre os demais candidatos (menos completos, em geral com
           potencial de maior valor por causa de outliers de alto valor):
           se o valor do candidato atual (`escolhido`) for MAIS de
           `threshold` (ex.: 20%) menor que o valor do próximo candidato
           avaliado, troca o escolhido pelo candidato de maior valor.
           Caso contrário (a perda ao ficar com a opção mais completa é
           tolerável, <= threshold), mantém o mais completo.
    """
    if not candidatos:
        raise ValueError("Lista de candidatos vazia.")
    if len(candidatos) == 1:
        return candidatos[0]

    ordenados = sorted(candidatos, key=lambda c: (-c.completude, -c.valor))
    escolhido = ordenados[0]

    for prox in ordenados[1:]:
        if prox.valor <= escolhido.valor:
            # próxima opção (menos completa) nem sequer tem valor maior:
            # não há motivo algum para trocar.
            continue
        # perda percentual de valor ao ficar com a opção 'escolhido' em vez de 'prox'
        perda_relativa = 1.0 - (escolhido.valor / prox.valor)
        if perda_relativa > threshold:
            # a opção mais completa está perdendo valor demais -> troca
            escolhido = prox
        # senão: mantém o mais completo (perda tolerável)

    return escolhido
