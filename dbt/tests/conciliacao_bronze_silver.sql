-- Nenhuma linha some: bronze = silver + quarentena + duplicatas, arquivo por arquivo,
-- e a contagem da bronze é a registrada na carga.
with bronze as (
    select arquivo_url, count(*) as linhas
    from {{ source('bronze', 'precos_brutos') }}
    group by arquivo_url
),

silver as (
    select arquivo_url, count(*) as linhas from {{ ref('silver_precos') }} group by arquivo_url
),

quarentena as (
    select arquivo_url, count(*) as linhas from {{ ref('quarentena_precos') }} group by arquivo_url
),

duplicatas as (
    select arquivo_url, count(*) as linhas
    from {{ ref('int_precos_classificados') }}
    where situacao = 'duplicata'
    group by arquivo_url
)

select a.url, a.linhas as declaradas, b.linhas as bronze
from {{ source('bronze', 'arquivos') }} as a
full join bronze as b on a.url = b.arquivo_url
left join silver as s on a.url = s.arquivo_url
left join quarentena as q on a.url = q.arquivo_url
left join duplicatas as d on a.url = d.arquivo_url
where
    a.linhas is distinct from b.linhas
    or b.linhas
    <> coalesce(s.linhas, 0) + coalesce(q.linhas, 0) + coalesce(d.linhas, 0)
