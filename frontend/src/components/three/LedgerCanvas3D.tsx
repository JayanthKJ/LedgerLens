import * as React from 'react'
import * as THREE from 'three'
import { Canvas, useFrame } from '@react-three/fiber'
import { Line } from '@react-three/drei'
import { Bloom, EffectComposer } from '@react-three/postprocessing'
import { useReducedMotion } from 'framer-motion'
import { supportsWebGL } from '@/components/common/MotionPrimitives'
import { LandingHeroFallback } from '@/components/three/LandingHeroFallback'
import { type SceneThemeMode, useSceneTheme } from '@/hooks/useSceneTheme'
import { useLedgerLens } from '@/hooks/useLedgerLens'

function useIsDarkTheme(): boolean {
  const { settings } = useLedgerLens()
  const [sysDark, setSysDark] = React.useState(() =>
    typeof window !== 'undefined'
      ? window.matchMedia('(prefers-color-scheme: dark)').matches
      : true,
  )

  React.useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const onChange = () => setSysDark(mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  if (settings.themeMode === 'dark') return true
  if (settings.themeMode === 'light') return false
  return sysDark
}

interface ThemePalette {
  primary: string
  secondary: string
  fog: string
  gradient: string
  camPos: [number, number, number]
  lookAt: [number, number, number]
}

const MODE_PALETTES: Record<SceneThemeMode, ThemePalette> = {
  home: {
    primary: '#22d3ee',
    secondary: '#3b82f6',
    fog: '#05070d',
    gradient:
      'radial-gradient(ellipse 75% 55% at 75% 35%, rgba(59,130,246,0.16), transparent 65%), radial-gradient(ellipse 65% 50% at 20% 80%, rgba(139,92,246,0.10), transparent 65%)',
    camPos: [0, 0, 7.6],
    lookAt: [0, 0, 0],
  },
  login: {
    primary: '#22d3ee',
    secondary: '#8b5cf6',
    fog: '#05070d',
    gradient:
      'radial-gradient(ellipse 70% 55% at 75% 45%, rgba(34,211,238,0.16), transparent 65%), radial-gradient(ellipse 60% 50% at 85% 15%, rgba(139,92,246,0.12), transparent 60%)',
    camPos: [-1.45, 0.15, 8.2],
    lookAt: [-1.45, 0, 0],
  },
  overview: {
    primary: '#22d3ee',
    secondary: '#3b82f6',
    fog: '#050814',
    gradient:
      'radial-gradient(ellipse 70% 55% at 80% 20%, rgba(34,211,238,0.12), transparent 65%), radial-gradient(ellipse 60% 50% at 15% 85%, rgba(59,130,246,0.09), transparent 65%)',
    camPos: [1.2, 0.5, 8.2],
    lookAt: [0.2, 0, 0],
  },
  documents: {
    primary: '#3b82f6',
    secondary: '#8b5cf6',
    fog: '#05091d',
    gradient:
      'radial-gradient(ellipse 75% 55% at 82% 22%, rgba(59,130,246,0.14), transparent 65%), radial-gradient(ellipse 60% 50% at 25% 80%, rgba(139,92,246,0.10), transparent 65%)',
    camPos: [-4.6, 1.5, 3.0],
    lookAt: [-6.4, 0.3, -2.5],
  },
  reconciliation: {
    primary: '#10b981',
    secondary: '#22d3ee',
    fog: '#040e16',
    gradient:
      'radial-gradient(ellipse 75% 55% at 78% 25%, rgba(16,185,129,0.13), transparent 65%), radial-gradient(ellipse 60% 50% at 20% 80%, rgba(34,211,238,0.10), transparent 65%)',
    camPos: [0.8, 1.0, -16.2],
    lookAt: [0.0, 0.0, -22.2],
  },
  verification: {
    primary: '#f59e0b',
    secondary: '#fbbf24',
    fog: '#0b0812',
    gradient:
      'radial-gradient(ellipse 70% 55% at 75% 28%, rgba(245,158,11,0.12), transparent 65%), radial-gradient(ellipse 60% 50% at 20% 80%, rgba(251,191,36,0.08), transparent 65%)',
    camPos: [-1.4, 0.9, -15.8],
    lookAt: [0.0, 0.0, -22.2],
  },
  discrepancies: {
    primary: '#ef4444',
    secondary: '#f97316',
    fog: '#10060b',
    gradient:
      'radial-gradient(ellipse 70% 55% at 80% 25%, rgba(239,68,68,0.11), transparent 65%), radial-gradient(ellipse 55% 45% at 20% 80%, rgba(249,115,22,0.08), transparent 65%)',
    camPos: [1.8, 1.4, -15.6],
    lookAt: [0.2, 0.1, -22.2],
  },
  graph: {
    primary: '#8b5cf6',
    secondary: '#22d3ee',
    fog: '#050816',
    gradient:
      'radial-gradient(ellipse 75% 55% at 75% 25%, rgba(139,92,246,0.13), transparent 65%), radial-gradient(ellipse 60% 50% at 25% 80%, rgba(34,211,238,0.09), transparent 65%)',
    camPos: [6.4, 1.3, -9.4],
    lookAt: [6.8, 0.0, -15.5],
  },
  reports: {
    primary: '#10b981',
    secondary: '#3b82f6',
    fog: '#050a16',
    gradient:
      'radial-gradient(ellipse 75% 55% at 75% 25%, rgba(16,185,129,0.12), transparent 65%), radial-gradient(ellipse 60% 50% at 25% 80%, rgba(59,130,246,0.10), transparent 65%)',
    camPos: [-2.0, 2.2, -22.4],
    lookAt: [0.0, 0.6, -29.0],
  },
  settings: {
    primary: '#38bdf8',
    secondary: '#64748b',
    fog: '#05070d',
    gradient:
      'radial-gradient(ellipse 70% 55% at 75% 25%, rgba(56,189,248,0.10), transparent 65%)',
    camPos: [1.5, 0.6, 8.6],
    lookAt: [0, 0, 0],
  },
}

interface CardSpec {
  id: string
  docType: string
  code: string
  subtitle: string
  amount: string
  accent: string
  position: [number, number, number]
  rotation: [number, number, number]
}

const HERO_CARDS: CardSpec[] = [
  {
    id: 'po',
    docType: 'PURCHASE ORDER',
    code: 'PO-2026-041',
    subtitle: 'ABC Mfg → XYZ Components',
    amount: 'INR 1,00,000.00',
    accent: '#8b5cf6',
    position: [-2.8, 1.35, -0.3],
    rotation: [0.08, 0.28, -0.04],
  },
  {
    id: 'inv',
    docType: 'INVOICE',
    code: 'INV-1042',
    subtitle: 'Ref: PO-2026-041 · Verified',
    amount: 'INR 1,00,000.00',
    accent: '#22d3ee',
    position: [2.85, 1.25, -0.2],
    rotation: [0.08, -0.28, 0.04],
  },
  {
    id: 'grn',
    docType: 'GOODS RECEIPT (GRN)',
    code: 'GRN-2026-088',
    subtitle: '100 Units Accepted',
    amount: 'Qty Verified',
    accent: '#f59e0b',
    position: [-2.6, -1.35, 0.45],
    rotation: [-0.08, 0.24, 0.03],
  },
  {
    id: 'bank',
    docType: 'BANK STATEMENT',
    code: 'UTR-AXIS-904821',
    subtitle: 'NEFT Settlement Linked',
    amount: '+INR 30,000.00',
    accent: '#10b981',
    position: [2.75, -1.3, 0.4],
    rotation: [-0.08, -0.25, -0.03],
  },
]

function detectWeakGpu(): boolean {
  if (typeof window === 'undefined' || !supportsWebGL()) return true
  try {
    const nav = navigator as Navigator & { deviceMemory?: number }
    if (nav.hardwareConcurrency && nav.hardwareConcurrency <= 2) return true
    if (nav.deviceMemory && nav.deviceMemory <= 2) return true
    const canvas = document.createElement('canvas')
    const gl =
      canvas.getContext('webgl2') ||
      canvas.getContext('webgl') ||
      canvas.getContext('experimental-webgl')
    if (!gl || !(gl instanceof WebGLRenderingContext || gl instanceof WebGL2RenderingContext)) {
      return true
    }
    const dbg = gl.getExtension('WEBGL_debug_renderer_info')
    if (dbg) {
      const renderer = String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || '').toLowerCase()
      if (
        renderer.includes('swiftshader') ||
        renderer.includes('llvmpipe') ||
        renderer.includes('software') ||
        renderer.includes('microsoft basic render')
      ) {
        return true
      }
    }
  } catch {
    return false
  }
  return false
}

