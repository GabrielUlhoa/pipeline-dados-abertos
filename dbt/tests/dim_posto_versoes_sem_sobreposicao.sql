select a.posto_id
from {{ ref('dim_posto') }} as a
inner join {{ ref('dim_posto') }} as b
    on a.cnpj = b.cnpj
    and a.segmento = b.segmento
    and a.posto_id <> b.posto_id
    and a.valido_de <= coalesce(b.valido_ate, date '9999-12-31')
    and b.valido_de <= coalesce(a.valido_ate, date '9999-12-31')
