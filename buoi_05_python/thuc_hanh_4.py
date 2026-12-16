raw_scores = [85, -10, 92, 105, 70, 92, -5, 88]

clean_scores = []       # điểm hợp lệ, không trùng, giữ thứ tự ban đầu
seen         = set()    # các điểm đã gặp, dùng để kiểm tra trùng

# Nhiệm vụ 1: lọc điểm
for score in raw_scores:
    if score < 0 or score > 100:
        continue
    if score in seen:
        continue
    seen.add(score)
    clean_scores.append(score)

# Nhiệm vụ 2: sorted() tạo list mới, clean_scores và raw_scores giữ nguyên
sorted_scores = sorted(clean_scores, reverse=True)
top3          = sorted_scores[:3]

print('clean_scores =', clean_scores)
print('top3         =', top3)
print('raw_scores   =', raw_scores)