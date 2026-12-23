import http from './http'

export const authApi = {
  register: (payload) => http.post('/auth/register', payload),
  login: (payload) => http.post('/auth/login', payload),
  logout: () => http.post('/auth/logout'),
  me: () => http.get('/auth/me'),
  changePassword: (payload) => http.post('/auth/change-password', payload),
}

export const roomApi = {
  create: (payload) => http.post('/rooms', payload),
  list: (params) => http.get('/rooms', { params }),
  detail: (id) => http.get(`/rooms/${id}`),
  join: (id) => http.post(`/rooms/${id}/join`),
  leave: (id) => http.post(`/rooms/${id}/leave`),
  update: (id, payload) => http.post(`/rooms/${id}/update`, payload),
  start: (id) => http.post(`/rooms/${id}/start`),
  addBot: (id, payload = {}) => http.post(`/rooms/${id}/add-bot`, payload),
}

export const gameApi = {
  list: (params) => http.get('/games', { params }),
  detail: (id) => http.get(`/games/${id}`),
  submit: (id, payload) => http.post(`/games/${id}/submit`, payload),
  resign: (id, payload) => http.post(`/games/${id}/resign`, payload),
  rematch: (id) => http.post(`/games/${id}/rematch`),
}

export const mistakeApi = {
  list: (params) => http.get('/mistakes', { params }),
  detail: (id) => http.get(`/mistakes/${id}`),
  remove: (id) => http.delete(`/mistakes/${id}`),
  clear: () => http.delete('/mistakes'),
}

export const userApi = {
  profile: () => http.get('/users/profile'),
  statistics: () => http.get('/users/statistics'),
  uploadAvatar: (formData) => http.post('/users/avatar', formData),
  resetAvatar: () => http.delete('/users/avatar'),
}

export const poemApi = {
  search: (params, config = {}) => http.get('/poems/search', { ...config, params }),
  keywords: (params) => http.get('/poems/keywords', { params }),
  keywordLines: (character, params, config = {}) => http.get(`/poems/keyword/${encodeURIComponent(character)}`, { ...config, params }),
  detail: (id) => http.get(`/poems/${id}`),
  mine: (params) => http.get('/poems/mine', { params }),
  create: (payload) => http.post('/poems', payload),
  update: (id, payload) => http.put(`/poems/${id}`, payload),
  remove: (id) => http.delete(`/poems/${id}`),
}
