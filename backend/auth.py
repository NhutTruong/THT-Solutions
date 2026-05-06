"""
Authentication and authorization
"""
from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User
from backend.schemas import UserOut

# Password hashing:
# - Default: pbkdf2_sha256 (no 72-byte limit)
# - Also accept/verify bcrypt_sha256 and bcrypt for backward compatibility
pwd_context = CryptContext(
    schemes=["pbkdf2_sha256", "bcrypt_sha256", "bcrypt"],
    default="pbkdf2_sha256",
    deprecated="auto",
)

# OAuth2 scheme
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login")



def _truncate_password(password: str, max_bytes: int = 72) -> str:
    """
    Truncate password to max_bytes (bcrypt limit is 72 bytes)
    Handles UTF-8 encoding properly
    """
    if not password:
        return password
    
    # Encode to bytes to check actual byte length
    password_bytes = password.encode('utf-8')
    
    if len(password_bytes) <= max_bytes:
        return password
    
    # Truncate to max_bytes, ensuring we don't break UTF-8 characters
    truncated_bytes = password_bytes[:max_bytes]
    
    # Try to decode, if it fails (broken UTF-8), remove last byte and try again
    while True:
        try:
            return truncated_bytes.decode('utf-8')
        except UnicodeDecodeError:
            truncated_bytes = truncated_bytes[:-1]
            if len(truncated_bytes) == 0:
                return password[:max_bytes]  # Fallback to simple truncation


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify password (supports pbkdf2_sha256, bcrypt_sha256, bcrypt)"""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """
    Hash password using pbkdf2_sha256 (no 72-byte limit issues)
    """
    try:
        return pwd_context.hash(password)
    except Exception as e:
        # Log and rethrow for visibility
        import logging
        logging.getLogger(__name__).error(f"Hash error: {e}")
        raise


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None):
    """Create JWT token"""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.utcnow() + expires_delta
    else:
        expire = datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> User:
    """Get current authenticated user"""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id: int = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return user


def get_current_active_user(
    current_user: User = Depends(get_current_user)
) -> User:
    """Get current active user"""
    if not current_user.is_active:
        raise HTTPException(status_code=400, detail="Inactive user")
    return current_user
