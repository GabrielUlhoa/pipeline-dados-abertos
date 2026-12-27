select s.linhas as silver, f.linhas as fato
from (select count(*) as linhas from {{ ref('silver_precos') }}) as s
cross join (select count(*) as linhas from {{ ref('fato_precos') }}) as f
where s.linhas <> f.linhas
