sales = [
    {'city': 'Ha Noi',  'status': 'PAID',      'amount': 500000},
    {'city': 'TP HCM',  'status': 'PAID',      'amount': 800000},
    {'city': 'Ha Noi',  'status': 'CANCELLED', 'amount': 300000},
    {'city': 'Ha Noi',  'status': 'PAID',      'amount': 400000},
    {'city': 'Da Nang', 'status': 'PAID',      'amount': 800000},
]

city_rev = {}

# Nhiệm vụ 1: cộng dồn doanh thu các đơn PAID theo thành phố
for r in sales:
    if r['status'] == 'PAID':
        city_rev[r['city']] = city_rev.get(r['city'], 0) + r['amount']

# Nhiệm vụ 2: tìm thành phố cao nhất, 1 lượt duyệt, không sắp xếp
best_city = ''
best_rev  = -1

for city, rev in city_rev.items():
    if rev > best_rev:
        best_city = city
        best_rev  = rev
    elif rev == best_rev:
        if city < best_city:
            best_city = city

print('city_rev =', city_rev)
print(f'Cao nhat : {best_city} ({best_rev:,} VND)')