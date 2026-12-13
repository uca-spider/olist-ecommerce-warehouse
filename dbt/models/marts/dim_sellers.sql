-- One row per seller. The same reasoning as dim_customers applies to the missing
-- geolocation join: 7 of 2,246 seller zip prefixes have no geolocation row.

select
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state

from {{ ref('stg_sellers') }}
