-- Tổng doanh thu thuần của bảng tổng hợp phải bằng tổng ở cấp đơn hàng (không nhân / mất dòng khi join).
with order_level as (
    select sum(round(orders.quantity * orders.unit_price_vnd * (1 - orders.discount_rate), 0)) as net_revenue_vnd
    from {{ ref('int_orders_deduped') }} as orders
    left join {{ ref('stg_blacklist_customers') }} as blacklist
        on orders.customer_id = blacklist.customer_id
    where orders.order_date >= date '{{ var("start_date") }}'
      and orders.order_date <  date '{{ var("end_date") }}'
      and orders.order_status = 'PAID'
      and blacklist.customer_id is null
),

mart as (
    select sum(net_revenue_vnd) as net_revenue_vnd
    from {{ ref('fct_daily_category_net_revenue') }}
    where order_date >= date '{{ var("start_date") }}'
      and order_date <  date '{{ var("end_date") }}'
)

select order_level.net_revenue_vnd as order_level_net, mart.net_revenue_vnd as mart_net
from order_level
cross join mart
where order_level.net_revenue_vnd <> mart.net_revenue_vnd
