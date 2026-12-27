-- Os campos vêm da bronze, sem nenhuma padronização: é o que a ANP publicou.
select
    {{ chave(['c.arquivo_id', 'c.linha']) }} as rejeicao_id,
    c.motivos[1] as motivo_principal,
    c.motivos,
    c.coletado_em,
    b.*
from {{ ref('int_precos_classificados') }} as c
inner join {{ source('bronze', 'precos_brutos') }} as b
    on c.arquivo_id = b.arquivo_id and c.linha = b.linha
where c.situacao = 'quarentena'