function createCardTexture(spec: CardSpec): THREE.CanvasTexture {
  const canvas = document.createElement('canvas')
  canvas.width = 512
  canvas.height = 320
  const ctx = canvas.getContext('2d')
  if (!ctx) return new THREE.CanvasTexture(canvas)

  const grad = ctx.createLinearGradient(0, 0, 512, 320)
  grad.addColorStop(0, '#0d1631')
  grad.addColorStop(1, '#060a18')
  ctx.fillStyle = grad
  ctx.beginPath()
  ctx.roundRect(8, 8, 496, 304, 24)
  ctx.fill()

  ctx.strokeStyle = spec.accent
  ctx.lineWidth = 3
  ctx.stroke()

  ctx.fillStyle = spec.accent
  ctx.beginPath()
  ctx.roundRect(28, 28, 12, 54, 6)
  ctx.fill()

  ctx.fillStyle = spec.accent
  ctx.font = '600 18px Inter, system-ui, sans-serif'
  ctx.fillText(spec.docType, 54, 48)

  ctx.fillStyle = '#f8fafc'
  ctx.font = '700 34px "JetBrains Mono", monospace'
  ctx.fillText(spec.code, 54, 86)

  ctx.strokeStyle = 'rgba(148, 163, 184, 0.22)'
  ctx.lineWidth = 1.5
  ctx.beginPath()
  ctx.moveTo(28, 122)
  ctx.lineTo(484, 122)
  ctx.stroke()

  ctx.fillStyle = '#94a3b8'
  ctx.font = '500 21px Inter, system-ui, sans-serif'
  ctx.fillText(spec.subtitle, 32, 168)

  ctx.fillStyle = 'rgba(148, 163, 184, 0.14)'
  ctx.beginPath()
  ctx.roundRect(32, 196, 260, 10, 5)
  ctx.roundRect(32, 218, 190, 10, 5)
  ctx.fill()

  ctx.fillStyle = 'rgba(15, 23, 42, 0.85)'
  ctx.beginPath()
  ctx.roundRect(32, 246, 448, 46, 12)
  ctx.fill()
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.08)'
  ctx.lineWidth = 1
  ctx.stroke()

  ctx.fillStyle = '#64748b'
  ctx.font = '600 16px Inter, system-ui, sans-serif'
  ctx.fillText('EVIDENCE VALUE', 48, 275)

  ctx.fillStyle = '#f8fafc'
  ctx.font = '700 22px "JetBrains Mono", monospace'
  ctx.textAlign = 'right'
  ctx.fillText(spec.amount, 462, 276)

  const tex = new THREE.CanvasTexture(canvas)
  tex.anisotropy = 4
  tex.needsUpdate = true
  return tex
}

