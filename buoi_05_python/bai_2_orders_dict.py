import time

def xu_ly(orders_dict, blacklist):
    # Bước 1: lọc trùng, mỗi oid chỉ giữ bản ghi có ts mới nhất
    latest = {}

    for r in orders_dict:
        oid = r['oid']
        if oid not in latest:
            latest[oid] = r
        elif r['ts'] > latest[oid]['ts']:
            latest[oid] = r

    # Bước 2: đổi blacklist sang set để mỗi lần tra cứu tốn O(1)
    blacklist_set = set(blacklist)

    q         = {'blacklist': 0, 'inactive': 0, 'invalid_boundary': 0}
    valid_cnt = 0
    total_rev = 0

    # Bước 3: duyệt các bản ghi mới nhất theo đúng thứ tự của sơ đồ, gặp lý do loại đầu tiên thì dừng
    for r in latest.values():
        if r['cid'] in blacklist_set:
            q['blacklist'] = q['blacklist'] + 1
        elif r['status'] != 'PAID':
            continue
        elif r['active'] != 'true':
            q['inactive'] = q['inactive'] + 1
        elif r['qty'] <= 0 or r['disc'] < 0 or r['disc'] > 1:
            q['invalid_boundary'] = q['invalid_boundary'] + 1
        else:
            price_text = r['price'].replace('VND', '')
            price_text = price_text.replace(',', '')
            price_text = price_text.strip()
            price_int  = int(price_text)

            total_rev = total_rev + round(r['qty'] * price_int * (1 - r['disc']))
            valid_cnt = valid_cnt + 1

    return valid_cnt, total_rev, q


# ---------- Chạy trên dữ liệu của slide ----------
orders_dict = [
    {'oid':'O1','ts':'08:00','cid':'C1','active':'true', 'status':'PAID',      'price':'1,000,000 VND','qty':2,'disc':0.10},
    {'oid':'O1','ts':'08:05','cid':'C1','active':'true', 'status':'CANCELLED', 'price':'1,000,000 VND','qty':2,'disc':0.10},
    {'oid':'O2','ts':'08:01','cid':'C2','active':'false','status':'PAID',      'price':'500,000',      'qty':1,'disc':0.00},
    {'oid':'O3','ts':'08:02','cid':'C3','active':'true', 'status':'PAID',      'price':'400000 VND',   'qty':0,'disc':0.05},
    {'oid':'O4','ts':'08:03','cid':'C4','active':'true', 'status':'PAID',      'price':'500,000',      'qty':1,'disc':15.0},
    {'oid':'O5','ts':'08:04','cid':'C9','active':'true', 'status':'PAID',      'price':'300,000 VND',  'qty':1,'disc':0.00},
    {'oid':'O6','ts':'08:06','cid':'C5','active':'true', 'status':'PAID',      'price':' 500,000 VND ','qty':2,'disc':0.10},
]
blacklist = ['C9']

valid_cnt, total_rev, q = xu_ly(orders_dict, blacklist)

print('valid_cnt =', valid_cnt)
print(f'total_rev = {total_rev:,} VND')
print('q         =', q)

# ---------- Đo thời gian ở quy mô 50.000 đơn x 10.000 phần tử chặn ----------
big_orders    = []
big_blacklist = []

for i in range(50000):
    big_orders.append({'oid': 'O' + str(i % 40000), 'ts': '08:' + str(10 + i % 50), 'cid': 'C' + str(i % 20000),
                       'active': 'true', 'status': 'PAID', 'price': '500,000 VND', 'qty': 1, 'disc': 0.1})

for i in range(10000):
    big_blacklist.append('C' + str(i))

start = time.time()
xu_ly(big_orders, big_blacklist)
end   = time.time()

print('thoi gian chay (giay) =', end - start)