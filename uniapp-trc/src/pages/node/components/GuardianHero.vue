<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'

const webglReady = ref(false)
let cleanup: (() => void) | null = null

onMounted(async () => {
  // #ifdef H5
  const host = document.getElementById('guardian-hero')
  if (!host)
    return
  try {
    // 用 fetch + blob 导入：uni-app 的 static 目录不是 Vite 模块图的一部分，
    // 直接 import('/static/...') 会被加上 ?import 后 404。
    const base = import.meta.env.BASE_URL || '/'
    const response = await fetch(`${base}static/vendor/three.module.min.js`)
    if (!response.ok)
      throw new Error(`three.js ${response.status}`)
    const source = await response.text()
    const blobUrl = URL.createObjectURL(new Blob([source], { type: 'text/javascript' }))
    let THREE: any
    try {
      THREE = await import(/* @vite-ignore */ blobUrl)
    }
    finally {
      URL.revokeObjectURL(blobUrl)
    }
    cleanup = mountScene(THREE, host)
    webglReady.value = true
  }
  catch (error) {
    console.warn('Time-river sentinel unavailable:', error)
  }
  // #endif
})

onUnmounted(() => {
  cleanup?.()
  cleanup = null
})

function dotTexture(THREE: any) {
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = 128
  const ctx = canvas.getContext('2d')!
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64)
  g.addColorStop(0, 'rgba(255,255,255,1)')
  g.addColorStop(0.24, 'rgba(160,245,255,.9)')
  g.addColorStop(0.52, 'rgba(70,180,255,.32)')
  g.addColorStop(1, 'rgba(20,80,160,0)')
  ctx.fillStyle = g
  ctx.fillRect(0, 0, 128, 128)
  const tex = new THREE.CanvasTexture(canvas)
  tex.colorSpace = THREE.SRGBColorSpace
  return tex
}

