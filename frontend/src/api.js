import { reactive } from 'vue'

const BASE = import.meta.env.VITE_API_URL || '/api'
export const logoUrl = (v = 0) => BASE + '/public/logo?v=' + v
export const session = reactive({ user: null, token: localStorage.getItem('token'), settings: {} })

async function request(path, { method = 'GET', body, form, raw } = {}) {
  const headers = {}
  if (session.token) headers.Authorization = 'Bearer ' + session.token
  if (body) headers['Content-Type'] = 'application/json'
  const res = await fetch(BASE + path, { method, headers, body: form || (body ? JSON.stringify(body) : undefined) })
  if (res.status === 401 && session.token && !path.startsWith('/auth/login')) {
    logout()
    window.location.href = '/login'
    throw new Error('Session expirée')
  }
  if (!res.ok) {
    let msg = 'Erreur ' + res.status
    try { msg = (await res.json()).error || msg } catch (e) { /* ignore */ }
    throw new Error(msg)
  }
  return raw ? res : res.json()
}

// Les hébergeurs serverless refusent les requêtes > 4,5 Mo : on réduit les grosses photos avant l'envoi.
async function shrink(file, maxPx = 1600) {
  if (!/^image\/(jpeg|png)$/.test(file.type) || file.size < 1_000_000) return file
  try {
    const img = await createImageBitmap(file)
    const r = Math.min(1, maxPx / Math.max(img.width, img.height))
    const c = document.createElement('canvas'); c.width = Math.round(img.width * r); c.height = Math.round(img.height * r)
    c.getContext('2d').drawImage(img, 0, 0, c.width, c.height)
    const blob = await new Promise((res) => c.toBlob(res, file.type, 0.85))
    return blob && blob.size < file.size ? new File([blob], file.name, { type: file.type }) : file
  } catch (e) { return file }
}

export const api = {
  get: (p) => request(p),
  post: (p, body) => request(p, { method: 'POST', body: body || {} }),
  patch: (p, body) => request(p, { method: 'PATCH', body }),
  put: (p, body) => request(p, { method: 'PUT', body }),
  del: (p, body) => request(p, { method: 'DELETE', body }),
  upload: async (p, file) => { const f = new FormData(); f.append('file', await shrink(file)); return request(p, { method: 'POST', form: f }) },
  async download(p, method = 'GET', body) {
    const res = await request(p, { method, body, raw: true })
    const cd = res.headers.get('Content-Disposition') || ''
    const blob = await res.blob()
    // Nom envoyé par le serveur ; à défaut (en-tête illisible), un nom correct avec la bonne extension.
    const ext = { 'application/pdf': 'pdf', 'application/zip': 'zip', 'text/csv': 'csv',
      'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': 'xlsx' }[(blob.type || '').split(';')[0]] || 'pdf'
    const name = (cd.match(/filename="?([^";]+)"?/) || [])[1] || ('document.' + ext)
    const url = URL.createObjectURL(blob)
    const a = Object.assign(document.createElement('a'), { href: url, download: name })
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 4000)
  },
  async blobUrl(p) { return URL.createObjectURL(await (await request(p, { raw: true })).blob()) },
}

export async function login(username, password) {
  const r = await request('/auth/login', { method: 'POST', body: { username, password } })
  session.token = r.token; session.user = r.user
  localStorage.setItem('token', r.token)
}
export function logout() { session.token = null; session.user = null; localStorage.removeItem('token') }
export async function loadSession() {
  if (!session.token) return false
  try { session.user = await api.get('/auth/me'); session.settings = await api.get('/settings'); return true } catch (e) { logout(); return false }
}
export const can = (perm) => !!session.user?.permissions?.includes(perm)

export const money = (n) => new Intl.NumberFormat('fr-FR').format(Math.round(n || 0)) + ' FCFA'
export const date = (d) => (d ? d.slice(8, 10) + '/' + d.slice(5, 7) + '/' + d.slice(0, 4) : '')
export const dateTime = (d) => d ? new Date(d).toLocaleString('fr-FR', { timeZone: 'Africa/Dakar', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : ''
export const STATUS = { free: 'Contribution libre', paid: 'Payé', partial: 'Partiellement payé', unpaid: 'Impayé', pending: 'En attente', cancelled: 'Annulé', active: 'Actif', inactive: 'Inactif', justified: 'Justifié', unjustified: 'Non justifié' }
export const MODE = { scheduled: 'Échéances fixes', flexible: 'Rythme libre' }
export const FREQ = { once: 'Échéance unique', daily: 'Quotidienne', every2days: 'Tous les 2 jours', weekly: 'Hebdomadaire', monthly: 'Mensuelle', yearly: 'Annuelle', custom: 'Calendrier personnalisé' }

// Date/heure actuelle au format du champ datetime-local, fuseau Africa/Dakar
export const nowInput = () => new Intl.DateTimeFormat('sv-SE', { timeZone: 'Africa/Dakar', year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit' }).format(new Date()).replace(' ', 'T')
export const dateTimeSec = (d) => d ? new Date(d).toLocaleString('fr-FR', { timeZone: 'Africa/Dakar', day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit' }) : ''
export const METHODS = ['Espèces', 'Wave', 'Orange Money', 'Free Money', 'Virement', 'Chèque']
