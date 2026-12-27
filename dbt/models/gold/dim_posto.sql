-- SCD tipo 2: uma versão por período em que o posto manteve bandeira e município.
-- O grão inclui o segmento porque o mesmo CNPJ pode ter uma bandeira nos combustíveis
-- automotivos e outra no GLP. Nome e endereço são tipo 1 (valor mais recente).
with por_dia as (
    select
        cnpj,
        segmento,
        data_coleta,
        max_by(bandeira, preco_id) as bandeira,
        max_by(uf, preco_id) as uf,
        max_by(municipio, preco_id) as municipio
    from {{ ref('silver_precos') }}
    group by cnpj, segmento, data_coleta
),

mudancas as (
    select *
    from por_dia
    qualify
        (bandeira, uf, municipio)
        is distinct from lag((bandeira, uf, municipio)) over (
            partition by cnpj, segmento order by data_coleta
        )
),

cadastro as (
    select
        cnpj,
        max_by(revenda, (data_coleta, preco_id)) as revenda,
        max_by(rua, (data_coleta, preco_id)) as rua,
        max_by(numero, (data_coleta, preco_id)) as numero,
        max_by(bairro, (data_coleta, preco_id)) as bairro,
        max_by(cep, (data_coleta, preco_id)) as cep
    from {{ ref('silver_precos') }}
    group by cnpj
)

select
    {{ chave(['m.cnpj', 'm.segmento', 'm.data_coleta']) }} as posto_id,
    m.cnpj,
    m.segmento,
    c.revenda,
    m.bandeira,
    m.bandeira = 'BRANCA' as bandeira_branca,
    m.uf,
    m.municipio,
    c.rua,
    c.numero,
    c.bairro,
    c.cep,
    m.data_coleta as valido_de,
    cast(lead(m.data_coleta) over versoes - 1 as date) as valido_ate,
    lead(m.data_coleta) over versoes is null as versao_atual
from mudancas as m
inner join cadastro as c on m.cnpj = c.cnpj
window versoes as (partition by m.cnpj, m.segmento order by m.data_coleta)
