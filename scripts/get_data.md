# Getting the data

This repo uses the **Olist Brazilian E-Commerce Public Dataset** (about 100k orders, 2016–2018).
Data files are never committed; `data/` is gitignored.

## Download
1. Go to https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce (free Kaggle account needed).
2. Download and unzip the archive.
3. Put these CSVs in `data/raw/` (the archive also has `olist_geolocation_dataset.csv`;
   it isn't used and can be left out):
   - `olist_customers_dataset.csv`
   - `olist_order_items_dataset.csv`
   - `olist_order_payments_dataset.csv`
   - `olist_order_reviews_dataset.csv`
   - `olist_orders_dataset.csv`
   - `olist_products_dataset.csv`
   - `olist_sellers_dataset.csv`
   - `product_category_name_translation.csv`

Or, with the Kaggle CLI configured:
```
kaggle datasets download -d olistbr/brazilian-ecommerce -p data/raw --unzip
```

4. Run `make data` to load them into `data/olist.duckdb`.

## License
The dataset is published by Olist under **CC BY-NC-SA 4.0** (Attribution-NonCommercial-ShareAlike).
It is used here for portfolio and learning purposes only, non-commercially, with credit to Olist.
Any redistributed derivative must carry the same license.

CI never uses this data; Tier 1 tests run on a synthetic fixture built by `tests/fixtures/make_fixture.py`.