function FloatingCard({
  spec,
  phase,
  reducedMotion,
}: {
  spec: CardSpec
  phase: number
  reducedMotion: boolean
}) {
  const groupRef = React.useRef<THREE.Group>(null)
  const texture = React.useMemo(() => createCardTexture(spec), [spec])
  React.useEffect(() => () => texture.dispose(), [texture])

  useFrame((state) => {
    if (!groupRef.current) return
    if (reducedMotion) {
      groupRef.current.position.set(...spec.position)
      groupRef.current.rotation.set(...spec.rotation)
      return
    }
    const t = state.clock.getElapsedTime()
    groupRef.current.position.y =
      spec.position[1] + Math.sin(t * 1.15 + phase) * 0.14
    groupRef.current.rotation.y =
      spec.rotation[1] + Math.cos(t * 0.7 + phase) * 0.05
    groupRef.current.rotation.x =
      spec.rotation[0] + Math.sin(t * 0.8 + phase) * 0.03
  })

  return (
    <group ref={groupRef} position={spec.position} rotation={spec.rotation}>
      <mesh>
        <planeGeometry args={[2.3, 1.44]} />
        <meshBasicMaterial
          map={texture}
          transparent
          opacity={0.95}
          side={THREE.DoubleSide}
        />
      </mesh>
      <mesh position={[0, 0, -0.05]}>
        <planeGeometry args={[2.52, 1.66]} />
        <meshBasicMaterial
          color={spec.accent}
          transparent
          opacity={0.14}
          side={THREE.DoubleSide}
        />
      </mesh>
    </group>
  )
}

function InstancedAmbientParticles({
  reducedMotion,
  accentHex,
}: {
  reducedMotion: boolean
  accentHex: string
}) {
  const meshRef = React.useRef<THREE.InstancedMesh>(null)
  const count = 220
  const dummy = React.useMemo(() => new THREE.Object3D(), [])
  const matColor = React.useMemo(() => new THREE.Color('#22d3ee'), [])
  const targetColor = React.useMemo(() => new THREE.Color(), [])

  const seeds = React.useMemo(() => {
    return Array.from({ length: count }, (_, i) => {
      const s1 = Math.sin(i * 12.9898 + 1.1) * 43758.5453
      const s2 = Math.sin(i * 78.233 + 2.2) * 43758.5453
      const s3 = Math.sin(i * 39.425 + 3.3) * 43758.5453
      return {
        x: ((s1 - Math.floor(s1)) - 0.5) * 26,
        y: ((s2 - Math.floor(s2)) - 0.5) * 10,
        z: -((s3 - Math.floor(s3)) * 38) + 5,
        speed: 0.25 + (i % 7) * 0.08,
        scale: 0.028 + (i % 4) * 0.012,
        phase: (i * 0.37) % (Math.PI * 2),
      }
    })
  }, [])

  useFrame((state, delta) => {
    if (!meshRef.current) return
    const t = reducedMotion ? 0 : state.clock.getElapsedTime()
    const mat = meshRef.current.material as THREE.MeshBasicMaterial
    targetColor.set(accentHex)
    matColor.lerp(targetColor, Math.min(1, delta * 3))
    mat.color.copy(matColor)

    for (let i = 0; i < count; i++) {
      const s = seeds[i]
      dummy.position.set(
        s.x + Math.sin(t * s.speed + s.phase) * 0.35,
        s.y + Math.cos(t * s.speed * 0.8 + s.phase) * 0.35,
        s.z,
      )
      dummy.scale.setScalar(s.scale)
      dummy.updateMatrix()
      meshRef.current.setMatrixAt(i, dummy.matrix)
    }
    meshRef.current.instanceMatrix.needsUpdate = true
  })

  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, count]}>
      <sphereGeometry args={[1, 8, 8]} />
      <meshBasicMaterial color={accentHex} transparent opacity={0.62} />
    </instancedMesh>
  )
}

