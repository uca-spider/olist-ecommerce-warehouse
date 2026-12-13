-- One row per product, with the English category name joined on.
--
-- The join is a left join because 2 categories in products have no row in the
-- translation table at all: pc_gamer and
-- portateis_cozinha_e_preparadores_de_alimentos. An inner join would silently drop
-- every product in them.
--
-- product_category is then coalesced to the Portuguese name, and that distinction is
-- the point of this model. Two different absences meet here and they should not look
-- the same: a product whose category exists but has no translation still has a
-- category, so it keeps the Portuguese name rather than becoming null; the 610 products
-- with no category at all stay null, because that is a genuine gap. Collapsing both to
-- null would put untranslated products in the same bucket as uncategorised ones.

with products as (

    select * from {{ ref('stg_products') }}

),

translations as (

    select * from {{ ref('stg_product_category_name_translation') }}

)

select
    products.product_id,
    products.product_category_name,
    coalesce(
        translations.product_category_name_english,
        products.product_category_name
    ) as product_category,
    products.product_name_length,
    products.product_description_length,
    products.product_photos_qty,
    products.product_weight_g,
    products.product_length_cm,
    products.product_height_cm,
    products.product_width_cm

from products
left join translations
    on products.product_category_name = translations.product_category_name