function mountScene(THREE: any, host: HTMLElement) {
  const canvas = document.createElement('canvas')
  canvas.style.cssText = 'position:absolute;inset:0;width:100%;height:100%;display:block;pointer-events:none'
  host.appendChild(canvas)

  const renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true })
  renderer.setClearColor(0x000000, 0)
  renderer.outputColorSpace = THREE.SRGBColorSpace
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.15

  const scene = new THREE.Scene()
  scene.fog = new THREE.FogExp2(0x050a14, 0.038)
  const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 100)
  const world = new THREE.Group()
  scene.add(world)
  const lookAt = new THREE.Vector3(0.72, 0, 0)
  const upZ = new THREE.Vector3(0, 0, 1)

  const glowTex = dotTexture(THREE)
  const starCount = innerWidth < 760 ? 500 : 1050
  const starPos = new Float32Array(starCount * 3)
  for (let i = 0; i < starCount; i++) {
    starPos[i * 3] = (Math.random() - 0.5) * 44
    starPos[i * 3 + 1] = (Math.random() - 0.5) * 28
    starPos[i * 3 + 2] = -5 - Math.random() * 30
  }
  const starsGeo = new THREE.BufferGeometry()
  starsGeo.setAttribute('position', new THREE.BufferAttribute(starPos, 3))
  const stars = new THREE.Points(starsGeo, new THREE.PointsMaterial({
    color: 0x9fccf3, size: 0.05, transparent: true, opacity: 0.78,
    blending: THREE.AdditiveBlending, depthWrite: false,
  }))
  world.add(stars)

  const grid = new THREE.GridHelper(22, 44, 0x2b6a95, 0x102539)
  grid.position.set(0.4, -2.55, -1.5)
  grid.material.transparent = true
  grid.material.opacity = 0.2
  grid.material.depthWrite = false
  world.add(grid)

  const guardian = new THREE.Group()
  guardian.position.set(2.05, 0.05, 0)
  world.add(guardian)

  const heart = new THREE.Mesh(
    new THREE.IcosahedronGeometry(0.46, 1),
    new THREE.MeshBasicMaterial({
      color: 0xc8feff, transparent: true, opacity: 0.46,
      blending: THREE.AdditiveBlending, depthWrite: false,
    }),
  )
  guardian.add(heart)

  const coreGeo = new THREE.IcosahedronGeometry(1.02, 1)
  const core = new THREE.Mesh(coreGeo, new THREE.MeshStandardMaterial({
    color: 0x0b2235, emissive: 0x1b7fa4, emissiveIntensity: 0.62,
    metalness: 0.82, roughness: 0.24, flatShading: true,
  }))
  guardian.add(core)
  core.add(new THREE.LineSegments(new THREE.EdgesGeometry(coreGeo), new THREE.LineBasicMaterial({
    color: 0xa5fbff, transparent: true, opacity: 0.82,
    blending: THREE.AdditiveBlending, depthWrite: false,
  })))

  const cage = new THREE.Mesh(
    new THREE.IcosahedronGeometry(1.62, 1),
    new THREE.MeshBasicMaterial({
      color: 0x64dcff, wireframe: true, transparent: true, opacity: 0.15,
      blending: THREE.AdditiveBlending, depthWrite: false,
    }),
  )
  guardian.add(cage)

  const halo = new THREE.Sprite(new THREE.SpriteMaterial({
    map: glowTex, color: 0x4fe9ff, transparent: true, opacity: 0.42,
    blending: THREE.AdditiveBlending, depthWrite: false,
  }))
  halo.scale.set(4.8, 4.8, 1)
  guardian.add(halo)

  function makeRing(radius: number, color: number, opacity: number,
    rx: number, ry: number, rz: number, ticks: number) {
    const grp = new THREE.Group()
    grp.rotation.set(rx, ry, rz)
    grp.add(new THREE.Mesh(
      new THREE.TorusGeometry(radius, 0.008, 6, 200),
      new THREE.MeshBasicMaterial({
        color, transparent: true, opacity,
        blending: THREE.AdditiveBlending, depthWrite: false,
      }),
    ))
    const tickMat = new THREE.MeshBasicMaterial({
      color, transparent: true, opacity: opacity * 0.9,
      blending: THREE.AdditiveBlending, depthWrite: false,
    })
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2
      const long = ticks > 20 && i % 5 === 0
      const tick = new THREE.Mesh(
        new THREE.BoxGeometry(long ? 0.012 : 0.006, long ? 0.13 : 0.065, 0.006),
        tickMat,
      )
      tick.position.set(Math.cos(a) * radius, Math.sin(a) * radius, 0)
      tick.rotation.z = a - Math.PI / 2
      grp.add(tick)
    }
    guardian.add(grp)
    return grp
  }

  const clockRing = makeRing(2.38, 0x7ceaff, 0.72, 0, 0, 0, 60)
  const rings = [
    makeRing(2.02, 0x8facff, 0.46, Math.PI / 2.7, 0.2, 0.16, 12),
    makeRing(2.78, 0x45f0cf, 0.38, -Math.PI / 3.1, -0.35, -0.32, 12),
  ]

  const orbiters: any[] = []
  const orbCount = innerWidth < 760 ? 9 : 16
  for (let i = 0; i < orbCount; i++) {
    const mesh = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.05 + Math.random() * 0.035, 0),
      new THREE.MeshBasicMaterial({
        color: i % 4 === 0 ? 0xc2adff : 0xa8ffff,
        transparent: true, opacity: 1,
        blending: THREE.AdditiveBlending, depthWrite: false,
      }),
    )
    guardian.add(mesh)
    orbiters.push({
      mesh,
      r: 1.32 + Math.random() * 1.4,
      y: (Math.random() - 0.5) * 1.1,
      phase: Math.random() * Math.PI * 2,
      speed: 0.18 + Math.random() * 0.3,
    })
  }

  scene.add(new THREE.HemisphereLight(0x9fd8ff, 0x07101c, 0.95))
  const key = new THREE.DirectionalLight(0xc5edff, 2.4)
  key.position.set(4.5, 5.5, 6)
  scene.add(key)
  const rim = new THREE.PointLight(0x3d7dff, 52, 24, 2)
  rim.position.set(-4.5, 2.5, 3.5)
  scene.add(rim)
  const glowLight = new THREE.PointLight(0x5cf5ff, 24, 8, 2)
  guardian.add(glowLight)

  const curve = new THREE.CatmullRomCurve3([
    new THREE.Vector3(-8.5, -1.9, -3.2), new THREE.Vector3(-5.2, -1.65, -1.4),
    new THREE.Vector3(-2.0, -1.9, 0.2), new THREE.Vector3(0.8, -1.55, 1.0),
    new THREE.Vector3(3.6, -1.9, 0.3), new THREE.Vector3(6.2, -1.7, -1.6),
    new THREE.Vector3(8.8, -2.05, -3.4),
  ], false, 'catmullrom', 0.25)

  const riverMat = new THREE.ShaderMaterial({
    uniforms: {
      uTime: { value: 0 },
      uColorA: { value: new THREE.Color(0x0a4268) },
      uColorB: { value: new THREE.Color(0x74fbff) },
    },
    vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `precision highp float;
      uniform float uTime; uniform vec3 uColorA; uniform vec3 uColorB; varying vec2 vUv;
      void main(){
        float f = fract(vUv.x * 5.0 - uTime * 0.16);
        float pulse = smoothstep(0.0, 0.10, f) * (1.0 - smoothstep(0.10, 0.34, f));
        float edge = smoothstep(0.0, 0.10, vUv.y) * smoothstep(1.0, 0.90, vUv.y);
        gl_FragColor = vec4(mix(uColorA, uColorB, pulse), (0.14 + 0.62 * pulse) * edge);
      }`,
    transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide,
  })
  world.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 220, 0.036, 6, false), riverMat))
  world.add(new THREE.Mesh(
    new THREE.TubeGeometry(curve, 160, 0.14, 6, false),
    new THREE.MeshBasicMaterial({
      color: 0x1f7ca5, transparent: true, opacity: 0.055,
      blending: THREE.AdditiveBlending, depthWrite: false,
    }),
  ))

  const flowCount = innerWidth < 760 ? 70 : 140
  const flowPositions = new Float32Array(flowCount * 3)
  const flowGeo = new THREE.BufferGeometry()
  flowGeo.setAttribute('position', new THREE.BufferAttribute(flowPositions, 3))
  const flowData: any[] = []
  for (let i = 0; i < flowCount; i++) {
    flowData.push({
      phase: Math.random(),
      speed: 0.025 + Math.random() * 0.03,
      offset: (Math.random() - 0.5) * 0.085,
    })
  }
  world.add(new THREE.Points(flowGeo, new THREE.PointsMaterial({
    color: 0xaaffff, size: 0.045, map: glowTex, transparent: true, opacity: 0.92,
    blending: THREE.AdditiveBlending, depthWrite: false,
  })))

  const blocks: any[] = []
  const blockCount = innerWidth < 760 ? 9 : 16
  for (let i = 0; i < blockCount; i++) {
    const size = 0.07 + Math.random() * 0.06
    const geo = new THREE.BoxGeometry(size, size, size)
    const mesh = new THREE.Mesh(geo, new THREE.MeshBasicMaterial({
      color: i % 6 === 0 ? 0xc7b0ff : 0x9ffcff,
      transparent: true, opacity: 1,
      blending: THREE.AdditiveBlending, depthWrite: false,
    }))
    mesh.add(new THREE.LineSegments(new THREE.EdgesGeometry(geo), new THREE.LineBasicMaterial({
      color: i % 6 === 0 ? 0xe0d6ff : 0xd8ffff,
      transparent: true, opacity: 0.8,
      blending: THREE.AdditiveBlending, depthWrite: false,
    })))
    world.add(mesh)
    blocks.push({
      mesh,
      phase: i / blockCount + Math.random() * 0.02,
      speed: 0.012 + Math.random() * 0.014,
      wobble: Math.random() * Math.PI * 2,
    })
  }

  let width = 1
  let height = 1
  let active = true
  let visible = true
  let raf = 0
  let last = 0
  let elapsed = 0
  const pointer = { x: 0, y: 0, sx: 0, sy: 0 }
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches

  function layout() {
    width = Math.max(1, host.clientWidth)
    height = Math.max(1, host.clientHeight)
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, width < 760 ? 1.5 : 2))
    renderer.setSize(width, height, false)
    camera.aspect = width / height
    camera.updateProjectionMatrix()
    const small = width < 800
    const mid = width >= 800 && width < 1250
    guardian.position.x = small ? 0 : (mid ? 2.5 : 2.05)
    guardian.position.y = small ? -0.35 : 0.05
    guardian.scale.setScalar(small ? 0.72 : (mid ? 0.84 : 1))
    camera.position.z = small ? 10.0 : (mid ? 9.0 : 8.65)
    lookAt.set(small ? 0 : (mid ? 0.95 : 0.72), small ? 0.25 : 0, 0)
    camera.lookAt(lookAt)
    canvas.style.opacity = small ? '0.62' : '1'
  }

  function frame(now: number) {
    if (!active)
      return
    raf = requestAnimationFrame(frame)
    if (document.hidden)
      return
    const dt = Math.min(0.048, Math.max(0, (now - last) / 1000))
    last = now
    elapsed += dt * (reduceMotion ? 0.15 : 1)
    const t = elapsed

    pointer.sx += (pointer.x - pointer.sx) * 0.055
    pointer.sy += (pointer.y - pointer.sy) * 0.055
    camera.position.x = pointer.sx * 0.22
    camera.position.y = 0.1 - pointer.sy * 0.14
    camera.lookAt(lookAt)

    guardian.rotation.y = Math.sin(t * 0.24) * 0.115 + pointer.sx * 0.075
    guardian.rotation.x = Math.sin(t * 0.18) * 0.025 + pointer.sy * 0.035
    core.rotation.y = t * 0.3
    core.rotation.x = Math.sin(t * 0.23) * 0.16
    const pulse = 1 + Math.sin(t * 2.35) * 0.085
    heart.scale.setScalar(pulse)
    cage.rotation.y = -t * 0.16
    cage.rotation.z = Math.sin(t * 0.2) * 0.1
    clockRing.rotation.z = t * 0.055
    rings.forEach((ring, i) => {
      ring.rotation.z += dt * (i === 0 ? 0.045 : -0.035)
      ring.rotation.y += dt * (i === 0 ? 0.018 : -0.022)
    })
    glowLight.intensity = 32 + Math.sin(t * 2.2) * 7

    orbiters.forEach((o) => {
      const a = o.phase + t * o.speed
      o.mesh.position.set(
        Math.cos(a) * o.r,
        o.y + Math.sin(a * 1.7 + o.phase) * 0.3,
        Math.sin(a) * o.r * 0.72,
      )
      o.mesh.rotation.x = a * 1.8
      o.mesh.rotation.y = a * 1.4
      o.mesh.scale.setScalar(0.85 + Math.sin(t * 2 + o.phase) * 0.2)
    })

    riverMat.uniforms.uTime.value = t
    for (let i = 0; i < flowData.length; i++) {
      const point = curve.getPointAt((flowData[i].phase + t * flowData[i].speed) % 1)
      flowPositions[i * 3] = point.x + Math.sin(t * 1.4 + i) * 0.012
      flowPositions[i * 3 + 1] = point.y + flowData[i].offset + Math.sin(t * 2 + i * 0.8) * 0.018
      flowPositions[i * 3 + 2] = point.z
    }
    flowGeo.attributes.position.needsUpdate = true

    blocks.forEach((block, i) => {
      const u = (block.phase + t * block.speed) % 1
      const point = curve.getPointAt(u)
      const tangent = curve.getTangentAt(u).normalize()
      block.mesh.position.set(point.x, point.y + Math.sin(t * 2.1 + block.wobble) * 0.025, point.z)
      block.mesh.quaternion.setFromUnitVectors(upZ, tangent)
      block.mesh.scale.setScalar(0.82 + Math.sin(t * 2.4 + i) * 0.16)
    })
    stars.rotation.y = t * 0.006
    renderer.render(scene, camera)
  }

  function start() {
    if (!active) {
      active = true
      last = performance.now()
      raf = requestAnimationFrame(frame)
    }
  }

  function stop() {
    active = false
    if (raf)
      cancelAnimationFrame(raf)
    raf = 0
  }

  const resize = () => {
    layout()
    renderer.render(scene, camera)
  }
  const observer = new ResizeObserver(resize)
  observer.observe(host)
  const intersection = new IntersectionObserver((entries) => {
    visible = Boolean(entries[0]?.isIntersecting)
    if (visible)
      start()
    else
      stop()
  }, { threshold: 0 })
  intersection.observe(host)

  const onPointer = (event: PointerEvent) => {
    if (reduceMotion)
      return
    const rect = host.getBoundingClientRect()
    pointer.x = ((event.clientX - rect.left) / Math.max(1, rect.width) - 0.5) * 2
    pointer.y = ((event.clientY - rect.top) / Math.max(1, rect.height) - 0.5) * 2
  }
  const onLeave = () => {
    pointer.x = 0
    pointer.y = 0
  }
  const onVisibility = () => {
    if (document.hidden)
      stop()
    else if (visible)
      start()
  }
  window.addEventListener('pointermove', onPointer, { passive: true })
  window.addEventListener('pointerleave', onLeave, { passive: true })
  document.addEventListener('visibilitychange', onVisibility)

  layout()
  active = true
  last = performance.now()
  raf = requestAnimationFrame(frame)

  return () => {
    stop()
    observer.disconnect()
    intersection.disconnect()
    window.removeEventListener('pointermove', onPointer)
    window.removeEventListener('pointerleave', onLeave)
    document.removeEventListener('visibilitychange', onVisibility)
    renderer.dispose()
    canvas.remove()
  }
}
</script>

