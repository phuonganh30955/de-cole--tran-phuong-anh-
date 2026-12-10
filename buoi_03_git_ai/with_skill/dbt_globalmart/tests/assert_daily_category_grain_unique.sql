-- Mỗi (order_date, product_category) chỉ có 1 dòng.
select order_date, product_category, count(*) as row_count
from {{ ref('fct_daily_category_net_revenue') }}
group by order_date, product_category
having count(*) > 1
