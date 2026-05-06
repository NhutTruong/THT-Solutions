# 🚀 Hướng dẫn Chạy Frontend Reputa Demo

## ✅ Đã tạo xong Frontend hoàn chỉnh

Frontend đã được tạo với đầy đủ tính năng:

### 📋 Tính năng

1. **Authentication**
   - ✅ Trang Login
   - ✅ Trang Register
   - ✅ JWT token management
   - ✅ Protected routes

2. **Dashboard**
   - ✅ Tổng quan thống kê
   - ✅ Biểu đồ Pie và Bar chart
   - ✅ Thẻ thống kê với gradient
   - ✅ Chọn khoảng thời gian (7/30/90 ngày)
   - ✅ Danh sách chủ đề hàng đầu

3. **Quản lý Topics**
   - ✅ Danh sách chủ đề (grid layout)
   - ✅ Tạo chủ đề mới (Modal)
   - ✅ Chỉnh sửa chủ đề
   - ✅ Xóa chủ đề
   - ✅ Xem tin bài theo chủ đề

4. **Quản lý News**
   - ✅ Danh sách tin bài theo topic
   - ✅ Lọc theo sắc thái, spam, saved
   - ✅ Thay đổi sắc thái
   - ✅ Đánh dấu rác / Ghi nhớ
   - ✅ Xem link nguồn gốc

## 🚀 Cách chạy

### Bước 1: Cài đặt Dependencies

```bash
cd Reputa-Demo/frontend
npm install
```

**Lưu ý:** Quá trình này có thể mất 2-5 phút

### Bước 2: Đảm bảo Backend đang chạy

Backend phải đang chạy tại: **http://127.0.0.1:8000**

Kiểm tra:
- Mở trình duyệt: http://127.0.0.1:8000/docs
- Nên thấy Swagger UI

### Bước 3: Chạy Frontend

```bash
npm run dev
```

**Kết quả:**
```
  VITE v5.x.x  ready in xxx ms

  ➜  Local:   http://localhost:3000/
```

### Bước 4: Truy cập Frontend

Mở trình duyệt: **http://localhost:3000**

## 📝 Sử dụng

### 1. Đăng ký / Đăng nhập

- Truy cập: http://localhost:3000
- Click "Đăng ký" để tạo tài khoản mới
- Hoặc đăng nhập nếu đã có tài khoản

### 2. Dashboard

- Xem tổng quan thống kê
- Chọn khoảng thời gian (7/30/90 ngày)
- Xem biểu đồ và thống kê

### 3. Quản lý Chủ đề

- Click "Chủ đề" trong menu
- Click "+ Tạo chủ đề mới"
- Điền thông tin và lưu
- Click "Xem tin bài" để xem tin của chủ đề

### 4. Quản lý Tin bài

- Từ trang Topics, click "Xem tin bài"
- Lọc theo sắc thái, spam, saved
- Thay đổi sắc thái, đánh dấu rác, ghi nhớ

## 🎨 UI Features

- ✅ Modern admin dashboard style
- ✅ Clean, professional design
- ✅ Responsive (mobile-friendly)
- ✅ Gradient cards
- ✅ Smooth animations
- ✅ Loading states
- ✅ Error handling
- ✅ Modal dialogs
- ✅ Beautiful charts

## 🔌 API Integration

Frontend kết nối với các API:

- `POST /api/v1/auth/login` - Đăng nhập
- `POST /api/v1/auth/register` - Đăng ký
- `GET /api/v1/auth/me` - Lấy thông tin user
- `GET /api/v1/topics` - Lấy danh sách chủ đề
- `POST /api/v1/topics` - Tạo chủ đề
- `PUT /api/v1/topics/{id}` - Cập nhật chủ đề
- `DELETE /api/v1/topics/{id}` - Xóa chủ đề
- `GET /api/v1/news/topics/{id}` - Lấy tin bài
- `PUT /api/v1/news/{id}` - Cập nhật tin bài
- `GET /api/v1/statistics/dashboard` - Thống kê dashboard

## 🐛 Troubleshooting

### Lỗi: "Cannot connect to backend"

**Giải pháp:**
- Kiểm tra backend đang chạy: http://127.0.0.1:8000/health
- Kiểm tra CORS settings trong backend

### Lỗi: "401 Unauthorized"

**Giải pháp:**
- Đăng nhập lại
- Kiểm tra token trong localStorage

### Lỗi: "npm ERR!"

**Giải pháp:**
```bash
rm -rf node_modules package-lock.json
npm install
```

---

**Frontend đã sẵn sàng!** 🎉
