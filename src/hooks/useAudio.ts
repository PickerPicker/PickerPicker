import { useCallback, useEffect, useRef, useState } from 'react'

const STAGE_BGM: Record<number, string> = {
  1: '/audio/bgm_stage3.mp3', // 92 BPM
  2: '/audio/bgm_stage5.mp3', // 113 BPM
  3: '/audio/bgm_stage1.mp3', // 123 BPM
  4: '/audio/bgm_stage4.mp3', // 152 BPM
  5: '/audio/bgm_stage2.mp3', // 161 BPM
}

// MP3 인코더가 항상 추가하는 프리갭 — AudioBufferSourceNode.start() offset으로 건너뜀
const MP3_PREGAP_SEC = 0.026

// 게임 중 즉각 재생이 필요한 SFX만 AudioContext로 프리로드
const SFX_PRELOAD_PATHS = [
  '/audio/sfx_note_hit.mp3',
  '/audio/sfx_note_miss.mp3',
  '/audio/sfx_button.mp3',
  '/audio/sfx_clear.mp3',
  '/audio/sfx_gameover.mp3',
]

const getDifficultyLevel = (stageIndex: number) => Math.floor(stageIndex / 3) + 1

const loadNum = (key: string, fallback: number) => {
  const v = localStorage.getItem(key)
  return v !== null ? Number(v) : fallback
}

