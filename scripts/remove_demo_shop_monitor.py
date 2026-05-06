"""Gỡ mọi MonitoredPage trỏ tới facebook.com/demo.shop (seed cũ) — chạy một lần, không cần seed lại toàn bộ."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import or_

from backend.database import SessionLocal, init_db
from backend.models import MonitoredPage


def main() -> None:
    init_db()
    db = SessionLocal()
    try:
        pages = (
            db.query(MonitoredPage)
            .filter(
                or_(
                    MonitoredPage.normalized_url.ilike("%demo.shop%"),
                    MonitoredPage.url.ilike("%demo.shop%"),
                )
            )
            .all()
        )
        for p in pages:
            db.delete(p)
        db.commit()
        print(f"Đã xóa {len(pages)} nguồn demo.shop khỏi Page Monitor.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
