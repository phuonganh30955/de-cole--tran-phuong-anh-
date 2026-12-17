order = [
    ['O1', 'true', 'PAID', '1,000,000 VND ', 2, 0.10],
    ['O2', 'false', 'PAID', '500,000', 1, 0.00],
    ['O3', 'true', 'CANCELLED', '400000 VND', 3, 0.05],
]

valid_orders = []
total_revenue = 0

for row in order:
    order_id = row[0]
    active   = row[1]
    status   = row[2]
    price    = row[3]
    qty      = row[4]
    disc     = row[5]

    if active == 'true' and status == 'PAID' and qty > 0 and 0 <= disc <= 1:
        # Làm sạch giá: '      1,000,000 VND ' -> 1000000
        price_text = price.replace('VND', '')
        price_text = price_text.replace(',', '')
        price_text = price_text.strip()
        price_int  = int(price_text)

        revenue = round(qty * price_int * (1 - disc))

        valid_orders.append([order_id, price_int, qty, disc, revenue])
        total_revenue = total_revenue + revenue

print('valid_orders =', valid_orders)
print(f'Tong doanh thu: {total_revenue:,} VND ({len(valid_orders)}/{len(order)} don)')