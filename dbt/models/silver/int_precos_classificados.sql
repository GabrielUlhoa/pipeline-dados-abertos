-- Dá a cada linha da bronze exatamente uma situação: valido, duplicata ou quarentena.
with avaliados as (
    select
        p.*,
        a.tipo as tipo_arquivo,
        a.coletado_em,
        r.segmento,
        case
            when coalesce(
                p.uf, p.municipio, p.cnpj, p.produto, p.data_coleta_texto, p.valor_venda_texto
            ) is null
                then ['linha_vazia']
            else list_filter([
                case when u.uf is null then 'regiao_uf_invalida' end,
                case when p.municipio is null then 'municipio_ausente' end,
                case when p.cnpj is null or not {{ cnpj_valido('p.cnpj') }} then 'cnpj_invalido' end,
                case when p.bandeira is null then 'bandeira_ausente' end,
                case when r.produto is null then 'produto_desconhecido' end,
                case
                    when r.produto is not null and p.unidade is distinct from r.unidade
                        then 'unidade_incompativel'
                end,
                case when p.data_coleta is null then 'data_invalida' end,
                case
                    when p.data_coleta not between a.inicio and a.fim
                        then 'data_fora_do_periodo_do_arquivo'
                end,
                case when p.preco_venda is null then 'preco_invalido' end,
                case
                    when p.preco_venda not between f.preco_minimo and f.preco_maximo
                        then 'preco_fora_da_faixa'
                end
            ], lambda motivo: motivo is not null)
        end as motivos_linha
    from {{ ref('stg_anp__precos') }} as p
    inner join {{ source('bronze', 'arquivos') }} as a on p.arquivo_id = a.arquivo_id
    left join {{ ref('ufs') }} as u on p.uf = u.uf and p.regiao = u.regiao
    left join {{ ref('produtos') }} as r on p.produto = r.produto
    left join {{ ref('faixas_preco') }} as f
        on p.produto = f.produto and p.data_coleta between f.vigente_de and f.vigente_ate
),

-- Mesma chave em mais de um registro: vale o arquivo semestral (consolidado) e, no empate,
-- a coleta mais recente. Só linhas aprovadas nas regras acima concorrem.
ordenados as (
    select
        *,
        row_number() over chave as ordem,
        first_value(preco_venda) over chave as preco_vencedor
    from avaliados
    window chave as (
        partition by cnpj, produto, data_coleta, len(motivos_linha) = 0
        order by
            case tipo_arquivo when 'semestral' then 0 else 1 end,
            coletado_em desc,
            arquivo_id,
            linha
    )
)

select
    * exclude (motivos_linha, ordem, preco_vencedor),
    case
        when len(motivos_linha) > 0 then 'quarentena'
        when ordem = 1 then 'valido'
        when preco_venda = preco_vencedor then 'duplicata'
        else 'quarentena'
    end as situacao,
    case
        when len(motivos_linha) = 0 and ordem > 1 and preco_venda <> preco_vencedor
            then ['preco_conflitante']
        else motivos_linha
    end as motivos
from ordenados
