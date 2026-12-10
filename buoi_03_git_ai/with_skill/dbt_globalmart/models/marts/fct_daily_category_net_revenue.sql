{{
    config(
        materialized='incremental',
        incremental_strategy='append',
        pre_hook="{% if is_incremental() %}
                    delete from {{ this }}
                    where order_date >= date '{{ var(\"start_date\") }}'
                      and order_date <  date '{{ var(\"end_date\") }}'
                  {% endif %}"
    )
}}
-- Doanh thu thuần theo ngày và danh mục sản phẩm cho báo cáo quản trị.
-- Grain: 1 dòng = (order_date, product_category). Nạp lại cả khoảng [start_date, end_date).
--
-- Định nghĩa (khớp ETL Python buoi_03_git_ai/with_skill/etl_with_skill.py):
--   * Chỉ đơn có trạng thái cuối = PAID. REFUNDED / CANCELLED / PENDING không tính.
--   * Loại khách trong blacklist_customers.txt.
--   * Doanh thu gộp = quantity * unit_price; doanh thu thuần = gộp * (1 - discount), chưa gồm thuế.
--   * Giá vốn theo cost_price_vnd hiện tại trong products.csv (không có lịch sử giá vốn).
--   * order_date theo giờ Việt Nam (order_timestamp không kèm múi giờ).

with paid_orders as (
    -- Lọc trước khi join: đúng khoảng ngày, đơn PAID, không thuộc blacklist.
    select
        orders.order_id,
        orders.order_date,
        orders.product_id,
        orders.quantity,
        orders.unit_price_vnd,
        orders.discount_rate
    from {{ ref('int_orders_deduped') }} as orders
    left join {{ ref('stg_blacklist_customers') }} as blacklist
        on orders.customer_id = blacklist.customer_id
    where orders.order_date >= date '{{ var("start_date") }}'
      and orders.order_date <  date '{{ var("end_date") }}'
      and orders.order_status = 'PAID'
      and blacklist.customer_id is null
),

order_lines as (
    -- products có 1 dòng / product_id nên join không nhân dòng (test unique ở source).
    select
        paid_orders.order_id,
        paid_orders.order_date,
        coalesce(products.product_category, 'Unknown')                          as product_category,
        paid_orders.quantity,
        paid_orders.quantity * paid_orders.unit_price_vnd                        as gross_revenue_vnd,
        round(paid_orders.quantity * paid_orders.unit_price_vnd
              * (1 - paid_orders.discount_rate), 0)                              as net_revenue_vnd,
        paid_orders.quantity * products.cost_price_vnd                           as cost_of_goods_vnd
    from paid_orders
    left join {{ ref('stg_products') }} as products
        on paid_orders.product_id = products.product_id
)

select
    order_date,
    product_category,
    count(order_id)                                          as paid_orders,
    sum(quantity)                                            as units_sold,
    sum(gross_revenue_vnd)                                   as gross_revenue_vnd,
    sum(gross_revenue_vnd) - sum(net_revenue_vnd)            as discount_amount_vnd,
    sum(net_revenue_vnd)                                     as net_revenue_vnd,
    sum(cost_of_goods_vnd)                                   as cost_of_goods_vnd,
    sum(net_revenue_vnd) - sum(cost_of_goods_vnd)            as gross_profit_vnd,
    round((sum(net_revenue_vnd) - sum(cost_of_goods_vnd))
          / nullif(sum(net_revenue_vnd), 0), 4)              as gross_margin_rate,
    current_timestamp                                        as loaded_at
from order_lines
group by order_date, product_category
