{# Les modèles vont dans le schéma demandé (« analytics »), sans préfixe « public_ ». #}
{% macro generate_schema_name(custom_schema_name, node) -%}
  {{ custom_schema_name or target.schema }}
{%- endmacro %}
