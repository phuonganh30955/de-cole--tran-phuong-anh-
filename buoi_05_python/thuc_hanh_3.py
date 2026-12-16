inventory = [
    ['SP01', 'Chuot',    15,  250000],
    ['SP02', 'Ban phim',  0,  600000],
    ['SP03', 'Man hinh',  4, 3500000],
    ['SP04', 'Tai nghe', 20,  400000],
]

out_of_stock = []     # Yêu cầu 1: mã sản phẩm hết hàng
total_value  = 0      # Yêu cầu 2: tổng giá trị tồn kho
max_value    = -1     # Yêu cầu 3: giá trị tồn kho lớn nhất
max_name     = ''     # Yêu cầu 3: tên sản phẩm tương ứng

for row in inventory:
    sku   = row[0]
    name  = row[1]
    stock = row[2]
    price = row[3]

    value = stock * price

    if stock == 0:
        out_of_stock.append(sku)

    total_value = total_value + value

    if value > max_value:
        max_value = value
        max_name  = name

print('Het hang :', out_of_stock)
print(f'Tong ton  : {total_value:,} VND')
print(f'Lon nhat  : {max_name} ({max_value:,} VND)')