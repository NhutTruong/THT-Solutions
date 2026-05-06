# 🚀 Hướng dẫn Chạy Frontend

## Bước 1: Cài đặt Dependencies

```bash
cd Reputa-Demo/frontend
npm install
```

**Lưu ý:** Quá trình này có thể mất 2-5 phút

## Bước 2: Đảm bảo Backend đang chạy

Backend phải đang chạy tại: **http://127.0.0.1:8000**

Kiểm tra:
- Mở trình duyệt: http://127.0.0.1:8000/docs
- Nên thấy Swagger UI

## Bước 3: Chạy Frontend

```bash
npm run dev
```

**Kết quả:**
```
  VITE v5.x.x  ready in xxx ms

  ➜  Local:   http://localhost:3000/
```

## Bước 4: Truy cập Frontend

Mở trình duyệt: **http://localhost:3000**

## ✅ Kiểm tra

1. **Trang chủ (Phân tích):**
   - Nhập text vào textarea
   - Click "Phân tích Sắc thái"
   - Xem kết quả

2. **Dashboard:**
   - Click "Dashboard" trong menu
   - Xem thống kê và biểu đồ

## 🐛 Xử lý Lỗi

### Lỗi: "Cannot connect to backend"

**Giải pháp:**
- Kiểm tra backend đang chạy: http://127.0.0.1:8000/health
- Kiểm tra CORS settings trong backend

### Lỗi: "npm ERR!"

**Giải pháp:**
```bash
rm -rf node_modules package-lock.json
npm install
```

### Lỗi: Port 3000 đã được sử dụng

**Giải pháp:**
- Vite sẽ tự động chọn port khác (3001, 3002, ...)
- Xem terminal để biết port mới

---

**Chúc bạn thành công!** 🎉
