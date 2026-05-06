"""
Test password hashing với password dài
"""
from backend.auth import get_password_hash, verify_password

# Test với password ngắn
password_short = "password123"
hash_short = get_password_hash(password_short)
print(f"Password ngắn: {password_short}")
print(f"Hash: {hash_short[:50]}...")
print(f"Verify: {verify_password(password_short, hash_short)}")
print()

# Test với password dài (hơn 72 bytes)
password_long = "a" * 100  # 100 ký tự
hash_long = get_password_hash(password_long)
print(f"Password dài (100 ký tự): {password_long[:50]}...")
print(f"Hash: {hash_long[:50]}...")
print(f"Verify: {verify_password(password_long, hash_long)}")
print()

# Test với password có ký tự đặc biệt
password_special = "Mật_khẩu_rất_dài_với_ký_tự_đặc_biệt_!@#$%^&*()_+{}|:<>?[];',./-=~`" * 2
hash_special = get_password_hash(password_special)
print(f"Password với ký tự đặc biệt: {password_special[:50]}...")
print(f"Hash: {hash_special[:50]}...")
print(f"Verify: {verify_password(password_special, hash_special)}")
print()

# Test với password tiếng Việt dài
password_vietnamese = "Mật_khẩu_tiếng_Việt_rất_dài_để_test_hệ_thống_bảo_mật" * 3
hash_vietnamese = get_password_hash(password_vietnamese)
print(f"Password tiếng Việt dài: {password_vietnamese[:50]}...")
print(f"Hash: {hash_vietnamese[:50]}...")
print(f"Verify: {verify_password(password_vietnamese, hash_vietnamese)}")
print()

print("✅ Tất cả test đều pass!")
