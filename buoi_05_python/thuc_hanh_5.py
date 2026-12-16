unit_price = {
    'A01': 120000,
    'A02': 350000,
    'A03': 80000,
}
sold_skus = ['A01', 'A02', 'A01', 'A99', 'A03', 'A01', 'A99']

counts    = {}       # số lượt bán của từng mã hợp lệ
total_rev = 0        # tổng doanh thu
unknown   = set()    # các mã không có trong bảng giá

for sku in sold_skus:
    if sku in unit_price:
        counts[sku] = counts.get(sku, 0) + 1    # chưa có mã thì bắt đầu từ 0
        total_rev   = total_rev + unit_price[sku]
    else:
        unknown.add(sku)

print('counts    =', counts)
print(f'total_rev = {total_rev:,} VND')
print('unknown   =', unknown)