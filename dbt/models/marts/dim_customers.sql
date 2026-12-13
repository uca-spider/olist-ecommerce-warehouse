-- One row per customer_id, which is the key orders joins on. The grain is deliberate
-- and it is not the grain most people expect from a table called dim_customers: a
-- customer_id is one person on one order. These 99,441 rows hold 96,096 distinct
-- customer_unique_id values, and one of those appears 17 times.
--
-- customer_unique_id is carried as an attribute rather than becoming the grain. A
-- dimension at person level would need a surrogate key, a rule for which city to keep
-- when a person ordered from two, and a fact table that could not join to it directly.
-- Carrying the column means a person level question is a GROUP BY away, and the
-- question of which city they live in is asked by whoever needs the answer.
--
-- There is no join to geolocation here. 157 of 14,994 customer zip prefixes have no
-- geolocation row at all, and the prefixes that do have one have many, so a join needs
-- the one-row-per-prefix decision that stg_geolocation deliberately did not make.

select
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state

from {{ ref('stg_customers') }}