export function useAudio() {
  const bgmRef = useRef<HTMLAudioElement | null>(null)
  const currentBgmSrc = useRef<string>('')

  const audioCtxRef = useRef<AudioContext | null>(null)
  const sfxBuffers = useRef<Map<string, AudioBuffer>>(new Map())

  const [bgmVolume, setBgmVolume] = useState(() => loadNum('audio_bgm_vol', 60)) // 0~100
  const [sfxOn, setSfxOn] = useState(() => localStorage.getItem('audio_sfx') !== 'off')

  const [sfxVolume, setSfxVolume] = useState(() => loadNum('audio_sfx_vol', 80)) // 0~100
  const [muted, setMuted] = useState(() => localStorage.getItem('audio_mute') === 'on')

  const bgmVolumeRef = useRef(bgmVolume)
  const sfxOnRef = useRef(sfxOn)
  const sfxVolumeRef = useRef(sfxVolume)
  const mutedRef = useRef(muted)
  useEffect(() => {
    bgmVolumeRef.current = bgmVolume
  }, [bgmVolume])
  useEffect(() => {
    sfxOnRef.current = sfxOn
  }, [sfxOn])

  // 첫 사용자 인터랙션 후 AudioContext 초기화 + SFX 프리디코딩
  const ensureAudioCtx = useCallback(async () => {
    if (audioCtxRef.current) return audioCtxRef.current
    const ctx = new AudioContext()
    audioCtxRef.current = ctx
    await Promise.all(
      SFX_PRELOAD_PATHS.map(async (path) => {
        try {
          const res = await fetch(path)
          const arrayBuf = await res.arrayBuffer()
          const decoded = await ctx.decodeAudioData(arrayBuf)
          sfxBuffers.current.set(path, decoded)
        } catch {
          // 로드 실패 무시 — new Audio() fallback이 처리
        }
      }),
    )
    return ctx
  }, [])

  const stopBgm = useCallback(() => {
    if (bgmRef.current) {
      bgmRef.current.pause()
      bgmRef.current.src = ''
      bgmRef.current = null
      currentBgmSrc.current = ''
    }
  }, [])

  // BGM 로드 후 실제 재생 시작 시점을 Promise로 반환 — 노트 타이머와 싱크 맞춤
  const playBgm = useCallback((src: string, loop = true): Promise<number> => {
    if (bgmVolumeRef.current === 0) return Promise.resolve(Date.now())
    if (currentBgmSrc.current === src) {
      return Promise.resolve(Date.now())
    }
    if (bgmRef.current) {
      bgmRef.current.pause()
      bgmRef.current.src = ''
    }
    const audio = new Audio(src)
    audio.loop = loop
    audio.volume = bgmVolumeRef.current / 100
    audio.muted = mutedRef.current
    bgmRef.current = audio
    currentBgmSrc.current = src

    return new Promise<number>((resolve) => {
      const tryPlay = () => {
        audio.play().catch(() => {
          // autoplay 차단 시 첫 인터랙션에 재시도
          const resume = () => {
            audio.play().catch(() => {})
          }
          document.addEventListener('click', resume, { once: true })
          document.addEventListener('keydown', resume, { once: true })
          document.addEventListener('touchstart', resume, { once: true })
        })
        resolve(Date.now())
      }
      // 이미 버퍼링 완료 상태면 즉시 시도
      if (audio.readyState >= 3) {
        tryPlay()
      } else {
        const onReady = () => {
          audio.removeEventListener('canplaythrough', onReady)
          tryPlay()
        }
        audio.addEventListener('canplaythrough', onReady, { once: true })
        // 최대 500ms 대기 후 타임아웃 — 네트워크 지연 상한
        setTimeout(() => {
          audio.removeEventListener('canplaythrough', onReady)
          tryPlay()
        }, 500)
      }
    })
  }, [])

  // 디코딩된 AudioBuffer로 즉각 재생, 버퍼 미준비 시 new Audio() fallback
  const playSfx = useCallback(
    async (src: string) => {
      if (!sfxOnRef.current || mutedRef.current) return

      const ctx = await ensureAudioCtx()
      const buf = sfxBuffers.current.get(src)

      if (buf && ctx.state !== 'closed') {
        if (ctx.state === 'suspended') await ctx.resume()
        const source = ctx.createBufferSource()
        source.buffer = buf
        const gain = ctx.createGain()
        gain.gain.value = sfxVolumeRef.current / 100
        source.connect(gain)
        gain.connect(ctx.destination)
        // MP3 프리갭(~26ms) 오프셋으로 건너뛰어 즉각 재생
        source.start(0, MP3_PREGAP_SEC)
      } else {
        const audio = new Audio(src)
        audio.volume = sfxVolumeRef.current / 100
        audio.play().catch(() => {})
      }
    },
    [ensureAudioCtx],
  )

  // BGM 볼륨 변경 — 재생 중인 오디오에 즉시 반영
  const setBgmVol = useCallback(
    (vol: number) => {
      bgmVolumeRef.current = vol
      setBgmVolume(vol)
      localStorage.setItem('audio_bgm_vol', String(vol))

      if (vol === 0) {
        // 볼륨 0 = 사실상 뮤트, BGM 정지
        bgmRef.current?.pause()
      } else if (bgmRef.current) {
        bgmRef.current.volume = vol / 100
        // 일시정지 상태였으면 재개
        if (bgmRef.current.paused && currentBgmSrc.current) {
          bgmRef.current.play().catch(() => {})
        }
      } else if (currentBgmSrc.current) {
        // BGM 인스턴스 없으면 재생
        const src = currentBgmSrc.current
        currentBgmSrc.current = ''
        playBgm(src)
      }
    },
    [playBgm],
  )

  const toggleSfx = useCallback(() => {
    setSfxOn((prev) => {
      const next = !prev
      localStorage.setItem('audio_sfx', next ? 'on' : 'off')
      sfxOnRef.current = next
      return next
    })
  }, [])

  const setSfxVol = useCallback((vol: number) => {
    sfxVolumeRef.current = vol
    setSfxVolume(vol)
    localStorage.setItem('audio_sfx_vol', String(vol))
  }, [])

  // 전체 음소거 — 배경음은 멈추지 않고 소리만 끈다 (해제하면 이어서 들림)
  const toggleMute = useCallback(() => {
    const next = !mutedRef.current
    mutedRef.current = next
    setMuted(next)
    localStorage.setItem('audio_mute', next ? 'on' : 'off')
    if (bgmRef.current) bgmRef.current.muted = next
  }, [])

  useEffect(() => {
    return () => {
      bgmRef.current?.pause()
      audioCtxRef.current?.close()
    }
  }, [])

  // GameScreen의 스테이지 전환 effect 의존성으로 쓰이므로 참조를 안정화한다.
  // 매 렌더 새 함수가 되면 그 effect가 매 렌더 재실행되어
  // 키매핑이 재셔플되고 BGM이 재시작된다 (게임 진행이 깨짐).
  const playGameBgm = useCallback(
    (stageIndex: number): Promise<number> => {
      const level = getDifficultyLevel(stageIndex)
      return playBgm(STAGE_BGM[level] ?? STAGE_BGM[5])
    },
    [playBgm],
  )

  return {
    bgmVolume,
    sfxOn,
    sfxVolume,
    muted,
    setBgmVol,
    setSfxVol,
    toggleSfx,
    toggleMute,
    ensureAudioCtx,
    playStartBgm: () => playBgm('/audio/bgm_start.mp3'),
    playRankingBgm: () => playBgm('/audio/랭킹.mp3'),
    playGameBgm,
    playClearSfx: () => {
      stopBgm()
      playSfx('/audio/sfx_clear.mp3')
    },
    playGameOverSfx: () => {
      stopBgm()
      playSfx('/audio/sfx_gameover.mp3')
    },
    playHitSfx: () => playSfx('/audio/sfx_note_hit.mp3'),
    playMissSfx: () => playSfx('/audio/sfx_note_miss.mp3'),
    playButtonSfx: () => playSfx('/audio/sfx_button.mp3'),
    stopBgm,
  }
}