function GlowingLink({
  start,
  end,
  color,
  speed,
  phase,
  reducedMotion,
}: {
  start: [number, number, number]
  end: [number, number, number]
  color: string
  speed: number
  phase: number
  reducedMotion: boolean
}) {
  const packetRef = React.useRef<THREE.Mesh>(null)
  const { curve, points } = React.useMemo(() => {
    const p0 = new THREE.Vector3(...start)
    const p2 = new THREE.Vector3(...end)
    const mid = p0.clone().add(p2).multiplyScalar(0.5)
    mid.z += 0.4
    const c = new THREE.QuadraticBezierCurve3(p0, mid, p2)
    return { curve: c, points: c.getPoints(28) }
  }, [start, end])

  useFrame((state) => {
    if (!packetRef.current) return
    const t = reducedMotion
      ? 0.5
      : (state.clock.getElapsedTime() * speed + phase) % 1
    packetRef.current.position.copy(curve.getPointAt(t))
  })

  return (
    <group>
      <Line
        points={points}
        color={color}
        lineWidth={1.5}
        transparent
        opacity={0.45}
      />
      <mesh ref={packetRef}>
        <sphereGeometry args={[0.055, 10, 10]} />
        <meshBasicMaterial color={color} />
      </mesh>
    </group>
  )
}

function HeroAndOverviewCluster({
  reducedMotion,
  accentHex,
}: {
  reducedMotion: boolean
  accentHex: string
}) {
  const coreRef = React.useRef<THREE.Mesh>(null)
  const wireRef = React.useRef<THREE.Mesh>(null)
  const ring1Ref = React.useRef<THREE.Mesh>(null)
  const ring2Ref = React.useRef<THREE.Mesh>(null)
  const ring3Ref = React.useRef<THREE.Mesh>(null)

  useFrame((_, delta) => {
    if (reducedMotion) return
    const dt = Math.min(delta, 0.05)
    if (coreRef.current) {
      coreRef.current.rotation.y += dt * 0.4
      coreRef.current.rotation.x += dt * 0.18
    }
    if (wireRef.current) {
      wireRef.current.rotation.y -= dt * 0.28
      wireRef.current.rotation.z += dt * 0.14
    }
    if (ring1Ref.current) ring1Ref.current.rotation.z += dt * 0.36
    if (ring2Ref.current) ring2Ref.current.rotation.z -= dt * 0.28
    if (ring3Ref.current) ring3Ref.current.rotation.y += dt * 0.32
  })

  return (
    <group position={[0, 0, 0]} scale={0.78}>
      <mesh position={[0, 0, -0.5]}>
        <circleGeometry args={[2.5, 48]} />
        <meshBasicMaterial color={accentHex} transparent opacity={0.08} />
      </mesh>

      <mesh ref={coreRef}>
        <icosahedronGeometry args={[0.58, 1]} />
        <meshStandardMaterial
          color="#3b82f6"
          emissive={accentHex}
          emissiveIntensity={1.25}
          roughness={0.2}
          metalness={0.65}
        />
      </mesh>

      <mesh ref={wireRef}>
        <icosahedronGeometry args={[0.88, 1]} />
        <meshBasicMaterial color={accentHex} wireframe transparent opacity={0.45} />
      </mesh>

      <mesh ref={ring1Ref} rotation={[Math.PI / 2.6, 0.3, 0]}>
        <torusGeometry args={[1.28, 0.014, 14, 84]} />
        <meshBasicMaterial color="#22d3ee" transparent opacity={0.7} />
      </mesh>
      <mesh ref={ring2Ref} rotation={[-Math.PI / 3.1, -0.45, 0]}>
        <torusGeometry args={[1.58, 0.012, 14, 84]} />
        <meshBasicMaterial color="#10b981" transparent opacity={0.55} />
      </mesh>
      <mesh ref={ring3Ref} rotation={[0.45, Math.PI / 4, 0]}>
        <torusGeometry args={[1.86, 0.008, 12, 84]} />
        <meshBasicMaterial color="#8b5cf6" transparent opacity={0.45} />
      </mesh>

      {HERO_CARDS.map((c, idx) => (
        <FloatingCard
          key={c.id}
          spec={c}
          phase={idx * 1.4}
          reducedMotion={reducedMotion}
        />
      ))}

      <GlowingLink start={[-2.1, 1.05, -0.2]} end={[0, 0, 0]} color="#8b5cf6" speed={0.34} phase={0.1} reducedMotion={reducedMotion} />
      <GlowingLink start={[0, 0, 0]} end={[2.1, 1.0, -0.1]} color="#22d3ee" speed={0.34} phase={0.45} reducedMotion={reducedMotion} />
      <GlowingLink start={[-2.0, -1.05, 0.3]} end={[0, 0, 0]} color="#f59e0b" speed={0.28} phase={0.7} reducedMotion={reducedMotion} />
      <GlowingLink start={[0, 0, 0]} end={[2.0, -1.0, 0.25]} color="#10b981" speed={0.36} phase={0.25} reducedMotion={reducedMotion} />
    </group>
  )
}

