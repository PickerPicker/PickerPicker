import type {
  Word,
  AdminUser,
  WordGlobalStat,
  AdminOverview,
  AdminPlayer,
  AdminPlayerPage,
  AdminPlayerRecord,
} from '../types/admin'
import { signatureHeaders } from './authService'

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

const SS_ADMIN_TOKEN_KEY = 'pickerpicker_admin_token'
const SS_ADMIN_TOKEN_USER_KEY = 'pickerpicker_admin_username'
const SS_ADMIN_TOKEN_EXP_KEY = 'pickerpicker_admin_token_expires_at'

function getAdminToken(): string | null {
  const tok = sessionStorage.getItem(SS_ADMIN_TOKEN_KEY)
  const exp = sessionStorage.getItem(SS_ADMIN_TOKEN_EXP_KEY)
  if (!tok || !exp) return null
  if (new Date(exp).getTime() < Date.now()) {
    sessionStorage.removeItem(SS_ADMIN_TOKEN_KEY)
    sessionStorage.removeItem(SS_ADMIN_TOKEN_USER_KEY)
    sessionStorage.removeItem(SS_ADMIN_TOKEN_EXP_KEY)
    return null
  }
  return tok
}

export function getAdminUsername(): string | null {
  if (!getAdminToken()) return null
  return sessionStorage.getItem(SS_ADMIN_TOKEN_USER_KEY)
}

async function adminHeaders(
  method: string,
  url: string,
  body: string,
): Promise<Record<string, string>> {
  const token = getAdminToken()
  return {
    'Content-Type': 'application/json',
    ...(await signatureHeaders(method, url, body)),
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
  }
}

export async function adminFetch(url: string, init: RequestInit = {}): Promise<Response> {
  const method = (init.method ?? 'GET').toUpperCase()
  const body = typeof init.body === 'string' ? init.body : ''
  const headers = await adminHeaders(method, url, body)
  return fetch(url, {
    ...init,
    headers: { ...headers, ...((init.headers as Record<string, string> | undefined) ?? {}) },
  })
}

