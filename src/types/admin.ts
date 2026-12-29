export interface KeyMappingItem {
  key: 'a' | 's' | 'd' | 'f' | 'j' | 'k' | 'l' | ';'
  syllable: string
  type: 'valid' | 'invalid'
}

export interface Word {
  id: number
  word: string
  difficulty_level: number
  bpm: number
  input_length: number
  valid_syllables: string[]
  invalid_syllables: string[]
  input_syllables: string[]
  key_mapping: KeyMappingItem[]
  fixed_stage: number | null
  is_active: boolean
}

export interface AdminUser {
  id: number
  username: string
  created_at: string
  created_by: number | null
}

export interface WordGlobalStat {
  word_id: number
  word: string
  difficulty_level: number
  total_exposure: number
  accuracy: number
  is_active: boolean
}

export interface AdminOverview {
  total_players: number
  total_sessions: number
  active_word_count: number
  avg_score: number
}

export interface AdminPlayer {
  id: number
  nickname: string
  best_score: number
  best_stage: number
  best_combo: number
  play_count: number
  has_pin: boolean
  is_active: boolean
  deactivated_at: string | null
  created_at: string | null
  updated_at: string | null
}

export interface AdminPlayerPage {
  total: number
  page: number
  size: number
  items: AdminPlayer[]
}

export type AdminPlayerRecord = Pick<
  AdminPlayer,
  'best_score' | 'best_stage' | 'best_combo' | 'play_count'
>