function DocumentsScanCluster({ reducedMotion }: { reducedMotion: boolean }) {
  const beamRef = React.useRef<THREE.Mesh>(null)
  const planesRef = React.useRef<THREE.Group>(null)

  useFrame((state) => {
    if (reducedMotion) return
    const t = state.clock.getElapsedTime()
    if (beamRef.current) {
      beamRef.current.position.y = Math.sin(t * 1.4) * 1.15
    }
    if (planesRef.current) {
      planesRef.current.rotation.y = Math.sin(t * 0.35) * 0.12
    }
  })

  return (
    <group position={[-6.4, 0.3, -2.5]}>
      <group ref={planesRef}>
        {[-1.3, 0, 1.3].map((x, idx) => (
          <group key={idx} position={[x, idx === 1 ? 0.2 : -0.15, -idx * 0.45]}>
            <mesh>
              <boxGeometry args={[1.1, 1.45, 0.04]} />
              <meshStandardMaterial
                color={idx === 1 ? '#8b5cf6' : '#3b82f6'}
                emissive={idx === 1 ? '#8b5cf6' : '#22d3ee'}
                emissiveIntensity={0.35}
                transparent
                opacity={0.45}
              />
            </mesh>
            <mesh position={[0, 0, 0]}>
              <boxGeometry args={[1.14, 1.49, 0.05]} />
              <meshBasicMaterial color="#93c5fd" wireframe transparent opacity={0.35} />
            </mesh>
          </group>
        ))}
      </group>
      <mesh ref={beamRef} position={[0, 0, 0.35]}>
        <boxGeometry args={[4.4, 0.04, 1.8]} />
        <meshBasicMaterial color="#22d3ee" transparent opacity={0.75} />
      </mesh>
    </group>
  )
}

function OcrExtractionCluster({ reducedMotion }: { reducedMotion: boolean }) {
  const scannerRef = React.useRef<THREE.Mesh>(null)
  const nodesRef = React.useRef<THREE.Group>(null)

  useFrame((state) => {
    if (reducedMotion) return
    const t = state.clock.getElapsedTime()
    if (scannerRef.current) {
      scannerRef.current.position.z = -10.5 + Math.sin(t * 1.5) * 1.1
    }
    if (nodesRef.current) {
      nodesRef.current.children.forEach((child, i) => {
        child.position.y = 0.75 + Math.sin(t * 1.4 + i) * 0.22
      })
    }
  })

  return (
    <group position={[0, 0.2, -10.5]}>
      <mesh rotation={[-Math.PI / 2.4, 0, 0]}>
        <planeGeometry args={[4.0, 2.8]} />
        <meshStandardMaterial
          color="#1e1b4b"
          emissive="#4f46e5"
          emissiveIntensity={0.35}
          transparent
          opacity={0.55}
        />
      </mesh>
      <mesh ref={scannerRef} position={[0, 0.2, 0]}>
        <boxGeometry args={[4.2, 0.04, 0.14]} />
        <meshBasicMaterial color="#22d3ee" transparent opacity={0.85} />
      </mesh>
      <group ref={nodesRef}>
        {[-1.2, -0.4, 0.4, 1.2].map((x, idx) => (
          <mesh key={idx} position={[x, 0.8, 0]}>
            <octahedronGeometry args={[0.18, 0]} />
            <meshStandardMaterial
              color="#3b82f6"
              emissive="#22d3ee"
              emissiveIntensity={0.8}
            />
          </mesh>
        ))}
      </group>
    </group>
  )
}

