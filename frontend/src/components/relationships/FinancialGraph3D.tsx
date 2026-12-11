import * as React from 'react'
import * as THREE from 'three'
import { supportsWebGL } from '@/components/common/MotionPrimitives'
import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

export interface GraphNodeData {
  id: string
  category: string
  code: string
  sub: string
  status: string
  colorHex: number
  badgeToneClass: string
  pos: [number, number, number]
  shape: 'box' | 'cyl' | 'oct' | 'sphere' | 'wire'
}

export interface GraphEdgeData {
  from: string
  to: string
  label: string
  colorHex: number
  badgeToneClass: string
  dashed: boolean
}

interface ProjectedNode extends GraphNodeData {
  x: number
  y: number
  z: number
}

interface ProjectedEdge {
  label: string
  badgeToneClass: string
  x: number
  y: number
}

type CameraPreset = 'iso' | 'top' | 'side' | 'front'

function Graph2DFallback({
  nodes,
  edges,
  selectedId,
  onSelectNode,
}: {
  nodes: GraphNodeData[]
  edges: GraphEdgeData[]
  selectedId: string
  onSelectNode: (id: string) => void
}) {
  const mapped = React.useMemo(() => {
    return nodes.map((n) => ({
      ...n,
      sx: 360 + n.pos[0] * 62,
      sy: 240 - n.pos[1] * 62,
    }))
  }, [nodes])

  const posMap = new Map(mapped.map((n) => [n.id, n]))

  return (
    <div className="relative w-full h-[520px] rounded-xl border border-outline-variant bg-surface-container-lowest/90 fintech-grid-bg overflow-hidden">
      <svg viewBox="0 0 720 500" className="w-full h-full">
        {edges.map((e, i) => {
          const from = posMap.get(e.from)
          const to = posMap.get(e.to)
          if (!from || !to) return null
          const color = `#${e.colorHex.toString(16).padStart(6, '0')}`
          return (
            <g key={i}>
              <line
                x1={from.sx}
                y1={from.sy}
                x2={to.sx}
                y2={to.sy}
                stroke={color}
                strokeWidth="2"
                strokeDasharray={e.dashed ? '6 4' : undefined}
                strokeOpacity="0.8"
              />
              <text
                x={(from.sx + to.sx) / 2}
                y={(from.sy + to.sy) / 2 - 6}
                fill="var(--ll-chart-text)"
                fontSize="10"
                textAnchor="middle"
                className="font-mono"
              >
                {e.label}
              </text>
            </g>
          )
        })}
      </svg>

      {mapped.map((node) => {
        const isSel = selectedId === node.id
        return (
          <button
            key={node.id}
            type="button"
            onClick={() => onSelectNode(node.id)}
            style={{
              left: `${(node.sx / 720) * 100}%`,
              top: `${(node.sy / 500) * 100}%`,
            }}
            className={cn(
              'absolute -translate-x-1/2 -translate-y-1/2 text-left glass-surface rounded-lg px-3 py-2 cursor-pointer transition-all min-w-[136px]',
              isSel
                ? 'border-primary ring-2 ring-primary/40 z-20 glow-cyan'
                : 'border-outline-variant hover:border-primary/60 z-10',
            )}
          >
            <span
              className={cn(
                'px-1.5 py-0.5 rounded-sm font-label text-[10px]',
                node.badgeToneClass,
              )}
            >
              {node.category}
            </span>
            <p className="font-mono text-xs text-on-surface mt-1">{node.code}</p>
            <p className="font-body text-[11px] text-on-surface-variant">{node.sub}</p>
          </button>
        )
      })}
    </div>
  )
}

