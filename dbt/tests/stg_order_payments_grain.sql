-- Passes when no order_id and payment_sequential pair appears twice. See
-- stg_order_items_grain.sql for why these are hand written rather than dbt_utils.

select
    order_id,
    payment_sequential,
    count(*) as rows_for_the_pair

from {{ ref('stg_order_payments') }}
group by order_id, payment_sequential
having count(*) > 1
