-- One row per seller. One seller's city is the string `4482255`, which is the only
-- non-text value in seller_city and loads as what it is. Correcting it would require
-- knowing what it was meant to say.

select
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state

from {{ source('raw', 'sellers') }}
