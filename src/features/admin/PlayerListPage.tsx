import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { listPlayers } from '../../services/adminApi'
import { PlayerDetailPage } from './PlayerDetailPage'

const PAGE_SIZE = 50

const SORT_OPTIONS = [
  { value: '-best_score', label: '점수 높은 순' },
  { value: 'best_score', label: '점수 낮은 순' },
  { value: '-best_combo', label: '콤보 높은 순' },
  { value: '-play_count', label: '플레이 많은 순' },
  { value: '-created_at', label: '최근 가입 순' },
  { value: 'nickname', label: '닉네임 순' },
]

export function PlayerListPage() {
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  const [active, setActive] = useState<boolean | undefined>()
  const [sort, setSort] = useState('-best_score')
  const [page, setPage] = useState(1)
  const [selectedId, setSelectedId] = useState<number | null>(null)

  const { data, error, isPending, refetch } = useQuery({
    queryKey: ['adminPlayers', search, active, sort, page],
    queryFn: () => listPlayers({ search, active, sort, page, size: PAGE_SIZE }),
    placeholderData: keepPreviousData,
  })

  if (selectedId !== null) {
    return (
      <PlayerDetailPage
        playerId={selectedId}
        onBack={() => {
          setSelectedId(null)
          void refetch()
        }}
      />
    )
  }

  const players = data?.items ?? []
  const total = data?.total ?? 0
  const lastPage = Math.max(1, Math.ceil(total / PAGE_SIZE))

  return (
    <div>
      <div className="flex gap-2 mb-4 items-center flex-wrap">
        <form
          className="flex gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            setSearch(input.trim())
            setPage(1)
          }}
        >
          <input
            type="search"
            aria-label="닉네임 검색"
            className="input input-bordered input-sm"
            placeholder="닉네임 검색"
            maxLength={50}
            value={input}
            onChange={(e) => setInput(e.target.value)}
          />
          <button className="btn btn-sm">검색</button>
        </form>
        <select
          aria-label="상태"
          className="select select-bordered select-sm w-auto"
          value={active === undefined ? '' : String(active)}
          onChange={(e) => {
            const v = e.target.value
            setActive(v === '' ? undefined : v === 'true')
            setPage(1)
          }}
        >
          <option value="">전체</option>
          <option value="true">활성</option>
          <option value="false">비활성</option>
        </select>
        <select
          aria-label="정렬"
          className="select select-bordered select-sm w-auto"
          value={sort}
          onChange={(e) => {
            setSort(e.target.value)
            setPage(1)
          }}
        >
          {SORT_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <span className="ml-auto text-sm text-base-content/70">총 {total.toLocaleString()}명</span>
      </div>

      {error && <div className="alert alert-error mb-4">{error.message}</div>}

      <div className="overflow-x-auto">
        <table className="table table-zebra w-full">
          <thead>
            <tr>
              <th>ID</th>
              <th>닉네임</th>
              <th>최고 점수</th>
              <th>스테이지</th>
              <th>콤보</th>
              <th>플레이</th>
              <th>PIN</th>
              <th>상태</th>
              <th>액션</th>
            </tr>
          </thead>
          <tbody>
            {players.map((p) => (
              <tr key={p.id} className={p.is_active ? '' : 'opacity-60'}>
                <td>{p.id}</td>
                <td className="font-bold">{p.nickname}</td>
                <td>{p.best_score.toLocaleString()}</td>
                <td>{p.best_stage}</td>
                <td>{p.best_combo.toLocaleString()}</td>
                <td>{p.play_count.toLocaleString()}</td>
                <td>{p.has_pin ? '설정됨' : '없음'}</td>
                <td>
                  <span className={`badge badge-sm ${p.is_active ? 'badge-success' : ''}`}>
                    {p.is_active ? '활성' : '비활성'}
                  </span>
                </td>
                <td>
                  <button className="btn btn-sm btn-ghost" onClick={() => setSelectedId(p.id)}>
                    관리
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!isPending && !error && players.length === 0 && (
        <p className="text-center text-base-content/60 py-8">조건에 맞는 플레이어가 없습니다.</p>
      )}

      <div className="flex justify-center items-center gap-3 mt-4">
        <button className="btn btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
          이전
        </button>
        <span className="text-sm">
          {page} / {lastPage}
        </span>
        <button
          className="btn btn-sm"
          disabled={page >= lastPage}
          onClick={() => setPage(page + 1)}
        >
          다음
        </button>
      </div>
    </div>
  )
}