<template>
  <view id="guardian-hero" class="guardian-hero">
    <view class="guardian-fallback" :class="{ hidden: webglReady }">
      <view class="fallback-core" />
      <view class="fallback-ring r1" />
      <view class="fallback-ring r2" />
      <view class="fallback-ring r3" />
      <view class="fallback-glow" />
    </view>
  </view>
</template>

<style scoped>
.guardian-hero {
  position: absolute;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
}

.guardian-fallback {
  position: absolute;
  inset: 0;
  transition: opacity 0.6s ease;
}

.guardian-fallback.hidden {
  opacity: 0;
}

.fallback-core {
  position: absolute;
  left: 72%;
  top: 46%;
  width: 220px;
  height: 220px;
  transform: translate(-50%, -50%) rotate(45deg);
  border: 1px solid rgba(94, 242, 255, 0.5);
  background: radial-gradient(circle, rgba(69, 240, 207, 0.16), rgba(6, 20, 33, 0.1) 60%, transparent);
  box-shadow: 0 0 80px rgba(48, 160, 255, 0.32);
}

.fallback-ring {
  position: absolute;
  left: 72%;
  top: 46%;
  width: 420px;
  height: 420px;
  margin: -210px 0 0 -210px;
  border: 1px solid rgba(94, 189, 255, 0.2);
  border-radius: 50%;
}

.fallback-ring.r1 {
  transform: rotateX(64deg) rotateZ(18deg);
}

.fallback-ring.r2 {
  width: 500px;
  height: 500px;
  margin: -250px 0 0 -250px;
  transform: rotateX(72deg) rotateZ(-24deg);
  border-color: rgba(69, 240, 207, 0.18);
}

.fallback-ring.r3 {
  width: 320px;
  height: 320px;
  margin: -160px 0 0 -160px;
  border-color: rgba(157, 123, 255, 0.16);
}

.fallback-glow {
  position: absolute;
  left: 72%;
  top: 46%;
  width: 340px;
  height: 340px;
  margin: -170px 0 0 -170px;
  background: radial-gradient(circle, rgba(52, 160, 255, 0.2), transparent 66%);
}

@media (max-width: 800px) {
  .fallback-core,
  .fallback-ring,
  .fallback-glow {
    left: 50%;
    opacity: 0.7;
  }
}
</style>