function NetworkGraphCluster({ reducedMotion }: { reducedMotion: boolean }) {
  const groupRef = React.useRef<THREE.Group>(null)
  const nodes: [number, number, number][] = React.useMemo(
    () => [
      [0, 1.4, 0],
      [-1.7, 0.2, 0.8],
      [1.6, 0.3, -0.6],
      [-0.7, -1.2, 0.4],
      [1.5, -1.1, 0.7],
    ],
    [],
  )
  const edges: [number, number][] = [
    [0, 1],
    [0, 2],
    [2, 3],
    [2, 4],
    [1, 3],
  ]

  useFrame((state) => {
    if (reducedMotion || !groupRef.current) return
    const t = state.clock.getElapsedTime()
    groupRef.current.rotation.y = Math.sin(t * 0.25) * 0.28
  })

  return (
    <group position={[6.8, 0.0, -15.5]} ref={groupRef}>
      {nodes.map((pos, idx) => (
        <mesh key={idx} position={pos}>
          <dodecahedronGeometry args={[0.32, 0]} />
          <meshStandardMaterial
            color={idx === 2 ? '#22d3ee' : idx >= 3 ? '#10b981' : '#8b5cf6'}
            emissive={idx === 2 ? '#22d3ee' : idx >= 3 ? '#10b981' : '#8b5cf6'}
            emissiveIntensity={0.65}
          />
        </mesh>
      ))}
      {edges.map(([a, b], idx) => (
        <GlowingLink
          key={idx}
          start={nodes[a]}
          end={nodes[b]}
          color={idx >= 2 ? '#10b981' : '#8b5cf6'}
          speed={0.35}
          phase={idx * 0.2}
          reducedMotion={reducedMotion}
        />
      ))}
    </group>
  )
}

function ReconciliationAndVerificationCluster({
  mode,
  reducedMotion,
}: {
  mode: SceneThemeMode
  reducedMotion: boolean
}) {
  const pulseRef = React.useRef<THREE.Mesh>(null)
  const warnRingRef = React.useRef<THREE.Mesh>(null)

  useFrame((state) => {
    if (reducedMotion) return
    const t = state.clock.getElapsedTime()
    const scale = 1 + Math.sin(t * 2.2) * 0.14
    if (pulseRef.current) pulseRef.current.scale.setScalar(scale)
    if (warnRingRef.current) {
      warnRingRef.current.rotation.z = t * 0.6
      warnRingRef.current.scale.setScalar(1 + Math.cos(t * 2.5) * 0.1)
    }
  })

  const isVer = mode === 'verification'
  const isDisc = mode === 'discrepancies'
  const beamColor = isDisc ? '#ef4444' : isVer ? '#f59e0b' : '#10b981'

  return (
    <group position={[0.0, 0.0, -22.2]}>
      <mesh position={[-2.1, 0.2, 0]}>
        <boxGeometry args={[1.0, 1.4, 0.2]} />
        <meshStandardMaterial
          color="#22d3ee"
          emissive="#0891b2"
          emissiveIntensity={0.55}
          transparent
          opacity={0.7}
        />
      </mesh>
      <mesh position={[2.1, -0.1, 0]}>
        <cylinderGeometry args={[0.62, 0.62, 0.45, 28]} />
        <meshStandardMaterial
          color={isDisc ? '#f97316' : '#10b981'}
          emissive={isDisc ? '#ef4444' : '#10b981'}
          emissiveIntensity={0.6}
          transparent
          opacity={0.75}
        />
      </mesh>

      <mesh ref={pulseRef} position={[0, 0.05, 0]}>
        <torusGeometry args={[0.75, 0.03, 14, 48]} />
        <meshBasicMaterial color={beamColor} transparent opacity={0.75} />
      </mesh>
      <mesh ref={warnRingRef} position={[0, 0.05, 0]} rotation={[0.5, 0.5, 0]}>
        <torusGeometry args={[1.1, 0.015, 12, 48]} />
        <meshBasicMaterial
          color={isDisc ? '#f97316' : isVer ? '#fbbf24' : '#22d3ee'}
          transparent
          opacity={0.5}
        />
      </mesh>

      <GlowingLink
        start={[-1.6, 0.2, 0]}
        end={[1.6, -0.1, 0]}
        color={beamColor}
        speed={0.45}
        phase={0.0}
        reducedMotion={reducedMotion}
      />
      <GlowingLink
        start={[1.6, 0.1, 0.2]}
        end={[-1.6, 0.3, 0.2]}
        color="#22d3ee"
        speed={0.38}
        phase={0.5}
        reducedMotion={reducedMotion}
      />
    </group>
  )
}

