import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
})

http.interceptors.request.use((config) => {
  const token = sessionStorage.getItem('fhl_token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

function buildError(message, code, data, status) {
  const err = new Error(message || '请求失败')
  err.code = code
  err.data = data
  err.status = status
  return err
}

http.interceptors.response.use(
  (response) => {
    const body = response.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code === 0) return body.data
      return Promise.reject(buildError(body.message, body.code, body.data, response.status))
    }
    return body
  },
  (error) => {
    const resp = error.response
    const body = resp?.data
    let message = body?.message
    if (!message) {
      message = error.code === 'ECONNABORTED' ? '请求超时，请重试' : '网络错误，请检查网络连接'
    }
    if (resp?.status === 401 && body?.code === 1001) {
      sessionStorage.removeItem('fhl_token')
      sessionStorage.removeItem('fhl_user')
      const path = window.location.pathname
      if (!path.startsWith('/login') && !path.startsWith('/register')) {
        window.location.href = '/login'
      }
    }
    return Promise.reject(buildError(message, body?.code, body?.data, resp?.status))
  },
)

export default http
