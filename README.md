# Pipeline de dados abertos: preços de combustíveis

Pipeline que coleta, valida e modela a [Série Histórica de Preços de Combustíveis da ANP](https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis), para analisar preços por combustível, município, bandeira e semana.

**Python · DuckDB · dbt · Docker · GitHub Actions · pytest**

Na execução de 27/12/2026, com os 24 meses mais recentes (dez/2024 a nov/2026):

| | |
|---|---|
| Arquivos da ANP | 24 (156 MB baixados) |
| Linhas na bronze | 1.959.320 |
| Preços válidos na silver e no fato | 1.950.206 |
| Linhas em quarentena | 9.114 |
| Postos (CNPJs) e municípios | 14.798 e 425 |
| Testes | 42 no pytest e 69 no dbt |

![Preço mediano por litro, semana a semana](docs/img/evolucao_semanal.png)

## Como rodar

Você precisa só de Docker com o plugin Compose e de cerca de 2 GB livres em disco.

```bash
git clone https://github.com/GabrielUlhoa/pipeline-dados-abertos.git
cd pipeline-dados-abertos
docker compose run --rm --build pipeline
```

Esse comando baixa os arquivos, carrega a bronze, executa o `dbt build` com os testes e mostra um resumo. O banco fica em `data/anp.duckdb`. Para ver as três consultas de negócio:

```bash
docker compose run --rm pipeline consultas
```

Para testar rápido e sem internet (depois de construída a imagem), use a amostra versionada, que grava em `data/amostra/`:

```bash
docker compose run --rm --build pipeline --amostra
docker compose run --rm pipeline consultas --amostra
```

Se o seu usuário não tem UID 1000 (confira com `id -u`), copie `.env.example` para `.env` e ajuste `HOST_UID` e `HOST_GID`.

### Outras opções

| Comando | O que faz |
|---|---|
| `docker compose run --rm pipeline ingerir` | Só baixa arquivos novos ou alterados |
| `docker compose run --rm pipeline carregar` | Só carrega a bronze no DuckDB |
| `docker compose run --rm pipeline transformar` | Só executa o `dbt build` |
| `docker compose run --rm pipeline --forcar` | Baixa tudo de novo e compara o hash |

O período é configurado no `.env` ou na linha de comando:

```bash
ANP_MESES=12 docker compose run --rm pipeline
ANP_PERIODO_INICIO=2023-01 ANP_PERIODO_FIM=2024-12 docker compose run --rm pipeline
```

O período define o que é coletado. Meses já carregados continuam no banco.

### Desenvolvimento

Com Python 3.12:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/pip install --no-deps -e .
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/pytest
```

Fora do Docker, os mesmos comandos ficam em `.venv/bin/anp-pipeline`.

## Arquitetura

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#F3EAD6", "primaryColor": "#F3EAD6", "primaryTextColor": "#2B2118", "primaryBorderColor": "#A37426", "secondaryColor": "#E6D9BC", "tertiaryColor": "#E6D9BC", "lineColor": "#A37426", "textColor": "#2B2118", "edgeLabelBackground": "#E6D9BC", "rowOdd": "#FBF6EA", "rowEven": "#F3EAD6", "fontFamily": "EB Garamond, Georgia, serif"}}}%%
flowchart LR
    ANP[Portal da ANP<br/>CSV e ZIP] -->|HTTP com novas tentativas| B1[Bronze em disco<br/>original + URL, data e hash]
    B1 -->|contrato de esquema| B2[(Bronze no DuckDB<br/>tudo como texto)]
    B2 -->|dbt| S[(Silver<br/>tipada e sem duplicatas)]
    B2 -->|dbt| Q[(Quarentena<br/>rejeitados e motivo)]
    S -->|dbt| G[(Gold<br/>modelo estrela)]
    G --> C[Consultas de negócio]
    classDef fonte fill:#9BB9CE,stroke:#2B2118,color:#2B2118
    classDef camada fill:#2F4C8A,stroke:#C09553,color:#F3EAD6
    classDef alerta fill:#8E1E17,stroke:#C09553,color:#F3EAD6
    classDef ouro fill:#EBD39A,stroke:#A37426,color:#2B2118
    class ANP fonte
    class B1,B2,S camada
    class Q alerta
    class G ouro
```

