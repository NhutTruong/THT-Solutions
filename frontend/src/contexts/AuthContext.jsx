import { createContext, useState, useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import api from '../services/api'

export const AuthContext = createContext(null)

// Export AuthProvider as default to fix Fast Refresh
function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)
  const navigate = useNavigate()

  useEffect(() => {
    // Check if user is logged in
    const token = localStorage.getItem('token')
    const userData = localStorage.getItem('user')
    
    if (token && userData) {
      try {
        setUser(JSON.parse(userData))
        api.defaults.headers.common['Authorization'] = `Bearer ${token}`
      } catch (error) {
        localStorage.removeItem('token')
        localStorage.removeItem('user')
      }
    }
    setLoading(false)
  }, [])

  const login = async (email, password) => {
    try {
      const response = await api.post('/auth/login', { email, password })
      const { access_token, user: userData } = response.data
      
      localStorage.setItem('token', access_token)
      localStorage.setItem('user', JSON.stringify(userData))
      api.defaults.headers.common['Authorization'] = `Bearer ${access_token}`
      setUser(userData)
      return { success: true }
    } catch (error) {
      return {
        success: false,
        error: error.response?.data?.detail || 'Đăng nhập thất bại'
      }
    }
  }

  const register = async (userData) => {
    try {
      console.log('Registering user:', { email: userData.email })
      const response = await api.post('/auth/register', userData)
      console.log('Register success:', response.data)
      return { success: true, data: response.data }
    } catch (error) {
      console.error('Register error details:', {
        message: error.message,
        response: error.response?.data,
        status: error.response?.status,
        request: error.request ? 'Request sent but no response' : null
      })
      
      // Handle different error types
      let errorMessage = 'Đăng ký thất bại'
      
      if (error.response) {
        // Server responded with error
        if (error.response.data?.detail) {
          errorMessage = error.response.data.detail
        } else if (error.response.data?.message) {
          errorMessage = error.response.data.message
        } else if (typeof error.response.data === 'string') {
          errorMessage = error.response.data
        } else {
          errorMessage = `Lỗi ${error.response.status}: ${JSON.stringify(error.response.data)}`
        }
      } else if (error.request) {
        // Request was made but no response
        errorMessage = 'Không thể kết nối đến server. Vui lòng kiểm tra backend đang chạy và đúng cổng cấu hình.'
      } else if (error.code === 'ECONNABORTED') {
        errorMessage = 'Request timeout. Vui lòng thử lại.'
      } else {
        // Something else happened
        errorMessage = error.message || 'Đăng ký thất bại'
      }
      
      return {
        success: false,
        error: errorMessage
      }
    }
  }

  const logout = () => {
    localStorage.removeItem('token')
    localStorage.removeItem('user')
    delete api.defaults.headers.common['Authorization']
    setUser(null)
    navigate('/login')
  }

  return (
    <AuthContext.Provider value={{ user, login, register, logout, loading }}>
      {children}
    </AuthContext.Provider>
  )
}

export default AuthProvider
