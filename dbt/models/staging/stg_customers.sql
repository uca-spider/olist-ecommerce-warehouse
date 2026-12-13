-- One row per customer_id, and a customer_id is not a person. These 99,441 rows hold
-- 96,096 distinct customer_unique_id values; 2,997 of them repeat, one 17 times. A
-- customer_id is one person on one order.
--
-- Nothing is collapsed here. Any model that counts customers has to choose which of
-- the two columns it means, and making that choice in the staging layer would hide it.

select
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state

from {{ source('raw', 'customers') }}
