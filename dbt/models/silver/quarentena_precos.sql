select
    {{ chave(['arquivo_url', 'linha']) }} as rejeicao_id,
    arquivo_url,
    linha,
    motivos[1] as motivo_principal,
    motivos,
    regiao,
    uf,
    municipio,
    cnpj,
    revenda,
    produto,
    unidade,
    bandeira,
    data_coleta_texto,
    valor_venda_texto,
    coletado_em
from {{ ref('int_precos_classificados') }}
where situacao = 'quarentena'
