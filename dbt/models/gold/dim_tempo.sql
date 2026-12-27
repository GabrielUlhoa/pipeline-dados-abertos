-- Um dia por linha, sem lacunas entre a primeira e a última semana da silver.
with limites as (
    select
        {{ inicio_semana('min(data_coleta)') }} as primeiro,
        {{ inicio_semana('max(data_coleta)') }} + 6 as ultimo
    from {{ ref('silver_precos') }}
),

-- Período coberto pelos arquivos carregados. A pesquisa é feita de segunda a sexta (sábado e
-- domingo são residuais), então a semana está completa se esses cinco dias estão cobertos.
cobertura as (
    select min(inicio) as inicio, max(fim) as fim from {{ source('bronze', 'arquivos') }}
),

dias as (
    select cast(unnest(generate_series(primeiro, ultimo, interval 1 day)) as date) as data
    from limites
)

select
    cast(strftime(data, '%Y%m%d') as integer) as tempo_id,
    data,
    cast(year(data) as integer) as ano,
    cast(case when month(data) <= 6 then 1 else 2 end as integer) as semestre,
    cast(month(data) as integer) as mes,
    strftime(data, '%Y-%m') as ano_mes,
    ['domingo', 'segunda', 'terça', 'quarta', 'quinta', 'sexta', 'sábado'][
        dayofweek(data) + 1
    ] as dia_semana,
    {{ inicio_semana('data') }} as semana_inicio,
    cast({{ inicio_semana('data') }} + 6 as date) as semana_fim,
    {{ inicio_semana('data') }} + 1 >= c.inicio
    and {{ inicio_semana('data') }} + 5 <= c.fim as semana_completa
from dias
cross join cobertura as c
