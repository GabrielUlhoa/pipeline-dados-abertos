select
    {{ chave(['produto']) }} as produto_id,
    produto,
    segmento,
    unidade
from {{ ref('produtos') }}
