amounts = [150000, -50000, 300000, 0, 450000, 9999999, 200000]
limit   = 5000000   # Ngưỡng cảnh báo giao dịch bất thường
total   = 0

for amount in amounts:
    if amount <= 0:
        continue
    elif amount >= limit:
        print(f'Dừng tại chỉ số: {amounts.index(amount)}')
        break
    else:
        total = total + amount

print(f'Tổng tiền giao dịch hợp lệ: {total:,} VND')