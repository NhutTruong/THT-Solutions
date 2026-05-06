from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote


def _parse_cookie_string(raw: str) -> list[dict]:
    cookies: list[dict] = []
    if not raw:
        return cookies
    expires = int((datetime.now(timezone.utc) + timedelta(days=30)).timestamp())
    for chunk in raw.split(";"):
        part = (chunk or "").strip()
        if not part or "=" not in part:
            continue
        name, value = part.split("=", 1)
        n = name.strip()
        v = unquote((value or "").strip())
        if not n:
            continue
        cookies.append(
            {
                "name": n,
                "value": v,
                "domain": ".facebook.com",
                "path": "/",
                "expires": expires,
                "httpOnly": n.lower() in {"xs", "c_user", "fr", "datr", "sb"},
                "secure": True,
                "sameSite": "None",
            }
        )
    return cookies


def _write_storage_state_from_cookie(out_path: Path, cookie_string: str) -> bool:
    import json

    cookies = _parse_cookie_string(cookie_string)
    if not cookies:
        return False
    payload = {
        "cookies": cookies,
        "origins": [],
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return True


def _read_cookie_from_backend_env(root: Path) -> str:
    env_path = root / "backend" / ".env"
    if not env_path.exists():
        return ""
    try:
        for line in env_path.read_text(encoding="utf-8-sig").splitlines():
            raw = (line or "").strip()
            if not raw or raw.startswith("#"):
                continue
            if raw.startswith("FACEBOOK_COOKIE="):
                return raw.split("=", 1)[1].strip()
    except Exception:
        return ""
    return ""


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    default_out = root / "backend" / "facebook_storage_state.json"
    out_path = Path(sys.argv[1]).expanduser() if len(sys.argv) > 1 else default_out
    if not out_path.is_absolute():
        out_path = (root / out_path).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    cookie_from_env = (os.getenv("FACEBOOK_COOKIE") or "").strip() or _read_cookie_from_backend_env(root)
    if cookie_from_env and _write_storage_state_from_cookie(out_path, cookie_from_env):
        print("[OK] Da tao FACEBOOK_STORAGE_STATE tu FACEBOOK_COOKIE.")
        print(f"[OK] Saved: {out_path}")
        print("Cap nhat backend/.env:")
        print(f"FACEBOOK_STORAGE_STATE={out_path}")
        return 0

    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        print(f"[ERROR] Playwright import failed: {exc}")
        print("Install: pip install playwright && playwright install chromium")
        return 1

    print("=== TAO FACEBOOK_STORAGE_STATE ===")
    print("1) Trinh duyet se mo Facebook login")
    print("2) Ban dang nhap thu cong (ke ca 2FA)")
    print("3) Quay lai terminal va nhan Enter de luu state")
    print("")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(locale="vi-VN")
        page = context.new_page()
        page.goto("https://www.facebook.com/", wait_until="domcontentloaded", timeout=120000)
        try:
            input("Sau khi dang nhap Facebook xong, nhan Enter de luu storage_state...")
        except EOFError:
            print("[ERROR] Terminal hien tai khong ho tro input tuong tac.")
            print("Hay chay lenh nay truc tiep tren terminal local cua ban.")
            browser.close()
            return 1
        context.storage_state(path=str(out_path))
        browser.close()

    print("")
    print(f"[OK] Da luu storage state tai: {out_path}")
    print("Cap nhat backend/.env:")
    print(f"FACEBOOK_STORAGE_STATE={out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
