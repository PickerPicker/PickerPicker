import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import type { AdminPlayer, AdminPlayerRecord } from '../../types/admin'
import {
  deletePlayer,
  getPlayer,
  resetPlayerPin,
  setPlayerActive,
  updatePlayerRecord,
} from '../../services/adminApi'

interface Props {
  playerId: number
  onBack: () => void
}

const RECORD_FIELDS: { key: keyof AdminPlayerRecord; label: string }[] = [
  { key: 'best_score', label: '최고 점수' },
  { key: 'best_stage', label: '최고 스테이지' },
  { key: 'best_combo', label: '최고 콤보' },
  { key: 'play_count', label: '플레이 횟수' },
]

export function PlayerDetailPage({ playerId, onBack }: Props) {
  const {
    data: player,
    error,
    isPending,
  } = useQuery({
    queryKey: ['adminPlayer', playerId],
    queryFn: () => getPlayer(playerId),
    // 입력칸 초깃값이 되므로 이전에 열었을 때의 캐시를 쓰지 않는다
    gcTime: 0,
  })

  return (
    <div className="max-w-2xl mx-auto">
      <button className="btn btn-ghost btn-sm mb-4" onClick={onBack}>
        ← 목록으로
      </button>
      {isPending && <span className="loading loading-spinner" aria-label="불러오는 중" />}
      {error && <div className="alert alert-error">{error.message}</div>}
      {player && <PlayerDetail player={player} onDeleted={onBack} />}
    </div>
  )
}

function PlayerDetail({ player, onDeleted }: { player: AdminPlayer; onDeleted: () => void }) {
  const queryClient = useQueryClient()
  const [record, setRecord] = useState<Record<keyof AdminPlayerRecord, string>>({
    best_score: String(player.best_score),
    best_stage: String(player.best_stage),
    best_combo: String(player.best_combo),
    play_count: String(player.play_count),
  })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [temporaryPin, setTemporaryPin] = useState('')
  const [confirmNickname, setConfirmNickname] = useState('')

  const run = async (action: () => Promise<void>) => {
    setError('')
    setBusy(true)
    try {
      await action()
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const show = (updated: AdminPlayer) => {
    queryClient.setQueryData(['adminPlayer', player.id], updated)
  }

  const handleSave = (e: React.FormEvent) => {
    e.preventDefault()
    void run(async () => {
      show(
        await updatePlayerRecord(player.id, {
          best_score: Number(record.best_score),
          best_stage: Number(record.best_stage),
          best_combo: Number(record.best_combo),
          play_count: Number(record.play_count),
        }),
      )
    })
  }

  const handleToggleActive = () => {
    if (
      player.is_active &&
      !confirm(`"${player.nickname}" 비활성화? 로그인이 막히고 랭킹에서 사라집니다.`)
    )
      return
    void run(async () => show(await setPlayerActive(player.id, !player.is_active)))
  }

  const handleResetPin = () => {
    if (!confirm(`"${player.nickname}" PIN 초기화? 지금 PIN은 못 쓰게 되고 로그아웃됩니다.`)) return
    void run(async () => setTemporaryPin(await resetPlayerPin(player.id)))
  }

  const handleDelete = () => {
    void run(async () => {
      await deletePlayer(player.id, confirmNickname)
      onDeleted()
    })
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 flex-wrap">
        <h2 className="text-xl font-bold">{player.nickname}</h2>
        <span className={`badge ${player.is_active ? 'badge-success' : ''}`}>
          {player.is_active ? '활성' : '비활성'}
        </span>
        <span className="text-sm text-base-content/70 ml-auto">ID {player.id}</span>
      </div>
      {player.deactivated_at && (
        <p className="text-sm text-base-content/70">
          비활성화: {new Date(player.deactivated_at).toLocaleString()}
        </p>
      )}
      {error && <div className="alert alert-error">{error}</div>}

      <form className="card bg-base-100 shadow p-4" onSubmit={handleSave}>
        <h3 className="font-bold mb-2">기록 수정</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {RECORD_FIELDS.map(({ key, label }) => (
            <label key={key} className="flex flex-col gap-1 text-sm">
              {label}
              <input
                type="number"
                min={0}
                step={1}
                required
                className="input input-bordered input-sm w-full"
                value={record[key]}
                onChange={(e) => setRecord({ ...record, [key]: e.target.value })}
              />
            </label>
          ))}
        </div>
        <button className="btn btn-primary btn-sm mt-4 self-end" disabled={busy}>
          저장
        </button>
      </form>

      <div className="card bg-base-100 shadow p-4">
        <h3 className="font-bold mb-2">계정</h3>
        <div className="flex gap-2 flex-wrap">
          <button className="btn btn-sm" disabled={busy} onClick={handleToggleActive}>
            {player.is_active ? '비활성화' : '다시 활성화'}
          </button>
          <button className="btn btn-sm" disabled={busy} onClick={handleResetPin}>
            PIN 초기화
          </button>
        </div>
        {temporaryPin && (
          <div className="alert alert-info mt-3">
            <span>
              임시 PIN은 <b className="font-mono text-lg">{temporaryPin}</b> 입니다. 다시 볼 수
              없으니 지금 플레이어에게 전달하세요.
            </span>
          </div>
        )}
      </div>

      <div className="card bg-base-100 shadow p-4 border border-error">
        <h3 className="font-bold text-error mb-2">영구 삭제</h3>
        <p className="text-sm mb-2">
          기록, 통계, 명예의 전당까지 모두 지워지며 되돌릴 수 없습니다. 삭제하려면 닉네임을 그대로
          입력하세요.
        </p>
        <div className="flex gap-2 flex-wrap">
          <input
            aria-label="삭제할 닉네임 확인"
            className="input input-bordered input-sm"
            placeholder={player.nickname}
            value={confirmNickname}
            onChange={(e) => setConfirmNickname(e.target.value)}
          />
          <button
            className="btn btn-error btn-sm"
            disabled={busy || confirmNickname !== player.nickname}
            onClick={handleDelete}
          >
            영구 삭제
          </button>
        </div>
      </div>
    </div>
  )
}
