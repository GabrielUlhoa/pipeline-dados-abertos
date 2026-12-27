-- Muita rejeição num arquivo indica mudança de formato na fonte (data, decimal, produto),
-- não erro pontual. Conflito entre arquivos fica de fora: um semestral que revisa preços do
-- mensal é uma situação normal da fonte. Nesse caso o pipeline deve parar antes de atualizar a gold.
select
    arquivo_id,
    count(*) as linhas,
    count(*) filter (situacao = 'quarentena' and motivos <> ['preco_conflitante']) as rejeitadas
from {{ ref('int_precos_classificados') }}
group by arquivo_id
having rejeitadas > {{ var('taxa_maxima_rejeicao') }} * linhas
