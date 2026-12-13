-- A singular test: it passes when the query returns no rows. This one asks whether any
-- order_id and order_item_id pair appears twice, which is the grain stg_order_items
-- claims and the thing `unique` on a column cannot express.
--
-- The usual answer to a composite key is dbt_utils.unique_combination_of_columns. That
-- means a package, a packages.yml and a `dbt deps` step, for three tests that are five
-- lines of SQL each. The package is the right call in a project with twenty of these.
-- Here it would add a dependency to avoid writing a GROUP BY.

select
    order_id,
    order_item_id,
    count(*) as rows_for_the_pair

from {{ ref('stg_order_items') }}
group by order_id, order_item_id
having count(*) > 1
