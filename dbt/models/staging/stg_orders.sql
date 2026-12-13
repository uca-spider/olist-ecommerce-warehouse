-- One row per order, which is also what the raw table holds. This layer is thin here
-- and that is a consequence of where the work was already done: validate.py settled
-- the types and Terraform declared the modes, so there is nothing to cast and nothing
-- to coalesce. Inventing work for it to do would be dishonest.
--
-- What it does do is name every column it passes on, rather than select *. A view over
-- select * silently changes shape when the table underneath gains a column, and the
-- thing that would notice is a mart two layers away.
--
-- The one addition is order_purchase_date. The four dated raw tables are partitioned on
-- a date, and the three children carry it as a column while orders carries only the
-- timestamp it was derived from. Deriving it back here means every staging model in
-- this layer joins and filters on the same column with the same name.

select
    order_id,
    customer_id,
    order_status,
    order_purchase_timestamp,
    date(order_purchase_timestamp) as order_purchase_date,
    order_approved_at,
    order_delivered_carrier_date,
    order_delivered_customer_date,
    order_estimated_delivery_date

from {{ source('raw', 'orders') }}
