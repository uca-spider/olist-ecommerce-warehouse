-- One row per order, with its children summarised onto it.
--
-- The shape of this model is dictated by a trap. All three child tables have more than
-- one row per order, so joining any of them directly would multiply the order rows and
-- every total computed afterwards would be wrong by a factor nobody would notice.
-- Items and payments are obviously many per order. Reviews are the one that catches
-- people, and the arithmetic says so: the data holds 99,224 reviews, and 768 of the
-- 99,441 orders have no review at all, so 98,673 orders carry 99,224 reviews and at
-- least 551 of them carry more than one. A review is not one per order.
--
-- So each child is aggregated to order grain in its own CTE first, and then left
-- joined. Left, because an order with no children is still an order: 775 have no item,
-- 768 have no review, and 1 has no payment.
--
-- Counts coalesce to zero and money does not. An order with no item rows has zero
-- items, which is a fact. Its total price is not zero reais; it is absent, and a zero
-- there would read as a free order to anyone who did not write this file.

with orders as (

    select * from {{ ref('stg_orders') }}

),

items as (

    select
        order_id,
        count(*) as item_count,
        count(distinct product_id) as product_count,
        count(distinct seller_id) as seller_count,
        sum(price) as items_price,
        sum(freight_value) as freight_value

    from {{ ref('stg_order_items') }}
    group by order_id

),

payments as (

    select
        order_id,
        count(*) as payment_count,
        sum(payment_value) as payment_total,
        max(payment_installments) as max_payment_installments

    from {{ ref('stg_order_payments') }}
    group by order_id

),

reviews as (

    select
        order_id,
        count(*) as review_count,
        avg(review_score) as average_review_score

    from {{ ref('stg_order_reviews') }}
    group by order_id

)

select
    orders.order_id,
    orders.customer_id,
    orders.order_status,

    orders.order_purchase_timestamp,
    orders.order_purchase_date,
    orders.order_approved_at,
    orders.order_delivered_carrier_date,
    orders.order_delivered_customer_date,
    orders.order_estimated_delivery_date,

    -- Days from purchase to the customer's door, and days from purchase to the date
    -- the customer was promised. Both are null for an order that has not been
    -- delivered, and also for the 8 delivered orders that carry no delivery timestamp.
    date_diff(
        date(orders.order_delivered_customer_date), orders.order_purchase_date, day
    ) as days_to_deliver,
    date_diff(
        orders.order_estimated_delivery_date, orders.order_purchase_date, day
    ) as days_promised,

    -- Positive means late. This is the dataset's most useful question: 6,535 of the
    -- 96,476 orders with both dates arrived after the date they were promised, and
    -- 1,292 more arrived during it. Comparing dates rather than a moment against a
    -- date is what separates those two groups; the profiler originally did not, and
    -- reported their sum.
    date_diff(
        date(orders.order_delivered_customer_date),
        orders.order_estimated_delivery_date,
        day
    ) as days_late,
    date(orders.order_delivered_customer_date) > orders.order_estimated_delivery_date
        as is_late,

    coalesce(items.item_count, 0) as item_count,
    coalesce(items.product_count, 0) as product_count,
    coalesce(items.seller_count, 0) as seller_count,
    items.items_price,
    items.freight_value,

    coalesce(payments.payment_count, 0) as payment_count,
    payments.payment_total,
    payments.max_payment_installments,

    coalesce(reviews.review_count, 0) as review_count,
    reviews.average_review_score

from orders
left join items on orders.order_id = items.order_id
left join payments on orders.order_id = payments.order_id
left join reviews on orders.order_id = reviews.order_id
