# Como contribuir

Obrigado pelo interesse em contribuir com este projeto. Este guia é
propositalmente curto — o objetivo é reduzir o atrito para a primeira
contribuição, não burocratizar.

## Rodando o ambiente localmente

```bash
git clone https://github.com/SEU_USUARIO/SEU_REPOSITORIO.git
cd SEU_REPOSITORIO
pip install -r requirements.txt -r requirements-pbf.txt   # Linux/macOS
# ou, no Windows sem compilador C/C++:
conda env create -f environment-pbf.yml && conda activate routeopt-pbf

python3 -m pytest tests/ -v   # confirma que tudo passa antes de mexer em nada
```

## Antes de abrir um Pull Request

1. **Rode a suíte de testes** (`python3 -m pytest tests/ -v`) e confirme que
   os 82 testes existentes continuam passando. Nenhum deles depende de rede
   real ou de um arquivo `.osm.pbf` — todos usam mocks ou uma malha viária
   sintética equivalente, então não há motivo para pular essa etapa.
2. **Adicione teste(s) cobrindo a mudança**, sempre que fizer sentido. Cada
   módulo em `routeopt/` tem um `tests/test_<módulo>.py` correspondente — é
   o padrão esperado para qualquer código novo ou alterado.
3. **Rode o script de demo** (`python3 run_demo.py`, se você tiver um
   `.osm.pbf` local) para uma verificação ponta-a-ponta antes de mudanças
   maiores em `routeopt/or_route_generation.py`, `or_mosaic_selection.py`
   ou `seeds.py` — são as peças com mais efeito em cascata sobre o
   resultado final.
4. **Descreva o *porquê*, não só o *o quê*, na mensagem do commit/PR** — este
   projeto tem várias decisões de negócio não-óbvias documentadas em
   `docs/DOCUMENTACAO_TECNICA.md` (ex.: a regra de completude x valor, a
   escolha de custo por km); se sua mudança altera uma dessas premissas,
   atualize a documentação junto.

## Padrão de commits

Sem exigência rígida de formato (ex.: não é obrigatório Conventional
Commits), mas prefira mensagens no imperativo e específicas sobre o
*motivo* da mudança:

```
Corrige diversificação de sementes em bases pequenas (relaxamento progressivo)

Antes, min_sep era abandonado de vez na primeira vez que a exigência inicial
não cabia na área disponível, deixando a maioria das sementes coladas mesmo
quando dava pra espalhar um pouco mais. Isso causava rotas candidatas quase
idênticas e, num caso real, deixou uma equipe sem rota viável.
```

## Reportando bugs / propondo mudanças

Abra uma *issue* descrevendo: o que você esperava que acontecesse, o que
aconteceu de fato, e como reproduzir (se for um bug). Para mudanças de
comportamento do modelo (ex.: mudar a regra de completude x valor, o custo
por km, ou os critérios de diversificação de sementes), inclua o raciocínio
de negócio por trás da mudança — várias dessas regras vieram de uma
interpretação explícita de um enunciado ambíguo (ver seção 4 da
[documentação técnica](docs/DOCUMENTACAO_TECNICA.md)), então mudá-las sem
contexto pode reintroduzir a mesma ambiguidade para o próximo leitor.

## Licença

Ao contribuir, você concorda que sua contribuição será licenciada sob a
mesma licença MIT do projeto (ver [LICENSE](LICENSE)).
