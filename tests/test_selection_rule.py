import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routeopt.selection_rule import Candidato, escolher_por_completude_x_valor


def test_gap_within_threshold_prefers_more_complete():
    # roteiro incompleto vale 1000, roteiro completo vale 850 (-15%, dentro do threshold 20%)
    incompleto = Candidato(item="incompleto", valor=1000.0, completude=0.5)
    completo = Candidato(item="completo", valor=850.0, completude=1.0)
    escolhido = escolher_por_completude_x_valor([incompleto, completo], threshold=0.20)
    assert escolhido.item == "completo"


def test_gap_beyond_threshold_prefers_higher_value():
    # roteiro incompleto vale 1000, roteiro completo vale 700 (-30%, além do threshold 20%)
    incompleto = Candidato(item="incompleto", valor=1000.0, completude=0.5)
    completo = Candidato(item="completo", valor=700.0, completude=1.0)
    escolhido = escolher_por_completude_x_valor([incompleto, completo], threshold=0.20)
    assert escolhido.item == "incompleto"


def test_exact_threshold_boundary_prefers_complete():
    # perda exatamente 20% -> "até 20% menor" ainda prioriza o mais completo
    incompleto = Candidato(item="incompleto", valor=1000.0, completude=0.5)
    completo = Candidato(item="completo", valor=800.0, completude=1.0)  # perda = 20% exatos
    escolhido = escolher_por_completude_x_valor([incompleto, completo], threshold=0.20)
    assert escolhido.item == "completo"


def test_more_complete_and_higher_value_is_trivial_choice():
    pior = Candidato(item="pior", valor=500.0, completude=0.4)
    melhor = Candidato(item="melhor", valor=900.0, completude=1.0)
    escolhido = escolher_por_completude_x_valor([pior, melhor], threshold=0.20)
    assert escolhido.item == "melhor"


def test_chain_of_three_candidates_and_so_on():
    # 'assim por diante': 3 opções, decisão em cadeia da mais completa p/ menos completa
    muito_completo = Candidato(item="muito_completo", valor=300.0, completude=1.0)
    medio = Candidato(item="medio", valor=500.0, completude=0.7)   # +67% vs muito_completo -> troca
    disperso = Candidato(item="disperso", valor=520.0, completude=0.3)  # +4% vs medio -> não troca (<=20%)
    escolhido = escolher_por_completude_x_valor(
        [muito_completo, medio, disperso], threshold=0.20
    )
    assert escolhido.item == "medio"


def test_single_candidate_is_returned_as_is():
    unico = Candidato(item="unico", valor=1.0, completude=0.1)
    assert escolher_por_completude_x_valor([unico]).item == "unico"
