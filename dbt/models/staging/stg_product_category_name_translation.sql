-- 71 Portuguese category names and their English equivalents. Two categories in
-- products have no row here at all, `pc_gamer` and
-- `portateis_cozinha_e_preparadores_de_alimentos`, so a join from products to this
-- table is a left join or it loses rows. Every translation that exists is used by at
-- least one product.

select
    product_category_name,
    product_category_name_english

from {{ source('raw', 'product_category_name_translation') }}
