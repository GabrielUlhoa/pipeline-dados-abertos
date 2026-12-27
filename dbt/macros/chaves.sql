{#- Chaves substitutas determinísticas: o mesmo dado gera sempre a mesma chave. -#}
{% macro chave(colunas) -%}
    md5(concat_ws('|', {% for c in colunas %}cast({{ c }} as varchar){% if not loop.last %}, {% endif %}{% endfor %}))
{%- endmacro %}

{#- A pesquisa da ANP vai de domingo a sábado; date_trunc('week') começaria na segunda. -#}
{% macro inicio_semana(data) -%}
    cast({{ data }} - cast(dayofweek({{ data }}) as integer) as date)
{%- endmacro %}
