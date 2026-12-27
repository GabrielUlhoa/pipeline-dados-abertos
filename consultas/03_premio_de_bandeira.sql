-- Quanto o consumidor paga a mais por uma bandeira em relação ao posto sem bandeira?
-- Compara dentro do mesmo município, semana e produto: a média simples misturaria o efeito
-- da marca com o da região em que ela atua. Período: últimas 26 semanas completas.
with recente as (
    select
        t.semana_inicio,
        f.localidade_id,
        p.produto,
        d.bandeira,
        d.bandeira_branca,
        d.cnpj,
        f.preco_venda
    from gold.fato_precos as f
    inner join gold.dim_tempo as t using (tempo_id)
    inner join gold.dim_produto as p using (produto_id)
    inner join gold.dim_posto as d using (posto_id)
    where
        p.produto in ('GASOLINA', 'ETANOL', 'DIESEL S10')
        and t.semana_completa
        and t.semana_inicio > (
            select max(t2.semana_inicio) - 26 * 7
            from gold.fato_precos as f2
            inner join gold.dim_tempo as t2 using (tempo_id)
            where t2.semana_completa
        )
),

referencia as (
    select semana_inicio, localidade_id, produto, median(preco_venda) as preco_branca
    from recente
    where bandeira_branca
    group by all
    having count(*) >= 2
)

select
    r.produto,
    r.bandeira,
    count(distinct r.cnpj) as postos,
    count(*) as precos,
    round(avg(r.preco_venda - b.preco_branca), 3) as premio_medio_rs,
    round(100 * avg(r.preco_venda / b.preco_branca - 1), 2) as premio_medio_pct
from recente as r
inner join referencia as b using (semana_inicio, localidade_id, produto)
where not r.bandeira_branca
group by r.produto, r.bandeira
having count(distinct r.cnpj) >= 30
order by r.produto, premio_medio_rs desc, r.bandeira;
