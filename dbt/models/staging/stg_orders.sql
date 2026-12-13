-- One row per order, which is also what the raw table holds. This layer is thin here
-- and that is a consequence of where the work was already done: validate.py settled
-- the types and Terraform declared the modes, so there is nothing to coalesce and the
-- one cast it does make is argued for below.
--
-- The timestamps become DATETIME. docs/data_profile.md records the measurement that
-- forces this: the source carries no timezone. The raw tables hold these columns as
-- TIMESTAMP, which is the right choice down there, because loading them unchanged is
-- what keeps a partition's date identical to BigQuery's own DATE() of the column it
-- was derived from. But TIMESTAMP means a moment in UTC, and nothing in the files says
-- these moments are UTC. DATETIME is BigQuery's type for a civil time with no zone,
-- which is exactly what the files hold, so the cast drops a claim and loses no value.
-- DATETIME() defaults to UTC and so reads back the same wall clock that was written.
--
-- No date moves, today or ever. order_purchase_date is DATE(order_purchase_timestamp),
-- and DATE() over a TIMESTAMP defaults to UTC, so it already returned the wall-clock
-- date the CSV holds. What the cast buys is that it can no longer be made to move:
-- DATE() over a DATETIME takes no timezone argument, so DATE(ts, 'America/Sao_Paulo'),
-- which looks like a correction and is not, stops being expressible here. It would
-- push every order placed in the small hours into the day before, and the boundary
-- would not even be constant, because Brazil observed summer time until 2019 and this
-- data ends in 2018.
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
    datetime(order_purchase_timestamp) as order_purchase_timestamp,
    date(order_purchase_timestamp) as order_purchase_date,
    datetime(order_approved_at) as order_approved_at,
    datetime(order_delivered_carrier_date) as order_delivered_carrier_date,
    datetime(order_delivered_customer_date) as order_delivered_customer_date,
    -- Already a DATE in the raw table: the only column in the data with no time of day
    -- in any row, so there is nothing here to carry a zone in the first place.
    order_estimated_delivery_date

from {{ source('raw', 'orders') }}
