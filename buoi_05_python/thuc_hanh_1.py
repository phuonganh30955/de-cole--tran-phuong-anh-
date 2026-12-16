order_id      = 'ORD-01'
is_active_raw = ' false '
status_raw    = ' paid '
price_raw     = ' 1,250,000 VND '
qty           = 2
disc          = 0.15

# Chuẩn hóa: bỏ khoảng trắng hai đầu, thống nhất chữ hoa/thường
is_active = is_active_raw.strip().lower()
status    = status_raw.strip().upper()

# Kiểm tra lần lượt, gặp lỗi đầu tiên thì dừng
if is_active != 'true':
    print('LOAI — sản phẩm ngừng hoạt động')
elif status != 'PAID':
    print('LOAI — đơn hàng chưa thanh toán')
elif qty <= 0:
    print('LOAI — số lượng phải lớn hơn 0')
elif disc < 0 or disc > 1:
    print('LOAI — giảm giá phải nằm trong khoảng 0 đến 1')
else:
    # Làm sạch giá: ' 1,250,000 VND ' -> 1250000
    price_text = price_raw.replace('VND', '')
    price_text = price_text.replace(',', '')
    price_text = price_text.strip()
    price      = int(price_text)

    revenue = round(qty * price * (1 - disc))
    print(f'HOP LE — {revenue:,} VND')