- **Bronze:** o arquivo original fica intacto em `data/bronze/`, com um `.json` ao lado que guarda URL, data de coleta e SHA-256. Se a ANP revisa um arquivo, a versão antiga é mantida.
- **Silver:** dados tipados e padronizados, um preço por CNPJ, produto e dia.
- **Gold:** `fato_precos` com as dimensões `dim_tempo`, `dim_posto`, `dim_localidade` e `dim_produto`.

### Linhagem

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#F3EAD6", "primaryColor": "#F3EAD6", "primaryTextColor": "#2B2118", "primaryBorderColor": "#A37426", "secondaryColor": "#E6D9BC", "tertiaryColor": "#E6D9BC", "lineColor": "#A37426", "textColor": "#2B2118", "edgeLabelBackground": "#E6D9BC", "rowOdd": "#FBF6EA", "rowEven": "#F3EAD6", "fontFamily": "EB Garamond, Georgia, serif"}}}%%
flowchart LR
    A[bronze.arquivos] --> I
    P[bronze.precos_brutos] --> ST[stg_anp__precos] --> I[int_precos_classificados]
    R[seeds: ufs, produtos, faixas_preco] --> I
    I --> SP[silver_precos]
    I --> QP[quarentena_precos]
    SP --> DT[dim_tempo] --> F[fato_precos]
    SP --> DP[dim_posto] --> F
    SP --> DL[dim_localidade] --> F
    R --> DR[dim_produto] --> F
    SP --> F
    classDef fonte fill:#9BB9CE,stroke:#2B2118,color:#2B2118
    classDef camada fill:#2F4C8A,stroke:#C09553,color:#F3EAD6
    classDef alerta fill:#8E1E17,stroke:#C09553,color:#F3EAD6
    classDef ouro fill:#EBD39A,stroke:#A37426,color:#2B2118
    class A,P,R fonte
    class ST,I,SP camada
    class QP alerta
    class DT,DP,DL,DR,F ouro
