"""
Script để test API đăng ký trực tiếp
"""
import requests
import json

API_BASE_URL = "http://127.0.0.1:8000/api/v1"

def test_register():
    """Test đăng ký user mới"""
    url = f"{API_BASE_URL}/auth/register"
    
    # Test data
    test_data = {
        "email": f"test_{hash('test')}@example.com",  # Unique email
        "password": "password123",
        "full_name": "Test User",
        "phone": "0123456789",
        "organization": "Test Org",
        "department": "Test Dept"
    }
    
    print("=" * 50)
    print("Testing Registration API")
    print("=" * 50)
    print(f"URL: {url}")
    print(f"Data: {json.dumps(test_data, indent=2)}")
    print("-" * 50)
    
    try:
        response = requests.post(url, json=test_data, timeout=30)
        
        print(f"Status Code: {response.status_code}")
        print(f"Response Headers: {dict(response.headers)}")
        
        try:
            response_data = response.json()
            print(f"Response Data: {json.dumps(response_data, indent=2, ensure_ascii=False)}")
        except:
            print(f"Response Text: {response.text}")
        
        if response.status_code == 201:
            print("\n✅ Đăng ký thành công!")
        else:
            print(f"\n❌ Đăng ký thất bại với status code: {response.status_code}")
            
    except requests.exceptions.ConnectionError:
        print("\n❌ Không thể kết nối đến server!")
        print("   Hãy đảm bảo backend đang chạy tại http://127.0.0.1:8000")
    except requests.exceptions.Timeout:
        print("\n❌ Request timeout!")
    except Exception as e:
        print(f"\n❌ Lỗi: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_register()
