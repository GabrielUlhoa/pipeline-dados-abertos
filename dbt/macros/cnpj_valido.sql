{#- Confere o formato e os dois dígitos verificadores, sem pontuação. Aceita o CNPJ alfanumérico:
    cada caractere vale seu código ASCII menos 48, o que para dígitos é o próprio dígito. -#}
{% macro cnpj_valido(coluna) -%}
    (
        regexp_full_match({{ coluna }}, '[A-Z0-9]{12}\d{2}')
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
            (ascii(substr({{ coluna }}, {{ loop.index }}, 1)) - 48) * {{ peso }}
            {%- if not loop.last %} + {% endif -%}
        {%- endfor -%}
        )
    {%- endset -%}
    (case when {{ soma }} % 11 < 2 then 0 else 11 - {{ soma }} % 11 end)
{%- endmacro %}
