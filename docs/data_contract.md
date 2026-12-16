# Data contract – Gold tables (agreed by all 5 people)

These are the columns Person 2 promises to deliver in Databricks `retail.gold.*`.
Persons 3, 4 and 5 build against them. **Any change = pull request + message in Teams + OK from both sides.**

## gold.sales_summary  (one row per month x category x customer state)
| column | type | meaning |
|---|---|---|
| month | timestamp | first day of the month |
| category | string | product category in English |
| state | string | customer's state (e.g. SP) |
| revenue | double | sum of item prices |
| freight | double | sum of delivery charges |
| orders | long | number of distinct orders |
| items | long | number of items sold |
| avg_order_value | double | revenue / orders |

## gold.customer_analytics  (one row per real customer – input for the ML model)
| column | type | meaning |
|---|---|---|
| customer_unique_id | string | the real customer (one person can have several customer_ids) |
| state | string | customer's state |
| first_order / last_order | timestamp | first and latest purchase |
| recency_days | int | days from last purchase to the last order date in the data |
| num_orders | long | number of orders |
| total_spend | double | total of item prices |
| avg_order_value | double | average order value |
| avg_review_score | double | average review score (1–5) |

## gold.product_performance  (one row per product)
| column | type | meaning |
|---|---|---|
| product_id | string | product |
| category | string | category in English |
| units_sold | long | items sold |
| revenue | double | sum of item prices |
| avg_rating | double | average review score of orders containing it |
| num_reviews | long | number of those reviews |

## gold.inventory_summary  (one row per product)
| column | type | meaning |
|---|---|---|
| product_id | string | product |
| category | string | category in English |
| warehouse | string | SP-01 / RJ-01 / MG-01 |
| stock_on_hand | int | units in stock |
| reorder_level | int | reorder when stock falls to this |
| avg_daily_sales | double | units sold per day over the last 90 days of data |
| days_of_cover | double | stock_on_hand / avg_daily_sales (empty if no recent sales) |
| low_stock_flag | boolean | true when stock_on_hand <= reorder_level |
| updated_ts | timestamp | when the stock level was last updated |
