-- The item-grain counterpart. Only two measures are reconciled here, and the ones left
-- out are left out for a reason worth knowing: order_count in that model counts distinct
-- orders per category, so an order holding two categories is counted in both rows and
-- the column does not sum to anything. Summing it and demanding 99,441 would be the
-- mistake the model's own header warns against.
--
-- item_count and the delivered money do sum, because an item belongs to exactly one
-- product and therefore to exactly one category row. The inner join to dim_products is
-- what this test is really watching: an item whose product is missing would vanish from
-- every category and the total would come in under 112,650.

with aggregated as (

    select
        sum(item_count) as item_count,
        sum(delivered_item_count) as delivered_item_count,
        sum(delivered_items_price) as delivered_items_price

    from {{ ref('agg_category_performance') }}

),

direct as (

    select
        count(*) as item_count,
        countif(order_status = 'delivered') as delivered_item_count,
        sum(if(order_status = 'delivered', price, null)) as delivered_items_price

    from {{ ref('fct_order_items') }}

)

select
    aggregated.item_count as aggregated_item_count,
    direct.item_count as direct_item_count,
    aggregated.delivered_item_count as aggregated_delivered_item_count,
    direct.delivered_item_count as direct_delivered_item_count,
    aggregated.delivered_items_price as aggregated_delivered_items_price,
    direct.delivered_items_price as direct_delivered_items_price

from aggregated
cross join direct
where aggregated.item_count is distinct from direct.item_count
    or aggregated.delivered_item_count is distinct from direct.delivered_item_count
    or aggregated.delivered_items_price is distinct from direct.delivered_items_price
