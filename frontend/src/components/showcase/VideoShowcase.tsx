import * as React from 'react'
import { motion, useReducedMotion } from 'framer-motion'
import {
  AlertTriangle,
  Film,
  Loader2,
  Maximize,
  Minimize,
  Pause,
  PictureInPicture2,
  Play,
  RotateCcw,
  Volume2,
  VolumeX,
} from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { cn } from '@/lib/utils'
import './VideoShowcase.css'

const PLAYBACK_SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2] as const
const CONTROLS_HIDE_DELAY_MS = 2600
const DEFAULT_VIDEO_SRC = '/media/ledgerlens-showcase.mp4'
const DEFAULT_POSTER_SRC = '/media/ledgerlens-showcase-poster.jpg'

interface WebKitDocument extends Document {
  webkitFullscreenElement?: Element | null
  webkitExitFullscreen?: () => Promise<void> | void
}

interface WebKitElement extends HTMLDivElement {
  webkitRequestFullscreen?: () => Promise<void> | void
}

interface WebKitVideoElement extends HTMLVideoElement {
  webkitEnterFullscreen?: () => void
  webkitExitFullscreen?: () => void
  webkitDisplayingFullscreen?: boolean
  audioTracks?: { length: number }
  mozHasAudio?: boolean
  webkitAudioDecodedByteCount?: number
}

export interface VideoShowcaseProps {
  src?: string
  posterSrc?: string
  posterWidth?: number
  posterHeight?: number
  captionsSrc?: string
  captionsLabel?: string
  captionsLang?: string
  className?: string
}

function formatVideoTime(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds < 0) return '0:00'
  const total = Math.floor(seconds)
  const hrs = Math.floor(total / 3600)
  const mins = Math.floor((total % 3600) / 60)
  const secs = total % 60
  if (hrs > 0) {
    return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
  }
  return `${mins}:${String(secs).padStart(2, '0')}`
}

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value))
}

