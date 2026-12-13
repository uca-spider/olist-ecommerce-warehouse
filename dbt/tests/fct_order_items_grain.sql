-- Passes when no order_id and order_item_id pair appears twice in the fact table. The
-- same pair is already tested on stg_order_items; this one checks that the join to
-- orders did not duplicate anything, which is the failure mode a fact table at item
-- grain actually has.

select
    order_id,
    order_item_id,
    count(*) as rows_for_the_pair

from {{ ref('fct_order_items') }}
group by order_id, order_item_id
having count(*) > 1
