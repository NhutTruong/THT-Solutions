# Reputa Demo Checklist

Nguồn chạy & cấu trúc: **`README.md`** (root) và **`docs/ARCHITECTURE.md`**.

## 1) Chay he thong bang 1 lenh

- Windows: chay `demo-one-click.bat`
- Script se:
  - cai dependencies backend/frontend
  - seed du lieu demo vao DB
  - khoi dong backend + frontend

## 2) Tai khoan demo

- Email: `demo@reputa.local`
- Password: `demo123456`

## 3) Bien moi truong khuyen nghi (`backend/.env`)

- `GEMINI_API_KEY=...` (de co AI trend/khuyen nghi chat luong cao)
- `FACEBOOK_COOKIE=...` (de crawl comment Facebook day du hon)
- `FACEBOOK_STORAGE_STATE=...` (uu tien hon COOKIE, on dinh hon khi Facebook chan login wall)
- `YOUTUBE_API_KEY=...` (de lay comment YouTube)
- `PAGE_MONITOR_TARGET_POSTS=30`
- `PAGE_MONITOR_TARGET_COMMENTS=50`

## 4) Kich ban demo nhanh

- `Url Analyzer`:
  - thu Facebook / TikTok / Instagram / YouTube / VnExpress
  - xem tom tat, sentiment, trend, risk
- `Page Monitor`:
  - them fanpage/shop
  - bam `Quet ngay`
  - xem bai viet, comment sentiment, canh bao
- `Dashboard`:
  - da hop nhat News + Page Monitor trong 1 man hinh
- `Alerts`:
  - da hop nhat canh bao theo `topic` va `page_monitor`

## 5) Kiem tra nhanh neu loi

- Backend khong len:
  - mo `start-backend.bat` de xem log chi tiet
- Frontend khong len:
  - mo `start-frontend.bat`
- Khong co du lieu:
  - chay lai `python scripts/seed_demo.py`
- Facebook bi login wall, comment = 0:
  - tao storage state: `python scripts/create_fb_storage_state.py`
  - cap nhat `FACEBOOK_STORAGE_STATE=...` trong `backend/.env`
