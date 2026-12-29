{# Filtre « championnats nationaux » : la liste vient du backend (var domestic_leagues).
   Liste vide (lancement à la main) : tous les championnats. #}
{% macro domestic_filter(column) -%}
  {%- set leagues = var('domestic_leagues') -%}
  {%- if leagues | length > 0 -%}
    {{ column }} in ({% for l in leagues %}'{{ l }}'{% if not loop.last %}, {% endif %}{% endfor %})
  {%- else -%}
    true
  {%- endif -%}
{%- endmacro %}

{# Vrai si la valeur JSON est un nombre (les booléens sont exclus, comme en Python). #}
{% macro is_number(expr) -%}
  (jsonb_typeof({{ expr }}) = 'number')
{%- endmacro %}
