"""
Authentication endpoints
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from datetime import timedelta

from backend.database import get_db
from backend.models import User
from backend.schemas import UserCreate, UserLogin, UserOut
from backend.auth import (
    verify_password, get_password_hash, create_access_token,
    get_current_active_user
)
from backend.config import settings

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=UserOut, status_code=201)
async def register(user_data: UserCreate, db: Session = Depends(get_db)):
    """Đăng ký tài khoản mới"""
    import logging
    logger = logging.getLogger(__name__)
    
    try:
        logger.info(f"Register request received for email: {user_data.email}")
        
        # Check if user exists
        existing_user = db.query(User).filter(User.email == user_data.email).first()
        if existing_user:
            logger.warning(f"Email already exists: {user_data.email}")
            raise HTTPException(
                status_code=400,
                detail="Email đã được sử dụng"
            )
        
        logger.info("Creating new user...")
        # Create new user
        new_user = User(
            email=user_data.email,
            hashed_password=get_password_hash(user_data.password),
            full_name=user_data.full_name,
            phone=user_data.phone,
            organization=user_data.organization,
            department=user_data.department
        )
        
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        logger.info(f"User created successfully with ID: {new_user.id}")
        
        # Return using schema - serialize datetime properly
        user_dict = {
            "id": new_user.id,
            "email": new_user.email,
            "full_name": new_user.full_name,
            "phone": new_user.phone,
            "organization": new_user.organization,
            "department": new_user.department,
            "is_active": new_user.is_active,
            "is_admin": getattr(new_user, "is_admin", False),
            "created_at": new_user.created_at.isoformat() if new_user.created_at else None
        }
        
        return UserOut(**user_dict)
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        logger.error(f"Error registering user: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Lỗi khi đăng ký: {str(e)}"
        )


@router.post("/login")
async def login(user_data: UserLogin, db: Session = Depends(get_db)):
    """Đăng nhập"""
    user = db.query(User).filter(User.email == user_data.email).first()
    
    if not user or not verify_password(user_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email hoặc mật khẩu không đúng",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    if not user.is_active:
        raise HTTPException(status_code=400, detail="Tài khoản đã bị vô hiệu hóa")
    
    # Create access token
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": str(user.id)},
        expires_delta=access_token_expires
    )
    
    # Serialize user properly
    user_dict = {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "phone": user.phone,
        "organization": user.organization,
        "department": user.department,
        "is_active": user.is_active,
        "is_admin": getattr(user, "is_admin", False),
        "created_at": user.created_at.isoformat() if user.created_at else None
    }
    
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": user_dict
    }


@router.get("/me", response_model=UserOut)
async def get_current_user_info(
    current_user: User = Depends(get_current_active_user)
):
    """Lấy thông tin user hiện tại"""
    return current_user
