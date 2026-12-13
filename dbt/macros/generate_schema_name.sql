{#
    dbt's default behaviour here is to append, not to replace. A model configured with
    schema "olist_marts", built against a target whose schema is "olist_staging", lands
    in "olist_staging_olist_marts". That default is deliberate and it is right for the
    case it was written for: several people building into one project at once, each in
    their own prefixed sandbox, colliding with nobody.

    It is wrong for this project. Terraform creates exactly two datasets and dbt has no
    permission to create a third, so the appended name names nothing. dbt would ask
    BigQuery for a dataset that does not exist, ask to create it, and be refused. That
    refusal is correct and the configuration causing it would not be.

    This override takes the configured name literally. A model's dataset is then
    whatever dbt_project.yml says it is, and the target's own schema is only the
    fallback for a model that configures none.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
