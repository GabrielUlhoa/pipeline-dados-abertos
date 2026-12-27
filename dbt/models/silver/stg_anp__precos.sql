{{ config(materialized='view') }}

-- Tipagem e padronização. Nada é descartado aqui: o que não converte vira nulo e o texto
-- original segue adiante para a quarentena.
with bruto as (
    select
        arquivo_id,
        linha,
        nullif(upper(trim(regiao)), '') as regiao,
        nullif(upper(trim(uf)), '') as uf,
        nullif(upper(trim(regexp_replace(municipio, '\s+', ' ', 'g'))), '') as municipio,
        nullif(upper(trim(regexp_replace(revenda, '\s+', ' ', 'g'))), '') as revenda,
        -- O CNPJ pode ter letras nas 12 primeiras posições desde julho de 2026.
        nullif(regexp_replace(upper(cnpj), '[^A-Z0-9]', '', 'g'), '') as cnpj,
        nullif(upper(trim(rua)), '') as rua,
        nullif(upper(trim(numero)), '') as numero,
        nullif(upper(trim(complemento)), '') as complemento,
        nullif(upper(trim(bairro)), '') as bairro,
        nullif(trim(cep), '') as cep,
        nullif(upper(trim(regexp_replace(produto, '\s+', ' ', 'g'))), '') as produto,
        nullif(trim(data_coleta), '') as data_coleta_texto,
        nullif(trim(valor_venda), '') as valor_venda_texto,
        nullif(trim(valor_compra), '') as valor_compra_texto,
        nullif(replace(trim(unidade), 'm3', 'm³'), '') as unidade,
        nullif(upper(trim(regexp_replace(bandeira, '\s+', ' ', 'g'))), '') as bandeira
    from {{ source('bronze', 'precos_brutos') }}
)

select
    * exclude (revenda),
    -- Razão social de empresário individual pode terminar com o CPF do titular, às vezes sem
    -- os zeros à esquerda.
    trim(
        regexp_replace(
            revenda, '\d{3}\.?\d{3}\.?\d{3}-?\d{2}|\d{9,10}\s*$', '[CPF REMOVIDO]', 'g'
        )
    ) as revenda,
    cast(try_strptime(data_coleta_texto, '%d/%m/%Y') as date) as data_coleta,
    -- Só vírgula decimal: um "6.790" ambíguo deve ir para a quarentena, não ser adivinhado.
    case
        when regexp_full_match(valor_venda_texto, '\d+(,\d+)?')
            then try_cast(replace(valor_venda_texto, ',', '.') as decimal(10, 4))
    end as preco_venda,
    case
        when regexp_full_match(valor_compra_texto, '\d+(,\d+)?')
            then try_cast(replace(valor_compra_texto, ',', '.') as decimal(10, 4))
    end as preco_compra
from bruto
