-- Danh mục sản phẩm. Grain: 1 dòng = 1 product_id (đã test unique ở source).
-- category thô lẫn hoa/thường và khoảng trắng ("  ELECTRONICS ", "sports"), chuẩn hoá về 7 nhóm.
with source as (
    select
        product_id,
        category,
        cost_price_vnd,
        tax_rate
    from {{ source('raw', 'products') }}
)

select
    upper(trim(product_id))                                  as product_id,
    case lower(trim(category))
        when 'electronics'   then 'Electronics'
        when 'groceries'     then 'Groceries'
        when 'home & living' then 'Home & Living'
        when 'books'         then 'Books'
        when 'beauty'        then 'Beauty'
        when 'fashion'       then 'Fashion'
        when 'sports'        then 'Sports'
        else 'Unknown'
    end                                                      as product_category,
    try_cast(cost_price_vnd as bigint)                       as cost_price_vnd,
    try_cast(tax_rate as decimal(9, 4))                      as tax_rate
from source