function IntelligenceChartsCluster({ reducedMotion }: { reducedMotion: boolean }) {
  const barsRef = React.useRef<THREE.Group>(null)
  const heights = [0.9, 1.4, 1.15, 1.9, 2.35, 2.8]

  useFrame((state) => {
    if (reducedMotion || !barsRef.current) return
    const t = state.clock.getElapsedTime()
    barsRef.current.children.forEach((bar, i) => {
      bar.scale.y = 1 + Math.sin(t * 1.4 + i * 0.7) * 0.12
    })
  })

  const trendPoints = React.useMemo(
    () =>
      heights.map(
        (h, i) => new THREE.Vector3((i - 2.5) * 0.85, h * 0.75 - 0.5, 0.45),
      ),
    [],
  )

  return (
    <group position={[0.0, 0.3, -29.0]}>
      <group ref={barsRef}>
        {heights.map((h, i) => (
          <mesh key={i} position={[(i - 2.5) * 0.85, h / 2 - 0.9, 0]}>
            <boxGeometry args={[0.48, h, 0.48]} />
            <meshStandardMaterial
              color={i % 2 === 0 ? '#10b981' : '#22d3ee'}
              emissive={i % 2 === 0 ? '#10b981' : '#22d3ee'}
              emissiveIntensity={0.45}
              transparent
              opacity={0.72}
            />
          </mesh>
        ))}
      </group>
      <Line
        points={trendPoints}
        color="#3b82f6"
        lineWidth={2.2}
        transparent
        opacity={0.85}
      />
    </group>
  )
}

function ContinuousDirector({
  reducedMotion,
  enableBloom,
  isDark,
}: {
  reducedMotion: boolean
  enableBloom: boolean
  isDark: boolean
}) {
  const { sceneMode, scrollProgressRef } = useSceneTheme()
  const mouseLightRef = React.useRef<THREE.PointLight>(null)
  const camTarget = React.useMemo(() => new THREE.Vector3(), [])
  const lookTarget = React.useMemo(() => new THREE.Vector3(), [])
  const currentLook = React.useMemo(() => new THREE.Vector3(-2.6, 0, 0), [])
  const fogColor = React.useMemo(() => new THREE.Color('#05070d'), [])
  const targetFog = React.useMemo(() => new THREE.Color(), [])
  const fwdVec = React.useMemo(() => new THREE.Vector3(), [])
  const rightVec = React.useMemo(() => new THREE.Vector3(), [])
  const worldUp = React.useMemo(() => new THREE.Vector3(0, 1, 0), [])

  const { camCurve, lookCurve } = React.useMemo(() => {
    const cCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, 0, 7.6),
      new THREE.Vector3(-4.6, 1.5, 3.0),
      new THREE.Vector3(0.0, 2.0, -5.2),
      new THREE.Vector3(6.4, 1.3, -9.4),
      new THREE.Vector3(0.2, 0.9, -16.4),
      new THREE.Vector3(-1.8, 2.0, -22.6),
    ])
    const lCurve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0, 0, 0),
      new THREE.Vector3(-6.4, 0.3, -2.5),
      new THREE.Vector3(0, 0.2, -10.5),
      new THREE.Vector3(6.8, 0.0, -15.5),
      new THREE.Vector3(0.0, 0.0, -22.2),
      new THREE.Vector3(0.0, 0.3, -29.0),
    ])
    return { camCurve: cCurve, lookCurve: lCurve }
  }, [])

  useFrame((state, delta) => {
    const dt = Math.min(delta, 0.06)
    const t = reducedMotion ? 0 : state.clock.getElapsedTime()
    const pal = MODE_PALETTES[sceneMode]

    targetFog.set(pal.fog)
    fogColor.lerp(targetFog, dt * 3.0)
    if (state.scene.fog) {
      ;(state.scene.fog as THREE.Fog).color.copy(fogColor)
    }

    if (mouseLightRef.current && !reducedMotion) {
      mouseLightRef.current.position.x = THREE.MathUtils.lerp(
        mouseLightRef.current.position.x,
        state.pointer.x * 5.5,
        dt * 4,
      )
      mouseLightRef.current.position.y = THREE.MathUtils.lerp(
        mouseLightRef.current.position.y,
        state.pointer.y * 3.5,
        dt * 4,
      )
    }

    if (sceneMode === 'home') {
      const p = Math.max(0, Math.min(1, scrollProgressRef.current))
      camCurve.getPointAt(p, camTarget)
      lookCurve.getPointAt(p, lookTarget)
      if (!reducedMotion) {
        camTarget.x += state.pointer.x * 0.35 + Math.sin(t * 0.45) * 0.14
        camTarget.y += state.pointer.y * 0.22 + Math.cos(t * 0.35) * 0.1
      }
    } else {
      camTarget.set(...pal.camPos)
      lookTarget.set(...pal.lookAt)
      if (!reducedMotion) {
        camTarget.x += Math.sin(t * 0.32) * 0.22 + state.pointer.x * 0.16
        camTarget.y += Math.cos(t * 0.25) * 0.14 + state.pointer.y * 0.12
      }
    }

    fwdVec.subVectors(lookTarget, camTarget).normalize()
    rightVec.crossVectors(fwdVec, worldUp).normalize()

    const aspect = state.size.width / Math.max(1, state.size.height)
    const pullback = aspect < 1.0 ? 5.2 : 3.8
    camTarget.addScaledVector(fwdVec, -pullback)

    const rightSideOffset =
      aspect >= 1.45 ? 2.75 : aspect >= 1.2 ? 1.95 : 0
    if (rightSideOffset > 0) {
      camTarget.addScaledVector(rightVec, -rightSideOffset)
      lookTarget.addScaledVector(rightVec, -rightSideOffset)
    }

    const lerpRate = reducedMotion ? 1 : Math.min(1, dt * 3.2)
    state.camera.position.lerp(camTarget, lerpRate)
    currentLook.lerp(lookTarget, lerpRate)
    state.camera.lookAt(currentLook)
  })

  const pal = MODE_PALETTES[sceneMode]

  return (
    <>
      <fog attach="fog" args={[isDark ? '#05070d' : '#e8eff8', 8, 28]} />
      <ambientLight intensity={isDark ? 0.65 : 0.95} />
      <pointLight
        ref={mouseLightRef}
        position={[0, 1, 5]}
        intensity={isDark ? 1.55 : 1.1}
        color={isDark ? '#22d3ee' : '#2563eb'}
      />
      <pointLight position={[5, 5, 6]} intensity={isDark ? 1.7 : 1.2} color={pal.primary} />
      <pointLight position={[-6, -3, -10]} intensity={isDark ? 1.3 : 1.0} color={pal.secondary} />
      <pointLight position={[0, 4, -22]} intensity={isDark ? 1.4 : 1.0} color={pal.primary} />

      <InstancedAmbientParticles
        reducedMotion={reducedMotion}
        accentHex={isDark ? pal.primary : '#2563eb'}
      />
      <HeroAndOverviewCluster
        reducedMotion={reducedMotion}
        accentHex={pal.primary}
      />
      <DocumentsScanCluster reducedMotion={reducedMotion} />
      <OcrExtractionCluster reducedMotion={reducedMotion} />
      <NetworkGraphCluster reducedMotion={reducedMotion} />
      <ReconciliationAndVerificationCluster
        mode={sceneMode}
        reducedMotion={reducedMotion}
      />
      <IntelligenceChartsCluster reducedMotion={reducedMotion} />

      {enableBloom && isDark ? (
        <EffectComposer multisampling={0}>
          <Bloom
            mipmapBlur
            luminanceThreshold={0.78}
            luminanceSmoothing={0.25}
            intensity={0.38}
          />
        </EffectComposer>
      ) : null}
    </>
  )
}