```

### Modelo estrela

```mermaid
%%{init: {"theme": "base", "themeVariables": {"background": "#F3EAD6", "primaryColor": "#F3EAD6", "primaryTextColor": "#2B2118", "primaryBorderColor": "#A37426", "secondaryColor": "#E6D9BC", "tertiaryColor": "#E6D9BC", "lineColor": "#A37426", "textColor": "#2B2118", "edgeLabelBackground": "#E6D9BC", "rowOdd": "#FBF6EA", "rowEven": "#F3EAD6", "fontFamily": "EB Garamond, Georgia, serif"}}}%%
erDiagram
    dim_tempo ||--o{ fato_precos : tempo_id
    dim_posto ||--o{ fato_precos : posto_id
    dim_localidade ||--o{ fato_precos : localidade_id
    dim_produto ||--o{ fato_precos : produto_id
    fato_precos {
        varchar preco_id PK
        decimal preco_venda
        boolean preco_atipico
    }
    dim_posto {
        varchar posto_id PK
        varchar cnpj
        varchar segmento
        varchar bandeira
        date valido_de
        date valido_ate
    }
    dim_tempo {
        integer tempo_id PK
        date data
        date semana_inicio
    }
    dim_localidade {
        varchar localidade_id PK
        varchar municipio
        varchar uf
    }
    dim_produto {
        varchar produto_id PK
        varchar produto
        varchar unidade
    }
```

## O que os dados mostram

As consultas estão em [`consultas/`](consultas), e o resultado completo é gravado em `data/relatorios/`.

**1. [Evolução semanal](consultas/01_evolucao_semanal.sql).** Na semana de 22/11/2026, a última completa, o diesel S10 custava R$ 7,20 na mediana, 20,2% acima da mesma semana de 2025. A gasolina subiu 5,0% e o etanol, 2,3%.

**2. [Etanol ou gasolina](consultas/02_etanol_ou_gasolina.sql).** O etanol compensa em 242 dos 398 municípios com pelo menos 3 postos comparáveis. A conta usa os dois preços no mesmo posto e no mesmo dia.

![Percentual de municípios em que o etanol compensa, por UF](docs/img/etanol_compensa.png)

**3. [Prêmio de bandeira](consultas/03_premio_de_bandeira.sql).** Comparada ao posto sem bandeira do mesmo município e da mesma semana, a gasolina custa em média R$ 0,19 a mais na Ipiranga e na Raízen e R$ 0,16 a mais na Vibra. É uma associação, não um efeito causal: ponto, serviços e público também diferem.

![Diferença de preço da gasolina por bandeira](docs/img/premio_bandeira.png)

Os gráficos são gerados por `scripts/gerar_imagens.py` a partir dos CSVs das consultas. As fontes Cinzel e EB Garamond estão em `scripts/fontes/`, sob a licença OFL.

## Qualidade dos dados

O que a fonte tem de irregular e como o pipeline trata:

| Encontrado nos arquivos da ANP | Tratamento |
|---|---|
| Nomes de arquivo sem padrão (`02-cados-abertos-preco-...`, arquivos sem extensão) | O período vem do texto do link na página, não da URL |
| UTF-8 com BOM em geral, mas Windows-1252 em `ca-2021-02.csv` | Encoding detectado por arquivo e registrado na bronze |
| CNPJ com e sem pontuação, unidade `m³` e `m3`, preço com 0 a 2 casas decimais (3 em arquivos antigos) | Padronizados na silver |
| 9.114 linhas vazias no 1º semestre de 2025 | Quarentena, motivo `linha_vazia` |
| Razões sociais com sequência no formato de CPF, às vezes sem o zero inicial | Número removido na silver |

O cabeçalho e o separador (`;`) foram iguais nos 24 arquivos do período e em outros 7 que consultei, de 2004 a 2025. Mesmo assim, o separador é detectado e o cabeçalho é conferido em cada carga.

**Quarentena.** `silver.quarentena_precos` guarda a linha como a ANP publicou, o arquivo de origem e a lista de motivos: linha vazia, região/UF inválida, município ou bandeira ausente, CNPJ com dígito verificador errado, produto desconhecido, unidade incompatível, data inválida ou fora do período do arquivo, preço inválido, fora da faixa ou em conflito com outro registro da mesma chave. As faixas de preço por produto e época estão em [`faixas_preco.csv`](dbt/seeds/faixas_preco.csv).

**O pipeline para, com mensagem clara, quando:**

- falta ou sobra uma coluna, ou uma linha não tem 16 campos;
- a página da ANP não tem mais os links esperados, ou falta um mês dentro do período (para aceitar, `ANP_ACEITAR_LACUNAS=sim`);
- um download falha depois de todas as tentativas;
- mais de 5% das linhas de um arquivo são rejeitadas (sem contar conflitos entre arquivos), sinal de que o formato dos valores mudou;
- algum teste do dbt falha, incluindo o que concilia bronze = silver + quarentena + duplicatas.

Exemplo real da mensagem, com uma coluna renomeada:

```text
O esquema da fonte mudou em 08-dados-abertos-precos-2026-08-glp.csv. Colunas faltando:
['Valor de Venda']. Colunas inesperadas: ['Preco']. Nada deste arquivo foi carregado; [...]
```

**Idempotência.** `test_pipeline_completo` executa tudo duas vezes, a segunda também com download forçado, e compara a contagem e o hash de todas as linhas das 8 tabelas. `test_cli_com_amostra_e_consultas` repete a prova pela linha de comando. `test_mesmo_mes_em_dois_arquivos_nao_duplica` cobre o caso em que o semestral repete, e revisa, meses já coletados.

## Tempo de execução

Medido em 27/12/2026 com um clone novo, pelo Docker, em um AMD Ryzen 3 3200G (4 núcleos), com outros programas em uso:

| Etapa | Primeira execução | Segunda execução |
|---|---:|---:|
| Ingestão (24 arquivos, 156 MB) | 114,7 s | 1,6 s |
| Carga na bronze | 25,1 s | 0,1 s |
| `dbt build` (12 modelos e seeds, 69 testes) | 33,1 s | 26,0 s |
| **Total** | **172,9 s** | **27,7 s** |

Na segunda execução nenhum arquivo foi baixado e as contagens ficaram iguais. O tempo de ingestão depende do portal da ANP, e a construção da imagem não está incluída. Ao final, `data/` ocupava 656 MB: 149 MiB de originais e o banco DuckDB, que cresce a cada reconstrução antes de reaproveitar espaço.

## Decisões técnicas

- **Semestral no meio, mensal nas pontas.** A ANP publica o mesmo dado nos dois formatos. Comparei abril de 2026: 70.078 linhas idênticas. O pipeline usa o semestral quando o semestre inteiro está no período e o mensal nos demais meses.
- **O período identifica o arquivo, não a URL.** A ANP usa nomes irregulares e pode corrigi-los. A chave é tipo, grupo e período (`mensal/glp/2026-08`), e um link renomeado não duplica dados.
- **Detecção de mudança pelo tamanho.** O portal não envia ETag nem Last-Modified e recusa HEAD. O cliente abre a resposta, compara o `Content-Length` com a última coleta e só lê o corpo se mudou. O hash confirma. Para o caso raro de uma revisão com o mesmo tamanho, existe `--forcar`.
- **Ingestão incremental, transformação completa.** Baixar é lento, então só entra o que mudou. A silver e a gold são refeitas inteiras: com 2 milhões de linhas isso leva cerca de um minuto e evita os erros comuns de modelos incrementais.
- **Histórico de bandeira (SCD tipo 2).** No período, 1.143 postos mudaram de bandeira ou de município. `dim_posto` guarda uma versão por período, para que cada preço aponte para a bandeira da época. O grão inclui o segmento, porque um CNPJ pode ser Vibra nos combustíveis e Fogás no GLP.
- **Preço atípico é alerta, não rejeição.** Marquei os 6.803 preços a mais de 30% da mediana da UF na semana. Quase metade (48%) está em São Paulo e Barueri, praças caras. Sem evidência de erro, eles ficam no fato com `preco_atipico = true`.
- **Só semanas completas nas análises.** A semana vai de domingo a sábado, como na pesquisa da ANP. O último mês pode acabar no meio dela (em novembro de 2026, numa segunda-feira), e comparar um dia com uma semana inteira distorce o resultado. `dim_tempo.semana_completa` marca o corte.
- **DuckDB.** O volume cabe com folga em uma máquina e dispensa servidor. O SQL dos modelos usa funções próprias do DuckDB, então migrar para outro banco exigiria adaptação.
- **Sem pacotes do dbt.** Os dois testes genéricos necessários estão no projeto, e o build funciona sem internet.

## Testes e automação

- **CI** ([`ci.yml`](.github/workflows/ci.yml)): lint, pytest e o pipeline completo no Docker, sobre a amostra e com a rede desligada. Não depende do site da ANP.
- **Atualização semanal** ([`atualizacao.yml`](.github/workflows/atualizacao.yml)): entregue **desativada**. Para ativar, descomente as duas linhas de `schedule`.
- **Amostra** ([`sample_data/`](sample_data)): preços reais de 4 municípios, com postos fictícios e defeitos incluídos de propósito.

## Limitações

- A pesquisa da ANP é amostral. Nem todo posto e município aparece em toda semana, e a cobertura varia: a mediana nacional é dos postos pesquisados, sem ponderar por volume vendido.
- Os dados mensais saem com semanas de atraso. O pipeline não usa os arquivos "últimas 4 semanas".
- A fonte não traz código do IBGE. O município é identificado por nome e UF.
- A data de troca de bandeira é a da primeira coleta com a bandeira nova, não a da troca real. Há idas e voltas curtas que parecem ruído de coleta, e elas também geram versões.
- Uma revisão da ANP com exatamente o mesmo tamanho só é percebida com `--forcar`.
- Se um teste da gold falhar, as tabelas da gold já terão sido refeitas. O comando termina com erro, mas não volta à versão anterior.
- O DuckDB aceita um escritor por vez: feche outros programas que estejam com o banco aberto.
- A bronze e o banco locais guardam os dados originais, inclusive razões sociais. Por isso `data/` fica fora do Git.

## Fonte

Agência Nacional do Petróleo, Gás Natural e Biocombustíveis (ANP), dados abertos. Este projeto não tem vínculo com a ANP.