export function VideoShowcase({
  src = DEFAULT_VIDEO_SRC,
  posterSrc = DEFAULT_POSTER_SRC,
  posterWidth = 720,
  posterHeight = 1280,
  captionsSrc,
  captionsLabel = 'English',
  captionsLang = 'en',
  className,
}: VideoShowcaseProps) {
  const { t } = useTranslation()
  const prefersReduced = useReducedMotion()

  const sectionRef = React.useRef<HTMLElement>(null)
  const stageRef = React.useRef<HTMLDivElement>(null)
  const videoRef = React.useRef<HTMLVideoElement>(null)
  const seekTrackRef = React.useRef<HTMLDivElement>(null)
  const volumeTrackRef = React.useRef<HTMLDivElement>(null)
  const hideTimerRef = React.useRef<number | null>(null)
  const speedButtonRef = React.useRef<HTMLButtonElement>(null)
  const speedMenuRef = React.useRef<HTMLDivElement>(null)

  // In-memory playback & audio state (never persisted to storage)
  const [hasStarted, setHasStarted] = React.useState(false)
  const [isPlaying, setIsPlaying] = React.useState(false)
  const [isBuffering, setIsBuffering] = React.useState(false)
  const [hasError, setHasError] = React.useState(false)
  const [currentTime, setCurrentTime] = React.useState(0)
  const [duration, setDuration] = React.useState(0)
  const [bufferedEnd, setBufferedEnd] = React.useState(0)
  const [volume, setVolume] = React.useState(1)
  const [isMuted, setIsMuted] = React.useState(false)
  const [playbackRate, setPlaybackRate] = React.useState<number>(1)
  const [isSpeedOpen, setIsSpeedOpen] = React.useState(false)
  const [isFullscreen, setIsFullscreen] = React.useState(false)
  const [isPiP, setIsPiP] = React.useState(false)
  const [controlsVisible, setControlsVisible] = React.useState(true)
  const [isScrubbingSeek, setIsScrubbingSeek] = React.useState(false)
  const [isScrubbingVolume, setIsScrubbingVolume] = React.useState(false)

  const lastPointerTypeRef = React.useRef<string>('mouse')
  const hasStartedRef = React.useRef(false)
  const lastVolumeRef = React.useRef(1)
  const volumeRef = React.useRef(1)
  const isMutedRef = React.useRef(false)

  const pipSupported =
    typeof document !== 'undefined' &&
    'pictureInPictureEnabled' in document &&
    Boolean(document.pictureInPictureEnabled)

  const clearHideTimer = React.useCallback(() => {
    if (hideTimerRef.current !== null) {
      window.clearTimeout(hideTimerRef.current)
      hideTimerRef.current = null
    }
  }, [])

  const scheduleHideControls = React.useCallback(() => {
    clearHideTimer()
    if (!isPlaying || isSpeedOpen || isScrubbingSeek || isScrubbingVolume || hasError) {
      return
    }
    hideTimerRef.current = window.setTimeout(() => {
      setControlsVisible(false)
    }, CONTROLS_HIDE_DELAY_MS)
  }, [clearHideTimer, hasError, isPlaying, isScrubbingSeek, isScrubbingVolume, isSpeedOpen])

  const revealControls = React.useCallback(() => {
    setControlsVisible(true)
    scheduleHideControls()
  }, [scheduleHideControls])

  // Manage auto-hide timer when playing state changes
  React.useEffect(() => {
    if (!isPlaying || isSpeedOpen || isScrubbingSeek || isScrubbingVolume || hasError) {
      clearHideTimer()
      return
    }
    scheduleHideControls()
    return clearHideTimer
  }, [
    clearHideTimer,
    hasError,
    isPlaying,
    isScrubbingSeek,
    isScrubbingVolume,
    isSpeedOpen,
    scheduleHideControls,
  ])

  // Sync volume & mute to <video> element without muting original audio
  React.useEffect(() => {
    volumeRef.current = volume
    isMutedRef.current = isMuted
    const video = videoRef.current
    if (!video) return
    video.volume = volume
    video.muted = isMuted
  }, [volume, isMuted])

  // Sync playback speed
  React.useEffect(() => {
    const video = videoRef.current
    if (!video) return
    video.playbackRate = playbackRate
  }, [playbackRate])

  // Pause on tab hidden, scroll offscreen, and unmount cleanup
  React.useEffect(() => {
    const video = videoRef.current
    const container = sectionRef.current
    if (!video) return

    const handleVisibility = () => {
      if (document.visibilityState === 'hidden' && !video.paused) {
        video.pause()
      }
    }
    document.addEventListener('visibilitychange', handleVisibility)

    let observer: IntersectionObserver | null = null
    if (container && typeof IntersectionObserver !== 'undefined') {
      observer = new IntersectionObserver(
        (entries) => {
          for (const entry of entries) {
            if (!entry.isIntersecting && !video.paused) {
              video.pause()
            }
          }
        },
        { threshold: 0.15 },
      )
      observer.observe(container)
    }

    return () => {
      document.removeEventListener('visibilitychange', handleVisibility)
      observer?.disconnect()
      clearHideTimer()
      if (!video.paused) {
        video.pause()
      }
    }
  }, [clearHideTimer])

  // Sync fullscreen events (standard + WebKit + iOS native video fullscreen)
  React.useEffect(() => {
    const video = videoRef.current as WebKitVideoElement | null

    const onFsChange = () => {
      const doc = document as WebKitDocument
      const activeEl = doc.fullscreenElement ?? doc.webkitFullscreenElement ?? null
      setIsFullscreen(Boolean(activeEl) || Boolean(video?.webkitDisplayingFullscreen))
    }

    const onIosBegin = () => setIsFullscreen(true)
    const onIosEnd = () => setIsFullscreen(false)

    document.addEventListener('fullscreenchange', onFsChange)
    document.addEventListener('webkitfullscreenchange', onFsChange)
    video?.addEventListener('webkitbeginfullscreen', onIosBegin)
    video?.addEventListener('webkitendfullscreen', onIosEnd)

    return () => {
      document.removeEventListener('fullscreenchange', onFsChange)
      document.removeEventListener('webkitfullscreenchange', onFsChange)
      video?.removeEventListener('webkitbeginfullscreen', onIosBegin)
      video?.removeEventListener('webkitendfullscreen', onIosEnd)
    }
  }, [])

  // Sync Picture-in-Picture events
  React.useEffect(() => {
    const video = videoRef.current
    if (!video) return
    const onEnterPip = () => setIsPiP(true)
    const onLeavePip = () => setIsPiP(false)
    video.addEventListener('enterpictureinpicture', onEnterPip)
    video.addEventListener('leavepictureinpicture', onLeavePip)
    return () => {
      video.removeEventListener('enterpictureinpicture', onEnterPip)
      video.removeEventListener('leavepictureinpicture', onLeavePip)
    }
  }, [])

  // Close speed menu on outside click or Escape
  React.useEffect(() => {
    if (!isSpeedOpen) return
    const onPointerDown = (e: PointerEvent) => {
      const target = e.target as Node | null
      if (
        speedMenuRef.current?.contains(target) ||
        speedButtonRef.current?.contains(target)
      ) {
        return
      }
      setIsSpeedOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setIsSpeedOpen(false)
        speedButtonRef.current?.focus()
      }
    }
    document.addEventListener('pointerdown', onPointerDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('pointerdown', onPointerDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [isSpeedOpen])

  const startPlayback = React.useCallback(async () => {
    const video = videoRef.current
    if (!video || hasError) return
    try {
      video.volume = volumeRef.current
      video.muted = isMutedRef.current
      hasStartedRef.current = true
      setHasStarted(true)
      setControlsVisible(true)
      await video.play()
    } catch {
      setIsBuffering(false)
      // Do not spam console; keep UI responsive for user retry
    }
  }, [hasError])

  const togglePlayPause = React.useCallback(() => {
    const video = videoRef.current
    if (!video || hasError) return
    if (video.paused || video.ended) {
      void startPlayback()
    } else {
      video.pause()
      setControlsVisible(true)
    }
  }, [hasError, startPlayback])

  const toggleMute = React.useCallback(() => {
    if (isMutedRef.current || volumeRef.current === 0) {
      const restored = lastVolumeRef.current > 0.05 ? lastVolumeRef.current : 1
      isMutedRef.current = false
      volumeRef.current = restored
      setIsMuted(false)
      setVolume(restored)
    } else {
      lastVolumeRef.current = volumeRef.current
      isMutedRef.current = true
      setIsMuted(true)
    }
    revealControls()
  }, [revealControls])

  const adjustVolume = React.useCallback(
    (nextVol: number) => {
      const clamped = clamp(Math.round(nextVol * 100) / 100, 0, 1)
      if (clamped > 0) {
        lastVolumeRef.current = clamped
        isMutedRef.current = false
        setIsMuted(false)
      } else {
        isMutedRef.current = true
        setIsMuted(true)
      }
      volumeRef.current = clamped
      setVolume(clamped)
      revealControls()
    },
    [revealControls],
  )

  const seekTo = React.useCallback(
    (nextTime: number) => {
      const video = videoRef.current
      if (!video) return
      const maxDur = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : duration
      if (maxDur <= 0) return
      const clamped = clamp(nextTime, 0, maxDur)
      video.currentTime = clamped
      setCurrentTime(clamped)
      revealControls()
    },
    [duration, revealControls],
  )

  const toggleFullscreen = React.useCallback(async () => {
    const stage = stageRef.current as WebKitElement | null
    const video = videoRef.current as WebKitVideoElement | null
    const doc = document as WebKitDocument
    if (!stage) return

    try {
      const activeEl = doc.fullscreenElement ?? doc.webkitFullscreenElement ?? null
      if (activeEl) {
        if (doc.exitFullscreen) {
          await doc.exitFullscreen()
        } else {
          await doc.webkitExitFullscreen?.()
        }
        return
      }

      if (video?.webkitDisplayingFullscreen && video.webkitExitFullscreen) {
        video.webkitExitFullscreen()
        return
      }

      if (stage.requestFullscreen) {
        await stage.requestFullscreen()
      } else if (stage.webkitRequestFullscreen) {
        await stage.webkitRequestFullscreen()
      } else if (video?.webkitEnterFullscreen) {
        // iOS Safari native video fullscreen fallback
        video.webkitEnterFullscreen()
      }
    } catch {
      if (video?.webkitEnterFullscreen) {
        try {
          video.webkitEnterFullscreen()
        } catch {
          // Ignore fullscreen rejection
        }
      }
    } finally {
      revealControls()
    }
  }, [revealControls])

  const togglePiP = React.useCallback(async () => {
    const video = videoRef.current
    if (!video || !pipSupported) return
    try {
      if (document.pictureInPictureElement === video) {
        await document.exitPictureInPicture()
      } else {
        await video.requestPictureInPicture()
      }
    } catch {
      // Ignore PiP rejection if metadata not yet loaded
    } finally {
      revealControls()
    }
  }, [pipSupported, revealControls])

  const handleRetry = React.useCallback(() => {
    const video = videoRef.current
    hasStartedRef.current = false
    setHasStarted(false)
    setHasError(false)
    setIsBuffering(true)
    setIsPlaying(false)
    setControlsVisible(true)
    if (video) {
      video.load()
    }
  }, [])

  const updateBuffered = React.useCallback(() => {
    const video = videoRef.current
    if (!video || video.buffered.length === 0) {
      setBufferedEnd(0)
      return
    }
    const pos = video.currentTime
    let end = 0
    for (let i = 0; i < video.buffered.length; i += 1) {
      const start = video.buffered.start(i)
      const finish = video.buffered.end(i)
      if (pos >= start && pos <= finish) {
        end = finish
        break
      }
      if (finish > end) {
        end = finish
      }
    }
    setBufferedEnd(end)
  }, [])

  // Seek slider pointer scrubbing
  const computeRatioFromClientX = (el: HTMLDivElement | null, clientX: number): number => {
    if (!el) return 0
    const rect = el.getBoundingClientRect()
    if (rect.width <= 0) return 0
    return clamp((clientX - rect.left) / rect.width, 0, 1)
  }

  const onSeekPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    setIsScrubbingSeek(true)
    const ratio = computeRatioFromClientX(seekTrackRef.current, e.clientX)
    if (duration > 0) {
      seekTo(ratio * duration)
    }
  }

  const onSeekPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingSeek || duration <= 0) return
    const ratio = computeRatioFromClientX(seekTrackRef.current, e.clientX)
    seekTo(ratio * duration)
  }

  const onSeekPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingSeek) return
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
    setIsScrubbingSeek(false)
    scheduleHideControls()
  }

  // Volume slider pointer scrubbing
  const onVolumePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    setIsScrubbingVolume(true)
    const ratio = computeRatioFromClientX(volumeTrackRef.current, e.clientX)
    adjustVolume(ratio)
  }

  const onVolumePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingVolume) return
    const ratio = computeRatioFromClientX(volumeTrackRef.current, e.clientX)
    adjustVolume(ratio)
  }

  const onVolumePointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!isScrubbingVolume) return
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
    setIsScrubbingVolume(false)
    scheduleHideControls()
  }

  // Keyboard shortcuts across player stage
  const handleStageKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.ctrlKey || e.altKey || e.metaKey) return
    const target = e.target as HTMLElement | null
    const tag = target?.tagName
    const role = target?.getAttribute('role')

    // Let buttons/menuitems handle Space/Enter natively to avoid double-toggling
    const isInteractiveButton = tag === 'BUTTON' || role === 'menuitemradio'

    switch (e.key) {
      case ' ':
      case 'Spacebar':
        if (isInteractiveButton) return
        e.preventDefault()
        togglePlayPause()
        break
      case 'k':
      case 'K':
        e.preventDefault()
        togglePlayPause()
        break
      case 'm':
      case 'M':
        e.preventDefault()
        toggleMute()
        break
      case 'f':
      case 'F':
        e.preventDefault()
        void toggleFullscreen()
        break
      case 'ArrowLeft':
        if (target === volumeTrackRef.current) return
        e.preventDefault()
        seekTo((videoRef.current?.currentTime ?? currentTime) - 5)
        break
      case 'ArrowRight':
        if (target === volumeTrackRef.current) return
        e.preventDefault()
        seekTo((videoRef.current?.currentTime ?? currentTime) + 5)
        break
      case 'ArrowUp':
        e.preventDefault()
        adjustVolume((isMuted ? 0 : volume) + 0.1)
        break
      case 'ArrowDown':
        e.preventDefault()
        adjustVolume((isMuted ? 0 : volume) - 0.1)
        break
      default:
        break
    }
  }

  const handleVideoSurfaceClick = (pointerType: string) => {
    if (hasError) return
    if (!hasStarted) {
      void startPlayback()
      return
    }
    if (pointerType === 'touch' && isPlaying && !controlsVisible) {
      revealControls()
      return
    }
    togglePlayPause()
  }

  const effectiveVolume = isMuted ? 0 : volume
  const progressPct = duration > 0 ? clamp((currentTime / duration) * 100, 0, 100) : 0
  const bufferedPct = duration > 0 ? clamp((bufferedEnd / duration) * 100, 0, 100) : 0
  const showControlsBar = hasStarted && !hasError && (controlsVisible || !isPlaying || isSpeedOpen)

  return (
    <section
      ref={sectionRef}
      id="walkthrough"
      aria-labelledby="video-showcase-heading"
      className={cn('py-16 lg:py-20', className)}
    >
      <div className="max-w-7xl mx-auto px-4 sm:px-8">
        <motion.div
          initial={prefersReduced ? false : { opacity: 0, y: 20 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true, amount: 0.2 }}
          transition={{ duration: 0.5, ease: [0.22, 1, 0.36, 1] }}
          className="max-w-5xl mx-auto space-y-6"
        >
          {/* Minimal Section Header */}
          <div className="text-center space-y-2 max-w-2xl mx-auto">
            <span className="inline-flex items-center gap-1.5 font-mono text-xs uppercase tracking-widest text-primary">
              <Film className="w-3.5 h-3.5" aria-hidden="true" />
              <span>{t('videoShowcase.eyebrow')}</span>
            </span>
            <h2
              id="video-showcase-heading"
              className="font-display font-bold text-2xl sm:text-3xl text-on-surface"
            >
              {t('videoShowcase.title')}
            </h2>
            <p className="font-body text-sm sm:text-base text-on-surface-variant leading-relaxed">
              {t('videoShowcase.description')}
            </p>
          </div>

          {/* Glassmorphic 16:9 Player Container */}
          <div className="ll-video-card glass-surface hairline-gradient p-1.5 sm:p-2.5">
            <div
              ref={stageRef}
              role="region"
              tabIndex={0}
              aria-label={t('videoShowcase.playerLabel')}
              onKeyDown={handleStageKeyDown}
              onPointerMove={() => {
                if (hasStarted) revealControls()
              }}
              onPointerLeave={() => {
                if (isPlaying && !isSpeedOpen && !isScrubbingSeek && !isScrubbingVolume) {
                  scheduleHideControls()
                }
              }}
              onFocus={() => {
                if (hasStarted) revealControls()
              }}
              className="ll-video-stage relative w-full aspect-video rounded-xl sm:rounded-2xl overflow-hidden bg-slate-950 select-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
            >
              {/* Subtle ambient backdrop behind non-16:9 video frames */}
              <img
                src={posterSrc}
                alt=""
                aria-hidden="true"
                width={posterWidth}
                height={posterHeight}
                className="pointer-events-none absolute inset-0 w-full h-full object-cover scale-110 blur-2xl opacity-35"
              />
              <div
                aria-hidden="true"
                className="pointer-events-none absolute inset-0 bg-gradient-to-b from-slate-950/45 via-slate-950/35 to-slate-950/65"
              />

              {/* Native HTML5 Video (original audio untouched, no autoplay) */}
              <video
                ref={videoRef}
                className="relative z-10 w-full h-full object-contain"
                src={src}
                poster={posterSrc}
                preload="metadata"
                playsInline
                onLoadedMetadata={(e) => {
                  const vid = e.currentTarget
                  vid.volume = volumeRef.current
                  vid.muted = isMutedRef.current
                  setIsBuffering(false)
                  if (Number.isFinite(vid.duration)) {
                    setDuration(vid.duration)
                  }
                  updateBuffered()
                }}
                onDurationChange={(e) => {
                  const dur = e.currentTarget.duration
                  if (Number.isFinite(dur)) setDuration(dur)
                }}
                onTimeUpdate={(e) => {
                  if (!isScrubbingSeek) {
                    setCurrentTime(e.currentTarget.currentTime)
                  }
                }}
                onProgress={updateBuffered}
                onPlay={() => {
                  setHasStarted(true)
                  setIsPlaying(true)
                  setHasError(false)
                }}
                onPlaying={() => {
                  setIsPlaying(true)
                  setIsBuffering(false)
                }}
                onPause={() => {
                  setIsPlaying(false)
                  setIsBuffering(false)
                  setControlsVisible(true)
                }}
                onEnded={() => {
                  setIsPlaying(false)
                  setIsBuffering(false)
                  setControlsVisible(true)
                }}
                onWaiting={() => {
                  if (hasStartedRef.current) setIsBuffering(true)
                }}
                onSeeking={() => {
                  if (hasStartedRef.current) setIsBuffering(true)
                }}
                onSeeked={() => setIsBuffering(false)}
                onCanPlay={() => setIsBuffering(false)}
                onError={() => {
                  setIsPlaying(false)
                  setIsBuffering(false)
                  setHasError(true)
                  setControlsVisible(true)
                }}
              >
                {captionsSrc ? (
                  <track
                    kind="captions"
                    src={captionsSrc}
                    srcLang={captionsLang}
                    label={captionsLabel}
                  />
                ) : null}
              </video>

              {/* Poster Layer before first playback (explicit width/height for zero layout shift) */}
              {!hasStarted && !hasError ? (
                <div className="absolute inset-0 z-20 flex items-center justify-center">
                  <img
                    src={posterSrc}
                    alt={t('videoShowcase.title')}
                    width={posterWidth}
                    height={posterHeight}
                    className="w-full h-full object-contain pointer-events-none"
                  />
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute inset-0 bg-slate-950/25"
                  />
                  <button
                    type="button"
                    aria-label={t('videoShowcase.playVideo')}
                    onClick={() => void startPlayback()}
                    className="ll-video-play-btn relative z-10 w-16 h-16 sm:w-20 sm:h-20 min-w-[44px] min-h-[44px] rounded-full flex items-center justify-center bg-gradient-to-br from-blue-500 via-cyan-500 to-cyan-400 text-[#03131f] shadow-[0_0_32px_-4px_rgba(34,211,238,0.55)] border border-white/35 cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-cyan-300"
                  >
                    <Play className="w-7 h-7 sm:w-8 sm:h-8 fill-current translate-x-0.5" aria-hidden="true" />
                  </button>
                </div>
              ) : null}

              {/* Click/Tap Surface during playback */}
              {hasStarted && !hasError ? (
                <div
                  aria-hidden="true"
                  onPointerDown={(e) => {
                    lastPointerTypeRef.current = e.pointerType || 'mouse'
                  }}
                  onClick={() => handleVideoSurfaceClick(lastPointerTypeRef.current)}
                  className="absolute inset-0 z-20 cursor-pointer"
                />
              ) : null}

              {/* Buffering Spinner */}
              {isBuffering && !hasError ? (
                <div
                  role="status"
                  aria-label={t('videoShowcase.buffering')}
                  className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center bg-slate-950/25"
                >
                  <div className="w-12 h-12 rounded-full bg-slate-950/75 border border-cyan-400/35 backdrop-blur-md flex items-center justify-center text-cyan-300 shadow-lg">
                    <Loader2 className="w-6 h-6 animate-spin" aria-hidden="true" />
                  </div>
                </div>
              ) : null}

              {/* Designed Error Fallback State */}
              {hasError ? (
                <div
                  role="alert"
                  className="absolute inset-0 z-30 flex items-center justify-center p-4 sm:p-6 bg-slate-950/85 backdrop-blur-md"
                >
                  <div className="max-w-sm w-full glass-surface hairline-gradient rounded-2xl p-5 sm:p-6 text-center space-y-3.5">
                    <div className="w-11 h-11 rounded-full mx-auto bg-danger-container/50 border border-danger/40 flex items-center justify-center text-danger">
                      <AlertTriangle className="w-5 h-5" aria-hidden="true" />
                    </div>
                    <div className="space-y-1">
                      <h3 className="font-headline font-semibold text-base text-on-surface">
                        {t('videoShowcase.errorTitle')}
                      </h3>
                      <p className="font-body text-xs sm:text-sm text-on-surface-variant">
                        {t('videoShowcase.errorDesc')}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={handleRetry}
                      className="inline-flex items-center justify-center gap-2 min-h-[44px] px-5 py-2 rounded-lg bg-gradient-to-r from-blue-500 via-cyan-500 to-cyan-400 text-[#03131f] font-label text-sm font-semibold cursor-pointer hover:brightness-110 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary"
                    >
                      <RotateCcw className="w-4 h-4" aria-hidden="true" />
                      <span>{t('videoShowcase.retry')}</span>
                    </button>
                  </div>
                </div>
              ) : null}

              {/* Custom Controls Overlay with Readable Gradient Scrim */}
              <div
                className={cn(
                  'absolute inset-x-0 bottom-0 z-30 transition-opacity duration-200 bg-gradient-to-t from-slate-950/95 via-slate-950/65 to-transparent pt-10 pb-2 px-2.5 sm:px-4 sm:pb-3',
                  showControlsBar
                    ? 'opacity-100 pointer-events-auto'
                    : 'opacity-0 pointer-events-none',
                )}
                onPointerDown={(e) => e.stopPropagation()}
                onPointerUp={(e) => e.stopPropagation()}
              >
                {/* Seek Bar */}
                <div
                  ref={seekTrackRef}
                  role="slider"
                  tabIndex={showControlsBar ? 0 : -1}
                  aria-label={t('videoShowcase.seek')}
                  aria-valuemin={0}
                  aria-valuemax={Math.round(duration)}
                  aria-valuenow={Math.round(currentTime)}
                  aria-valuetext={`${formatVideoTime(currentTime)} / ${formatVideoTime(duration)}`}
                  onPointerDown={onSeekPointerDown}
                  onPointerMove={onSeekPointerMove}
                  onPointerUp={onSeekPointerUp}
                  onKeyDown={(e) => {
                    if (e.key === 'ArrowLeft') {
                      e.preventDefault()
                      e.stopPropagation()
                      seekTo(currentTime - 5)
                    } else if (e.key === 'ArrowRight') {
                      e.preventDefault()
                      e.stopPropagation()
                      seekTo(currentTime + 5)
                    } else if (e.key === 'Home') {
                      e.preventDefault()
                      e.stopPropagation()
                      seekTo(0)
                    } else if (e.key === 'End') {
                      e.preventDefault()
                      e.stopPropagation()
                      seekTo(duration)
                    }
                  }}
                  className="group/slider relative w-full min-h-[44px] sm:min-h-[26px] flex items-center cursor-pointer touch-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300 rounded-md"
                >
                  <div className="ll-slider-track relative w-full rounded-full bg-white/20 overflow-hidden">
                    {/* Buffered Range */}
                    <div
                      className="absolute inset-y-0 left-0 bg-white/35 rounded-full transition-[width] duration-150"
                      style={{ width: `${bufferedPct}%` }}
                    />
                    {/* Played Range */}
                    <div
                      className="absolute inset-y-0 left-0 bg-gradient-to-r from-blue-400 via-cyan-400 to-cyan-300 rounded-full"
                      style={{ width: `${progressPct}%` }}
                    />
                  </div>
                  {/* Scrub Thumb */}
                  <div
                    aria-hidden="true"
                    className="pointer-events-none absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3.5 h-3.5 rounded-full bg-cyan-300 shadow-[0_0_12px_rgba(34,211,238,0.8)] border border-white opacity-95 sm:opacity-0 sm:group-hover/slider:opacity-100 sm:group-focus-visible/slider:opacity-100 transition-opacity"
                    style={{ left: `${progressPct}%` }}
                  />
                </div>

                {/* Controls Row */}
                <div className="flex items-center justify-between gap-1.5 sm:gap-3">
                  {/* Left Group: Play/Pause, Volume, Time */}
                  <div className="flex items-center gap-1 sm:gap-2 min-w-0">
                    <button
                      type="button"
                      onClick={togglePlayPause}
                      aria-label={isPlaying ? t('videoShowcase.pause') : t('videoShowcase.play')}
                      className="min-w-[44px] min-h-[44px] sm:min-w-[36px] sm:min-h-[36px] sm:w-9 sm:h-9 rounded-lg flex items-center justify-center text-white hover:bg-white/15 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
                    >
                      {isPlaying ? (
                        <Pause className="w-5 h-5 fill-current" aria-hidden="true" />
                      ) : (
                        <Play className="w-5 h-5 fill-current translate-x-0.5" aria-hidden="true" />
                      )}
                    </button>

                    {/* Mute + Desktop Volume Slider (slider hidden on narrow mobile) */}
                    <div className="flex items-center gap-1.5">
                      <button
                        type="button"
                        onClick={toggleMute}
                        aria-label={
                          effectiveVolume === 0
                            ? t('videoShowcase.unmute')
                            : t('videoShowcase.mute')
                        }
                        className="min-w-[44px] min-h-[44px] sm:min-w-[36px] sm:min-h-[36px] sm:w-9 sm:h-9 rounded-lg flex items-center justify-center text-white hover:bg-white/15 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
                      >
                        {effectiveVolume === 0 ? (
                          <VolumeX className="w-5 h-5 text-slate-300" aria-hidden="true" />
                        ) : (
                          <Volume2 className="w-5 h-5" aria-hidden="true" />
                        )}
                      </button>

                      <div
                        ref={volumeTrackRef}
                        role="slider"
                        tabIndex={showControlsBar ? 0 : -1}
                        aria-label={t('videoShowcase.volume')}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        aria-valuenow={Math.round(effectiveVolume * 100)}
                        aria-valuetext={`${Math.round(effectiveVolume * 100)}%`}
                        onPointerDown={onVolumePointerDown}
                        onPointerMove={onVolumePointerMove}
                        onPointerUp={onVolumePointerUp}
                        onKeyDown={(e) => {
                          if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
                            e.preventDefault()
                            e.stopPropagation()
                            adjustVolume(effectiveVolume + 0.1)
                          } else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
                            e.preventDefault()
                            e.stopPropagation()
                            adjustVolume(effectiveVolume - 0.1)
                          }
                        }}
                        className="hidden sm:flex group/slider relative w-20 h-9 items-center cursor-pointer touch-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300 rounded-md"
                      >
                        <div className="relative w-full h-1.5 rounded-full bg-white/25 overflow-hidden">
                          <div
                            className="absolute inset-y-0 left-0 bg-cyan-400 rounded-full"
                            style={{ width: `${Math.round(effectiveVolume * 100)}%` }}
                          />
                        </div>
                        <div
                          aria-hidden="true"
                          className="pointer-events-none absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-3 h-3 rounded-full bg-white shadow"
                          style={{ left: `${Math.round(effectiveVolume * 100)}%` }}
                        />
                      </div>
                    </div>

                    {/* Time Readout */}
                    <span className="font-mono text-[11px] sm:text-xs text-slate-100 tabular-nums whitespace-nowrap px-1">
                      <span>{formatVideoTime(currentTime)}</span>
                      <span className="text-slate-400 mx-1">/</span>
                      <span className="text-slate-300">{formatVideoTime(duration)}</span>
                    </span>
                  </div>

                  {/* Right Group: Speed Menu, PiP, Fullscreen */}
                  <div className="flex items-center gap-1 sm:gap-1.5 shrink-0">
                    <div className="relative">
                      <button
                        ref={speedButtonRef}
                        type="button"
                        onClick={() => {
                          setIsSpeedOpen((prev) => !prev)
                          revealControls()
                        }}
                        aria-label={t('videoShowcase.speed')}
                        aria-haspopup="menu"
                        aria-expanded={isSpeedOpen}
                        className="min-w-[44px] min-h-[44px] sm:min-w-[42px] sm:min-h-[36px] sm:h-9 px-2 rounded-lg flex items-center justify-center font-mono text-xs font-medium text-white hover:bg-white/15 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
                      >
                        {playbackRate}x
                      </button>

                      {isSpeedOpen ? (
                        <div
                          ref={speedMenuRef}
                          role="menu"
                          aria-label={t('videoShowcase.speed')}
                          className="absolute right-0 bottom-full mb-2 w-28 rounded-xl border border-cyan-400/25 bg-slate-950/95 backdrop-blur-xl p-1 shadow-2xl z-40"
                        >
                          {PLAYBACK_SPEEDS.map((rate) => {
                            const active = playbackRate === rate
                            return (
                              <button
                                key={rate}
                                type="button"
                                role="menuitemradio"
                                aria-checked={active}
                                aria-label={t('videoShowcase.speedOption', { rate })}
                                onClick={() => {
                                  setPlaybackRate(rate)
                                  setIsSpeedOpen(false)
                                  speedButtonRef.current?.focus()
                                  revealControls()
                                }}
                                className={cn(
                                  'w-full min-h-[38px] px-3 py-1.5 rounded-lg text-left font-mono text-xs flex items-center justify-between transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-cyan-300',
                                  active
                                    ? 'bg-cyan-500/20 text-cyan-300 font-semibold'
                                    : 'text-slate-200 hover:bg-white/10',
                                )}
                              >
                                <span>{rate}x</span>
                                {active ? (
                                  <span
                                    aria-hidden="true"
                                    className="w-1.5 h-1.5 rounded-full bg-cyan-400"
                                  />
                                ) : null}
                              </button>
                            )
                          })}
                        </div>
                      ) : null}
                    </div>

                    {pipSupported ? (
                      <button
                        type="button"
                        onClick={() => void togglePiP()}
                        aria-label={
                          isPiP ? t('videoShowcase.exitPip') : t('videoShowcase.pip')
                        }
                        className="hidden sm:flex min-w-[36px] min-h-[36px] w-9 h-9 rounded-lg items-center justify-center text-white hover:bg-white/15 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
                      >
                        <PictureInPicture2 className="w-4 h-4" aria-hidden="true" />
                      </button>
                    ) : null}

                    <button
                      type="button"
                      onClick={() => void toggleFullscreen()}
                      aria-label={
                        isFullscreen
                          ? t('videoShowcase.exitFullscreen')
                          : t('videoShowcase.fullscreen')
                      }
                      className="min-w-[44px] min-h-[44px] sm:min-w-[36px] sm:min-h-[36px] sm:w-9 sm:h-9 rounded-lg flex items-center justify-center text-white hover:bg-white/15 transition-colors cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300"
                    >
                      {isFullscreen ? (
                        <Minimize className="w-4 h-4 sm:w-5 sm:h-5" aria-hidden="true" />
                      ) : (
                        <Maximize className="w-4 h-4 sm:w-5 sm:h-5" aria-hidden="true" />
                      )}
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </motion.div>
      </div>
    </section>
  )
}

export default VideoShowcase
