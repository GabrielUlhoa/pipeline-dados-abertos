-- Nenhuma linha some: bronze = silver + quarentena + duplicatas, arquivo por arquivo,
-- e a contagem da bronze é a registrada na carga.
with bronze as (
    select arquivo_id, count(*) as linhas
    from {{ source('bronze', 'precos_brutos') }}
    group by arquivo_id
),

silver as (
    select arquivo_id, count(*) as linhas from {{ ref('silver_precos') }} group by arquivo_id
),

quarentena as (
    select arquivo_id, count(*) as linhas from {{ ref('quarentena_precos') }} group by arquivo_id
),

duplicatas as (
    select arquivo_id, count(*) as linhas
    from {{ ref('int_precos_classificados') }}
    where situacao = 'duplicata'
    group by arquivo_id
)

select a.arquivo_id, a.linhas as declaradas, b.linhas as bronze
from {{ source('bronze', 'arquivos') }} as a
full join bronze as b on a.arquivo_id = b.arquivo_id
left join silver as s on a.arquivo_id = s.arquivo_id
left join quarentena as q on a.arquivo_id = q.arquivo_id
left join duplicatas as d on a.arquivo_id = d.arquivo_id
where
    a.linhas is distinct from b.linhas
    or b.linhas
    <> coalesce(s.linhas, 0) + coalesce(q.linhas, 0) + coalesce(d.linhas, 0)
