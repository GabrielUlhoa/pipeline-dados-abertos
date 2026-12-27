select
    {{ chave(['cnpj', 'produto', 'data_coleta']) }} as preco_id,
    data_coleta,
    regiao,
    uf,
    municipio,
    cnpj,
    revenda,
    rua,
    numero,
    complemento,
    bairro,
    cep,
    segmento,
    bandeira,
    produto,
    unidade,
    preco_venda,
    preco_compra,
    arquivo_url,
    linha,
    coletado_em
from {{ ref('int_precos_classificados') }}
where situacao = 'valido'
