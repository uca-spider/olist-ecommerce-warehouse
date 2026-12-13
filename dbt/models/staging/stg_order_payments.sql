-- One row per payment instrument used on an order. An order can be paid with several,
-- so the grain is order_id with payment_sequential, and 775 is not the number to expect
-- here: only 1 order has no payment at all.

select
    order_id,
    payment_sequential,
    payment_type,
    payment_installments,
    payment_value,
    order_purchase_date

from {{ source('raw', 'order_payments') }}
