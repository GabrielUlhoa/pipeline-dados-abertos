-- Muita rejeição num arquivo indica mudança de formato na fonte (data, decimal, produto),
-- não erro pontual. Nesse caso o pipeline deve parar antes de atualizar a gold.
select
    arquivo_url,
    count(*) as linhas,
    count(*) filter (situacao = 'quarentena') as rejeitadas
from {{ ref('int_precos_classificados') }}
group by arquivo_url
having count(*) filter (situacao = 'quarentena') > {{ var('taxa_maxima_rejeicao') }} * count(*)