export async function adminLogin(username: string, password: string): Promise<boolean> {
  const r = await adminFetch(`${BASE_URL}/admin/auth/login`, {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  if (r.status === 429) throw new Error('로그인 시도가 너무 많습니다. 잠시 후 다시 시도해주세요.')
  if (!r.ok) return false
  const data = await r.json()
  sessionStorage.setItem(SS_ADMIN_TOKEN_KEY, data.token)
  sessionStorage.setItem(SS_ADMIN_TOKEN_USER_KEY, username)
  sessionStorage.setItem(SS_ADMIN_TOKEN_EXP_KEY, data.expires_at)
  return true
}

export async function adminLogout(): Promise<void> {
  const tok = getAdminToken()
  if (tok) {
    try {
      await adminFetch(`${BASE_URL}/admin/auth/logout`, { method: 'POST' })
    } catch {
      // 서버 로그아웃 실패해도 로컬 토큰은 아래에서 정리한다
    }
  }
  sessionStorage.removeItem(SS_ADMIN_TOKEN_KEY)
  sessionStorage.removeItem(SS_ADMIN_TOKEN_USER_KEY)
  sessionStorage.removeItem(SS_ADMIN_TOKEN_EXP_KEY)
}

export function isAdminLoggedIn(): boolean {
  return getAdminToken() !== null
}

export async function listWords(params?: {
  difficulty?: number
  is_active?: boolean
}): Promise<Word[]> {
  const q = new URLSearchParams()
  if (params?.difficulty !== undefined) q.set('difficulty', String(params.difficulty))
  if (params?.is_active !== undefined) q.set('is_active', String(params.is_active))
  const r = await adminFetch(`${BASE_URL}/admin/words?${q}`)
  if (!r.ok) throw new Error(`list_words_failed: ${r.status}`)
  return r.json()
}

export async function getWord(id: number): Promise<Word> {
  const r = await adminFetch(`${BASE_URL}/admin/words/${id}`)
  if (!r.ok) throw new Error(`get_word_failed: ${r.status}`)
  return r.json()
}

export async function createWord(payload: Omit<Word, 'id' | 'is_active'>): Promise<Word> {
  const r = await adminFetch(`${BASE_URL}/admin/words`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  if (!r.ok) {
    const detail = await r.text()
    throw new Error(`create_word_failed: ${r.status} ${detail}`)
  }
  return r.json()
}

export async function updateWord(
  id: number,
  payload: Omit<Word, 'id' | 'is_active'>,
): Promise<Word> {
  const r = await adminFetch(`${BASE_URL}/admin/words/${id}`, {
    method: 'PUT',
    body: JSON.stringify(payload),
  })
  if (!r.ok) throw new Error(`update_word_failed: ${r.status}`)
  return r.json()
}

export async function deleteWord(id: number): Promise<void> {
  const r = await adminFetch(`${BASE_URL}/admin/words/${id}`, { method: 'DELETE' })
  if (!r.ok) throw new Error(`delete_word_failed: ${r.status}`)
}

export async function listAdmins(): Promise<AdminUser[]> {
  const r = await adminFetch(`${BASE_URL}/admin/admins`)
  if (!r.ok) throw new Error(`list_admins_failed: ${r.status}`)
  return r.json()
}

export async function createAdmin(username: string, password: string): Promise<AdminUser> {
  const r = await adminFetch(`${BASE_URL}/admin/admins`, {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  if (!r.ok) {
    const detail = await r.text()
    throw new Error(`create_admin_failed: ${r.status} ${detail}`)
  }
  return r.json()
}

export async function globalWordStats(
  sort: 'exposure_desc' | 'accuracy_asc' | 'accuracy_desc' = 'exposure_desc',
): Promise<WordGlobalStat[]> {
  const r = await adminFetch(`${BASE_URL}/admin/stats/words?sort=${sort}&limit=50`)
  if (!r.ok) throw new Error(`stats_words_failed: ${r.status}`)
  return r.json()
}

export async function adminOverview(): Promise<AdminOverview> {
  const r = await adminFetch(`${BASE_URL}/admin/stats/overview`)
  if (!r.ok) throw new Error(`stats_overview_failed: ${r.status}`)
  return r.json()
}

export async function listPlayers(params: {
  search: string
  active?: boolean
  sort: string
  page: number
  size: number
}): Promise<AdminPlayerPage> {
  const q = new URLSearchParams({
    sort: params.sort,
    page: String(params.page),
    size: String(params.size),
  })
  if (params.search) q.set('search', params.search)
  if (params.active !== undefined) q.set('active', String(params.active))
  const r = await adminFetch(`${BASE_URL}/admin/players?${q}`)
  if (!r.ok) throw new Error(`플레이어 목록을 불러오지 못했습니다 (${r.status})`)
  return r.json()
}

export async function getPlayer(id: number): Promise<AdminPlayer> {
  const r = await adminFetch(`${BASE_URL}/admin/players/${id}`)
  if (!r.ok) throw new Error(`플레이어를 불러오지 못했습니다 (${r.status})`)
  return r.json()
}

export async function updatePlayerRecord(
  id: number,
  record: AdminPlayerRecord,
): Promise<AdminPlayer> {
  const r = await adminFetch(`${BASE_URL}/admin/players/${id}`, {
    method: 'PUT',
    body: JSON.stringify(record),
  })
  if (r.status === 422) throw new Error('게임에서 나올 수 없는 값이 있습니다. 숫자를 확인해주세요.')
  if (!r.ok) throw new Error(`기록을 저장하지 못했습니다 (${r.status})`)
  return r.json()
}

export async function setPlayerActive(id: number, active: boolean): Promise<AdminPlayer> {
  const action = active ? 'reactivate' : 'deactivate'
  const r = await adminFetch(`${BASE_URL}/admin/players/${id}/${action}`, { method: 'POST' })
  if (!r.ok) throw new Error(`상태를 바꾸지 못했습니다 (${r.status})`)
  return r.json()
}

/** 임시 PIN을 발급한다. 서버는 원문을 저장하지 않으므로 이 응답에서만 볼 수 있다. */
export async function resetPlayerPin(id: number): Promise<string> {
  const r = await adminFetch(`${BASE_URL}/admin/players/${id}/reset-pin`, { method: 'POST' })
  if (!r.ok) throw new Error(`PIN을 초기화하지 못했습니다 (${r.status})`)
  const data: { temporary_pin: string } = await r.json()
  return data.temporary_pin
}

export async function deletePlayer(id: number, confirmNickname: string): Promise<void> {
  const r = await adminFetch(`${BASE_URL}/admin/players/${id}`, {
    method: 'DELETE',
    // 헤더에는 한글을 그대로 넣을 수 없다
    headers: { 'X-Confirm-Nickname': encodeURIComponent(confirmNickname) },
  })
  if (r.status === 400) throw new Error('닉네임이 일치하지 않습니다.')
  if (!r.ok) throw new Error(`플레이어를 삭제하지 못했습니다 (${r.status})`)
}
