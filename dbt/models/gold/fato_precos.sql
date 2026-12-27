-- Grão: um preço por posto, produto e dia de coleta.
with precos as (
    select
        *,
        median(preco_venda) over (
            partition by uf, produto, {{ inicio_semana('data_coleta') }}
        ) as mediana_uf_semana
    from {{ ref('silver_precos') }}
)

select
    p.preco_id,
    t.tempo_id,
    d.posto_id,
    l.localidade_id,
    r.produto_id,
    p.preco_venda,
    abs(p.preco_venda / p.mediana_uf_semana - 1)
    > {{ var('desvio_preco_atipico') }} as preco_atipico
from precos as p
left join {{ ref('dim_tempo') }} as t on p.data_coleta = t.data
left join {{ ref('dim_localidade') }} as l on p.uf = l.uf and p.municipio = l.municipio
left join {{ ref('dim_produto') }} as r on p.produto = r.produto
left join {{ ref('dim_posto') }} as d
    on p.cnpj = d.cnpj
    and p.segmento = d.segmento
    and p.data_coleta between d.valido_de and coalesce(d.valido_ate, date '9999-12-31')