export function FinancialGraph3D({
  nodes,
  edges,
  selectedId,
  onSelectNode,
}: {
  nodes: GraphNodeData[]
  edges: GraphEdgeData[]
  selectedId: string
  onSelectNode: (id: string) => void
}) {
  const containerRef = React.useRef<HTMLDivElement>(null)
  const [activePreset, setActivePreset] = React.useState<CameraPreset>('iso')
  const [zoomDist, setZoomDist] = React.useState(12.2)
  const [projections, setProjections] = React.useState<{
    nodes: ProjectedNode[]
    edges: ProjectedEdge[]
  }>({ nodes: [], edges: [] })
  const [webglActive, setWebglActive] = React.useState(() => supportsWebGL())

  const orbitRef = React.useRef({
    theta: 0.42,
    phi: 1.18,
    radius: 12.2,
    dragging: false,
    lastX: 0,
    lastY: 0,
    moved: false,
  })
  const selectedRef = React.useRef(selectedId)
  const ringRef = React.useRef<THREE.Mesh | null>(null)
  const meshesRef = React.useRef<Record<string, THREE.Mesh>>({})

  React.useEffect(() => {
    selectedRef.current = selectedId
    const targetMesh = meshesRef.current[selectedId]
    if (ringRef.current && targetMesh) {
      ringRef.current.position.copy(targetMesh.position)
    }
  }, [selectedId])

  const applyPreset = React.useCallback((presetKey: CameraPreset) => {
    setActivePreset(presetKey)
    const o = orbitRef.current
    if (presetKey === 'iso') {
      o.theta = 0.42
      o.phi = 1.18
      o.radius = 12.2
    } else if (presetKey === 'top') {
      o.theta = 0.01
      o.phi = 0.25
      o.radius = 12.5
    } else if (presetKey === 'side') {
      o.theta = 1.35
      o.phi = 1.32
      o.radius = 12.2
    } else {
      o.theta = 0.0
      o.phi = 1.48
      o.radius = 11.8
    }
    setZoomDist(o.radius)
  }, [])

  const adjustZoom = React.useCallback((delta: number) => {
    const o = orbitRef.current
    o.radius = Math.max(6.2, Math.min(18.0, o.radius + delta))
    setZoomDist(Number(o.radius.toFixed(1)))
  }, [])

  React.useEffect(() => {
    const el = containerRef.current
    if (!el || nodes.length === 0 || !webglActive) return

    let renderer: THREE.WebGLRenderer
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    } catch {
      setWebglActive(false)
      return
    }

    const height = 540
    const initialWidth = el.clientWidth || 680
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2))
    renderer.setSize(initialWidth, height)
    el.innerHTML = ''
    el.appendChild(renderer.domElement)

    const scene = new THREE.Scene()
    const camera = new THREE.PerspectiveCamera(44, initialWidth / height, 0.1, 100)
    const target = new THREE.Vector3(0.6, -0.2, 0.0)

    scene.add(new THREE.AmbientLight(0xdbeafe, 0.85))
    const dirLight = new THREE.DirectionalLight(0x38bdf8, 1.15)
    dirLight.position.set(6, 10, 8)
    scene.add(dirLight)
    const fillLight = new THREE.DirectionalLight(0x10b981, 0.65)
    fillLight.position.set(-6, -4, -6)
    scene.add(fillLight)

    const grid = new THREE.GridHelper(16, 16, 0x22d3ee, 0x1e293b)
    grid.position.set(0.6, -3.7, 0.0)
    scene.add(grid)

    const nodeMap: Record<string, THREE.Mesh> = {}
    const pickables: THREE.Mesh[] = []
    meshesRef.current = {}

    for (const n of nodes) {
      let geom: THREE.BufferGeometry
      if (n.shape === 'cyl') {
        geom = new THREE.CylinderGeometry(0.55, 0.55, 0.48, 28)
      } else if (n.shape === 'oct') {
        geom = new THREE.OctahedronGeometry(0.52, 0)
      } else if (n.shape === 'sphere') {
        geom = new THREE.SphereGeometry(0.45, 24, 24)
      } else if (n.shape === 'wire') {
        geom = new THREE.BoxGeometry(1.0, 0.66, 0.66)
      } else {
        geom = new THREE.BoxGeometry(1.3, 0.66, 0.66)
      }

      const mat =
        n.shape === 'wire'
          ? new THREE.MeshBasicMaterial({ color: n.colorHex, wireframe: true })
          : new THREE.MeshStandardMaterial({
              color: n.colorHex,
              emissive: n.colorHex,
              emissiveIntensity: 0.28,
              roughness: 0.25,
              metalness: 0.35,
            })

      const mesh = new THREE.Mesh(geom, mat)
      mesh.position.set(n.pos[0], n.pos[1], n.pos[2])
      mesh.userData = { nodeId: n.id }
      scene.add(mesh)
      nodeMap[n.id] = mesh
      meshesRef.current[n.id] = mesh
      pickables.push(mesh)

      if (n.shape !== 'wire') {
        const edgesGeom = new THREE.EdgesGeometry(geom)
        const edgesLine = new THREE.LineSegments(
          edgesGeom,
          new THREE.LineBasicMaterial({
            color: 0xe0f2fe,
            transparent: true,
            opacity: 0.4,
          }),
        )
        mesh.add(edgesLine)
      }
    }

    const ringGeom = new THREE.TorusGeometry(0.92, 0.045, 16, 48)
    const ringMat = new THREE.MeshBasicMaterial({ color: 0x22d3ee })
    const ring = new THREE.Mesh(ringGeom, ringMat)
    ring.rotation.x = Math.PI / 2
    const initialMesh = nodeMap[selectedRef.current] ?? pickables[0]
    if (initialMesh) {
      ring.position.copy(initialMesh.position)
    }
    scene.add(ring)
    ringRef.current = ring

    const edgeMidpoints: (GraphEdgeData & { vec: THREE.Vector3 })[] = []
    for (const e of edges) {
      const fromNode = nodes.find((n) => n.id === e.from)
      const toNode = nodes.find((n) => n.id === e.to)
      if (!fromNode || !toNode) continue
      const p1 = new THREE.Vector3(...fromNode.pos)
      const p2 = new THREE.Vector3(...toNode.pos)
      const dir = new THREE.Vector3().subVectors(p2, p1)
      const len = dir.length()
      const mid = new THREE.Vector3().addVectors(p1, p2).multiplyScalar(0.5)

      if (e.dashed) {
        const lineGeom = new THREE.BufferGeometry().setFromPoints([p1, p2])
        const lineMat = new THREE.LineDashedMaterial({
          color: e.colorHex,
          dashSize: 0.25,
          gapSize: 0.15,
        })
        const line = new THREE.Line(lineGeom, lineMat)
        line.computeLineDistances()
        scene.add(line)
      } else {
        const cylGeom = new THREE.CylinderGeometry(
          0.038,
          0.038,
          Math.max(0.1, len - 0.8),
          12,
        )
        const cylMat = new THREE.MeshStandardMaterial({
          color: e.colorHex,
          emissive: e.colorHex,
          emissiveIntensity: 0.35,
          roughness: 0.3,
        })
        const cyl = new THREE.Mesh(cylGeom, cylMat)
        cyl.position.copy(mid)
        cyl.quaternion.setFromUnitVectors(
          new THREE.Vector3(0, 1, 0),
          dir.clone().normalize(),
        )
        scene.add(cyl)

        const coneGeom = new THREE.ConeGeometry(0.13, 0.3, 16)
        const cone = new THREE.Mesh(coneGeom, cylMat)
        const arrowPos = p1
          .clone()
          .addScaledVector(dir.clone().normalize(), Math.max(0.2, len - 0.65))
        cone.position.copy(arrowPos)
        cone.quaternion.setFromUnitVectors(
          new THREE.Vector3(0, 1, 0),
          dir.clone().normalize(),
        )
        scene.add(cone)
      }
      edgeMidpoints.push({ ...e, vec: mid })
    }

    const raycaster = new THREE.Raycaster()
    const pointer = new THREE.Vector2()
    const dom = renderer.domElement

    const onPointerDown = (ev: PointerEvent) => {
      orbitRef.current.dragging = true
      orbitRef.current.moved = false
      orbitRef.current.lastX = ev.clientX
      orbitRef.current.lastY = ev.clientY
    }
    const onPointerMove = (ev: PointerEvent) => {
      if (!orbitRef.current.dragging) return
      const dx = ev.clientX - orbitRef.current.lastX
      const dy = ev.clientY - orbitRef.current.lastY
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) orbitRef.current.moved = true
      orbitRef.current.lastX = ev.clientX
      orbitRef.current.lastY = ev.clientY
      orbitRef.current.theta -= dx * 0.008
      orbitRef.current.phi = Math.max(
        0.2,
        Math.min(2.6, orbitRef.current.phi - dy * 0.008),
      )
    }
    const onPointerUp = (ev: PointerEvent) => {
      const wasClick = !orbitRef.current.moved
      orbitRef.current.dragging = false
      if (!wasClick) return
      const rect = dom.getBoundingClientRect()
      pointer.x = ((ev.clientX - rect.left) / rect.width) * 2 - 1
      pointer.y = -((ev.clientY - rect.top) / rect.height) * 2 + 1
      raycaster.setFromCamera(pointer, camera)
      const hits = raycaster.intersectObjects(pickables, false)
      const hitId = hits[0]?.object?.userData?.nodeId as string | undefined
      if (hitId) {
        onSelectNode(hitId)
      }
    }
    const onWheel = (ev: WheelEvent) => {
      ev.preventDefault()
      adjustZoom(ev.deltaY * 0.004)
    }

    dom.addEventListener('pointerdown', onPointerDown)
    window.addEventListener('pointermove', onPointerMove)
    window.addEventListener('pointerup', onPointerUp)
    dom.addEventListener('wheel', onWheel, { passive: false })

    const onResize = () => {
      if (!el) return
      const w = el.clientWidth || 680
      camera.aspect = w / height
      camera.updateProjectionMatrix()
      renderer.setSize(w, height)
    }
    window.addEventListener('resize', onResize)

    let animId = 0
    let frameCount = 0
    const animate = () => {
      animId = requestAnimationFrame(animate)
      const { theta, phi, radius } = orbitRef.current
      camera.position.x = target.x + radius * Math.sin(phi) * Math.sin(theta)
      camera.position.y = target.y + radius * Math.cos(phi)
      camera.position.z = target.z + radius * Math.sin(phi) * Math.cos(theta)
      camera.lookAt(target)
      renderer.render(scene, camera)

      frameCount++
      if (frameCount % 2 === 1) {
        const w = el.clientWidth || 680
        const projectedNodes: ProjectedNode[] = nodes.map((n) => {
          const v = new THREE.Vector3(
            n.pos[0],
            n.pos[1] + 0.55,
            n.pos[2],
          ).project(camera)
          return {
            ...n,
            x: (v.x * 0.5 + 0.5) * w,
            y: (-v.y * 0.5 + 0.5) * height,
            z: v.z,
          }
        })
        const projectedEdges: ProjectedEdge[] = edgeMidpoints.map((em) => {
          const v = em.vec.clone().project(camera)
          return {
            label: em.label,
            badgeToneClass: em.badgeToneClass,
            x: (v.x * 0.5 + 0.5) * w,
            y: (-v.y * 0.5 + 0.5) * height,
          }
        })
        setProjections({ nodes: projectedNodes, edges: projectedEdges })
      }
    }
    animate()

    return () => {
      cancelAnimationFrame(animId)
      dom.removeEventListener('pointerdown', onPointerDown)
      window.removeEventListener('pointermove', onPointerMove)
      window.removeEventListener('pointerup', onPointerUp)
      dom.removeEventListener('wheel', onWheel)
      window.removeEventListener('resize', onResize)
      renderer.dispose()
    }
  }, [nodes, edges, onSelectNode, adjustZoom, webglActive])

  const presetButton = (key: CameraPreset, label: string) => (
    <Button
      key={key}
      size="sm"
      variant={activePreset === key ? 'primary' : 'outline'}
      onClick={() => applyPreset(key)}
      className="text-label-sm"
    >
      {label}
    </Button>
  )

  return (
    <div className="flex flex-col gap-gutter-md">
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div>
          <div className="flex items-center gap-gutter-sm">
            <h2 className="font-title text-title-md text-on-surface">
              3D Evidence Graph (PO → GRN / Invoice → Match → Verification / Bank Txn)
            </h2>
            <span className="px-gutter-xs py-0.5 rounded-full bg-info-container text-on-info-container border border-info/30 font-mono text-[11px]">
              {webglActive ? 'WebGL 3D' : '2D Fallback'}
            </span>
          </div>
          <p className="font-body text-body-sm text-on-surface-variant">
            Drag to orbit 360° in 3D space, scroll to zoom, or click any node
            to inspect backend evidence.
          </p>
        </div>

        {webglActive ? (
          <div
            className="flex flex-wrap items-center gap-gutter-xs"
            role="group"
            aria-label="3D camera controls"
          >
            {presetButton('iso', 'Isometric')}
            {presetButton('top', 'Top-Down')}
            {presetButton('side', 'Side')}
            {presetButton('front', 'Front')}
            <Button
              size="sm"
              variant="outline"
              title="Zoom In"
              onClick={() => adjustZoom(-1.2)}
              className="font-mono text-mono-sm"
            >
              +
            </Button>
            <Button
              size="sm"
              variant="outline"
              title="Zoom Out"
              onClick={() => adjustZoom(1.2)}
              className="font-mono text-mono-sm"
            >
              −
            </Button>
          </div>
        ) : null}
      </div>

      {!webglActive ? (
        <Graph2DFallback
          nodes={nodes}
          edges={edges}
          selectedId={selectedId}
          onSelectNode={onSelectNode}
        />
      ) : (
        <div
          className="relative bg-surface-container-lowest/90 border border-cyan-400/20 rounded-xl overflow-hidden select-none fintech-grid-bg"
          style={{ height: '540px' }}
        >
          <div
            ref={containerRef}
            className="w-full h-full cursor-grab active:cursor-grabbing"
          />

          {projections.edges.map((edge, idx) => (
            <div
              key={`edge-${idx}`}
              className={cn(
                'pointer-events-none z-30 absolute -translate-x-1/2 -translate-y-1/2 px-2 py-0.5 rounded-full font-mono text-[11px] border shadow-sm whitespace-nowrap opacity-95 backdrop-blur-md',
                edge.badgeToneClass,
              )}
              style={{ left: `${edge.x}px`, top: `${edge.y}px` }}
            >
              {edge.label}
            </div>
          ))}

          {projections.nodes.map((node) => {
            const isSel = selectedId === node.id
            return (
              <button
                key={node.id}
                type="button"
                onClick={() => onSelectNode(node.id)}
                className={cn(
                  'absolute -translate-x-1/2 -translate-y-full text-left glass-surface rounded-lg px-2.5 py-1.5 shadow-lg cursor-pointer transition-all duration-state-change',
                  isSel
                    ? 'border-primary ring-2 ring-primary/35 z-20 glow-cyan'
                    : 'border-outline-variant hover:border-primary/60 z-10',
                )}
                style={{
                  left: `${node.x}px`,
                  top: `${node.y}px`,
                  minWidth: '140px',
                }}
              >
                <div className="flex items-center justify-between gap-gutter-xs">
                  <span
                    className={cn(
                      'px-1.5 py-0.5 rounded-sm font-label text-[10px] border',
                      node.badgeToneClass,
                    )}
                  >
                    {node.category}
                  </span>
                  {isSel ? (
                    <span className="font-mono text-[10px] text-primary">
                      Active
                    </span>
                  ) : null}
                </div>
                <p className="font-mono text-xs text-on-surface mt-0.5 whitespace-nowrap">
                  {node.code}
                </p>
                <p className="font-body text-[11px] text-on-surface-variant tabular-nums whitespace-nowrap">
                  {node.sub}
                </p>
              </button>
            )
          })}

          <div className="pointer-events-none absolute bottom-3 left-3 px-3 py-1 rounded-full glass-surface font-mono text-[11px] text-on-surface-variant">
            3D Orbit · {zoomDist}m · {nodes.length} Nodes / {edges.length} Edges
          </div>
        </div>
      )}
    </div>
  )
}
