select
    {{ chave(['s.uf', 's.municipio']) }} as localidade_id,
    s.municipio,
    s.uf,
    u.nome_uf,
    u.regiao,
    u.nome_regiao
from (select distinct uf, municipio from {{ ref('silver_precos') }}) as s
inner join {{ ref('ufs') }} as u on s.uf = u.uf
