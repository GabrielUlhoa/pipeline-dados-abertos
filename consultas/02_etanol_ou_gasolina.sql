-- Em quais municípios o etanol compensa? Regra prática: até 70% do preço da gasolina.
-- Compara os dois preços no mesmo posto e no mesmo dia, nas últimas 4 semanas completas.
with pares as (
    select
        l.uf,
        l.municipio,
        d.cnpj,
        f.tempo_id,
        max(f.preco_venda) filter (p.produto = 'ETANOL') as etanol,
        max(f.preco_venda) filter (p.produto = 'GASOLINA') as gasolina
    from gold.fato_precos as f
    inner join gold.dim_tempo as t using (tempo_id)
    inner join gold.dim_produto as p using (produto_id)
    inner join gold.dim_localidade as l using (localidade_id)
    inner join gold.dim_posto as d using (posto_id)
    where
        p.produto in ('ETANOL', 'GASOLINA')
        and t.semana_completa
        and t.semana_inicio > (
            select max(t2.semana_inicio) - 28
            from gold.fato_precos as f2
            inner join gold.dim_tempo as t2 using (tempo_id)
            where t2.semana_completa
        )
    group by all
    having etanol is not null and gasolina is not null
)

select
    uf,
    municipio,
    count(distinct cnpj) as postos,
    round(median(etanol), 2) as etanol_mediano,
    round(median(gasolina), 2) as gasolina_mediana,
    round(100 * median(etanol / gasolina), 1) as paridade_pct,
    median(etanol / gasolina) <= 0.70 as etanol_compensa
from pares
group by uf, municipio
having count(distinct cnpj) >= 3
order by paridade_pct, uf, municipio;
