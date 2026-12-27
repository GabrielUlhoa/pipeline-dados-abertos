{#- Confere os 14 dígitos e os dois dígitos verificadores. Espera só dígitos. -#}
{% macro cnpj_valido(coluna) -%}
    (
        regexp_full_match({{ coluna }}, '\d{14}')
        and {{ _digito_cnpj(coluna, [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]) }}
            = try_cast(substr({{ coluna }}, 13, 1) as integer)
        and {{ _digito_cnpj(coluna, [6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]) }}
            = try_cast(substr({{ coluna }}, 14, 1) as integer)
    )
{%- endmacro %}

{% macro _digito_cnpj(coluna, pesos) -%}
    {%- set soma -%}
        (
        {%- for peso in pesos -%}
            coalesce(try_cast(substr({{ coluna }}, {{ loop.index }}, 1) as integer), 0) * {{ peso }}
            {%- if not loop.last %} + {% endif -%}
        {%- endfor -%}
        )
    {%- endset -%}
    (case when {{ soma }} % 11 < 2 then 0 else 11 - {{ soma }} % 11 end)
{%- endmacro %}
