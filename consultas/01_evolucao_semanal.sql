-- Como evoluiu o preço de cada combustível no país, semana a semana?
-- Mediana entre postos, só em semanas completas, com a variação sobre a semana anterior e sobre 52 semanas antes.
with semanal as (
    select
        p.produto,
        p.unidade,
        t.semana_inicio,
        count(distinct d.cnpj) as postos,
        median(f.preco_venda) as preco_mediano
    from gold.fato_precos as f
    inner join gold.dim_tempo as t using (tempo_id)
    inner join gold.dim_produto as p using (produto_id)
    inner join gold.dim_posto as d using (posto_id)
    where t.semana_completa
    group by all
)

select
    a.semana_inicio,
    a.produto,
    a.unidade,
    a.postos,
    round(a.preco_mediano, 2) as preco_mediano,
    round(100 * (a.preco_mediano / s.preco_mediano - 1), 2) as variacao_semana_pct,
    round(100 * (a.preco_mediano / n.preco_mediano - 1), 2) as variacao_ano_pct
from semanal as a
-- Junção por data, e não lag(): uma semana sem pesquisa não pode virar "semana anterior".
left join semanal as s
    on a.produto = s.produto and s.semana_inicio = a.semana_inicio - 7
left join semanal as n
    on a.produto = n.produto and n.semana_inicio = a.semana_inicio - 364
order by a.semana_inicio desc, a.produto;
