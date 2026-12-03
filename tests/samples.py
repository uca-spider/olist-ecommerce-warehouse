"""Small source files, written from the schema's own column order.

A header built from `table.csv_columns` means adding a column to a table cannot leave
these tests quietly reading the wrong file shape. There is one example row per table,
because `olist load` refuses to start unless every file it needs is there.
"""

from olist_pipeline import schemas

ORDER_ID = "a" * 32
CUSTOMER_ID = "b" * 32
PRODUCT_ID = "c" * 32
SELLER_ID = "d" * 32
REVIEW_ID = "e" * 32

EXAMPLES = {
    "orders": {
        "order_id": ORDER_ID,
        "customer_id": CUSTOMER_ID,
        "order_status": "delivered",
        "order_purchase_timestamp": "2017-05-16 15:05:35",
        "order_approved_at": "2017-05-16 15:22:12",
        "order_delivered_carrier_date": "2017-05-17 11:05:00",
        "order_delivered_customer_date": "2017-05-22 18:21:10",
        "order_estimated_delivery_date": "2017-06-06 00:00:00",
    },
    "order_items": {
        "order_id": ORDER_ID,
        "order_item_id": "1",
        "product_id": PRODUCT_ID,
        "seller_id": SELLER_ID,
        "shipping_limit_date": "2017-05-23 15:05:35",
        "price": "58.90",
        "freight_value": "13.29",
    },
    "order_payments": {
        "order_id": ORDER_ID,
        "payment_sequential": "1",
        "payment_type": "credit_card",
        "payment_installments": "3",
        "payment_value": "72.19",
    },
    "order_reviews": {
        "review_id": REVIEW_ID,
        "order_id": ORDER_ID,
        "review_score": "5",
        "review_comment_title": "",
        "review_comment_message": "",
        "review_creation_date": "2017-05-23 00:00:00",
        "review_answer_timestamp": "2017-05-24 10:11:12",
    },
    "customers": {
        "customer_id": CUSTOMER_ID,
        "customer_unique_id": "f" * 32,
        "customer_zip_code_prefix": "01003",
        "customer_city": "sao paulo",
        "customer_state": "SP",
    },
    "sellers": {
        "seller_id": SELLER_ID,
        "seller_zip_code_prefix": "01003",
        "seller_city": "sao paulo",
        "seller_state": "SP",
    },
    "products": {
        "product_id": PRODUCT_ID,
        "product_category_name": "cama_mesa_banho",
        "product_name_lenght": "40",
        "product_description_lenght": "287",
        "product_photos_qty": "1",
        "product_weight_g": "225",
        "product_length_cm": "16",
        "product_height_cm": "10",
        "product_width_cm": "14",
    },
    "geolocation": {
        "geolocation_zip_code_prefix": "01003",
        "geolocation_lat": "-23.54562128115268",
        "geolocation_lng": "-46.63929204800168",
        "geolocation_city": "sao paulo",
        "geolocation_state": "SP",
    },
    "product_category_name_translation": {
        "product_category_name": "cama_mesa_banho",
        "product_category_name_english": "bed_bath_table",
    },
}


def write_table(data_dir, table_name, *rows):
    """Write one source file, taking its header from the schema itself."""
    table = schemas.table(table_name)
    example = EXAMPLES[table_name]
    lines = [",".join(table.csv_columns)]
    for overrides in rows:
        row = {**example, **overrides}
        lines.append(",".join(row[column] for column in table.csv_columns))
    path = data_dir / table.source_file
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_every_table(data_dir, **rows_per_table):
    """Write all nine files, so a command that reads them all can run.

    A table named in `rows_per_table` gets those rows; the rest get one example row.
    """
    for table in schemas.TABLES:
        rows = rows_per_table.get(table.name, [{}])
        write_table(data_dir, table.name, *rows)
    return data_dir


def order(order_id, purchased):
    """An order whose other timestamps move with its purchase, so no rule refuses it.

    The validator rejects an order approved or delivered before it was purchased, so
    an example row with fixed dates would be quarantined the moment the purchase moves
    to another day, and the tests would be counting the wrong thing.
    """
    return {
        "order_id": order_id,
        "order_purchase_timestamp": purchased,
        "order_approved_at": purchased,
        "order_delivered_carrier_date": purchased,
        "order_delivered_customer_date": purchased,
        "order_estimated_delivery_date": f"{purchased[:10]} 00:00:00",
    }


def item(order_id, item_id="1"):
    return {"order_id": order_id, "order_item_id": item_id}


def payment(order_id, sequential="1"):
    return {"order_id": order_id, "payment_sequential": sequential}


def review(review_id, order_id):
    return {"review_id": review_id, "order_id": order_id}