export function LedgerCanvas3D() {
  const { sceneMode } = useSceneTheme()
  const isDark = useIsDarkTheme()
  const prefersReduced = useReducedMotion()
  const [weakGpu] = React.useState(() => detectWeakGpu())
  const [tabVisible, setTabVisible] = React.useState(
    () => typeof document === 'undefined' || !document.hidden,
  )

  React.useEffect(() => {
    const onVis = () => setTabVisible(!document.hidden)
    document.addEventListener('visibilitychange', onVis)
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])

  const pal = MODE_PALETTES[sceneMode]
  const isWorkspace = sceneMode !== 'home' && sceneMode !== 'login'
  const shouldRender3D = !weakGpu && !prefersReduced

  const lightGradient =
    'radial-gradient(ellipse 75% 55% at 75% 35%, rgba(37,99,235,0.12), transparent 65%), radial-gradient(ellipse 65% 50% at 20% 80%, rgba(14,165,233,0.08), transparent 65%)'

  return (
    <div
      aria-hidden="true"
      className={
        isDark
          ? 'fixed inset-0 z-0 pointer-events-none overflow-hidden bg-[#05070d]'
          : 'fixed inset-0 z-0 pointer-events-none overflow-hidden bg-[#eef3f9]'
      }
    >
      <div
        className="absolute inset-0 transition-all duration-700 ease-out"
        style={{ background: isDark ? pal.gradient : lightGradient }}
      />

      {shouldRender3D ? (
        <Canvas
          dpr={[1, 1.5]}
          frameloop={tabVisible ? 'always' : 'demand'}
          camera={{ position: [-2.6, 0, 11.4], fov: 44 }}
          gl={{
            antialias: true,
            alpha: true,
            powerPreference: 'high-performance',
          }}
        >
          <ContinuousDirector
            reducedMotion={Boolean(prefersReduced)}
            enableBloom={!weakGpu && !prefersReduced}
            isDark={isDark}
          />
        </Canvas>
      ) : (
        <LandingHeroFallback reducedMotion={Boolean(prefersReduced)} />
      )}

      <div
        className="absolute inset-0 transition-opacity duration-500"
        style={{
          backgroundColor: isDark
            ? 'rgba(5, 7, 13, 0.62)'
            : 'rgba(241, 245, 249, 0.72)',
          opacity: isWorkspace
            ? 1
            : sceneMode === 'login'
              ? isDark
                ? 0.56
                : 0.42
              : isDark
                ? 0.34
                : 0.48,
        }}
      />
    </div>
  )
}
