"use client";

import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrthographicCamera } from "@react-three/drei";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { STATIONS } from "@/lib/stations";

export interface SceneProps {
  active: number; // station index, -1 none
  docCount: number;
  tiles: (boolean | null)[]; // eval case results (null = pending)
  iterations: number; // number of optimisation loops recorded
  failedAt?: number;
}

const SPACING = 2.6;
const X = (i: number) => (i - (STATIONS.length - 1) / 2) * SPACING;

function readPalette() {
  const cs = getComputedStyle(document.documentElement);
  const c = (v: string) => {
    const [r, g, b] = cs.getPropertyValue(v).trim().split(/\s+/).map(Number);
    return new THREE.Color().setRGB(r / 255, g / 255, b / 255, THREE.SRGBColorSpace);
  };
  return { paper: c("--paper"), sheet: c("--sheet"), ink: c("--ink"), ink2: c("--ink-2"), rule: c("--rule"), signal: c("--signal"), pass: c("--pass"), fail: c("--fail") };
}

type Palette = ReturnType<typeof readPalette>;

function usePalette(): Palette | null {
  const [p, setP] = useState<Palette | null>(null);
  useEffect(() => {
    setP(readPalette());
    const mo = new MutationObserver(() => setP(readPalette()));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => mo.disconnect();
  }, []);
  return p;
}

function Station({ i, active, failed, pal }: { i: number; active: boolean; failed: boolean; pal: Palette }) {
  const h = 0.9 + (i % 3) * 0.25;
  const color = failed ? pal.fail : active ? pal.signal : pal.sheet;
  return (
    <group position={[X(i), 0, -0.9]}>
      <mesh position={[0, h / 2 + 0.1, 0]}>
        <boxGeometry args={[1.5, h, 1.1]} />
        {active || failed ? <meshBasicMaterial color={color} /> : <meshStandardMaterial color={color} flatShading roughness={1} metalness={0} />}
      </mesh>
      <mesh position={[0, h + 0.18, 0]}>
        <boxGeometry args={[1.62, 0.08, 1.22]} />
        <meshStandardMaterial color={pal.ink} flatShading roughness={1} />
      </mesh>
    </group>
  );
}

function WorkPiece({ targets, pal }: { targets: number[]; pal: Palette }) {
  const ref = useRef<THREE.Mesh>(null);
  const queue = useRef<number[]>([]);
  const { invalidate } = useThree();
  useEffect(() => {
    queue.current = [...targets];
    invalidate();
  }, [targets, invalidate]);
  useFrame((_, dt) => {
    const m = ref.current;
    if (!m || queue.current.length === 0) return;
    const goal = queue.current[0];
    const dx = goal - m.position.x;
    if (Math.abs(dx) < 0.02) {
      m.position.x = goal;
      queue.current.shift();
    } else {
      m.position.x += Math.sign(dx) * Math.min(Math.abs(dx), dt * 6);
    }
    invalidate();
  });
  return (
    <mesh ref={ref} position={[targets[0] ?? X(0), 0.42, 0.55]}>
      <boxGeometry args={[0.7, 0.42, 0.55]} />
      <meshStandardMaterial color={pal.ink} flatShading roughness={1} />
    </mesh>
  );
}

function DocSheets({ count, pal }: { count: number; pal: Palette }) {
  const n = Math.min(count, 12);
  return (
    <group position={[X(0) - 0.2, 0.25, 0.55]}>
      {Array.from({ length: n }).map((_, k) => (
        <mesh key={k} position={[-(k % 3) * 0.12 - 0.5, k * 0.035, (k % 2) * 0.08 - 0.04]} rotation={[0, (k % 4) * 0.12, 0]}>
          <boxGeometry args={[0.55, 0.02, 0.72]} />
          <meshStandardMaterial color={k % 2 ? pal.sheet : pal.paper} flatShading roughness={1} />
        </mesh>
      ))}
    </group>
  );
}

function EvalTiles({ tiles, pal }: { tiles: (boolean | null)[]; pal: Palette }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const n = Math.max(tiles.length, 1);
  const cols = 6;
  useEffect(() => {
    const m = ref.current;
    if (!m) return;
    const o = new THREE.Object3D();
    tiles.forEach((t, k) => {
      o.position.set((k % cols) * 0.24 - 0.6, 0.02, Math.floor(k / cols) * 0.24);
      o.updateMatrix();
      m.setMatrixAt(k, o.matrix);
      m.setColorAt(k, t === null ? pal.rule : t ? pal.pass : pal.fail);
    });
    m.instanceMatrix.needsUpdate = true;
    if (m.instanceColor) m.instanceColor.needsUpdate = true;
  }, [tiles, pal]);
  if (!tiles.length) return null;
  return (
    <group position={[X(5), 0.06, 1.25]}>
      <instancedMesh ref={ref} args={[undefined, undefined, n]} key={n}>
        <boxGeometry args={[0.2, 0.05, 0.2]} />
        <meshStandardMaterial flatShading roughness={1} />
      </instancedMesh>
    </group>
  );
}

function FitCamera() {
  const { camera, size, invalidate } = useThree();
  useEffect(() => {
    const cam = camera as THREE.OrthographicCamera;
    // The line spans ~22 world units; with this camera angle it needs ~23 across the viewport width
    cam.zoom = Math.min(size.width / 23, size.height / 6.5);
    cam.updateProjectionMatrix();
    invalidate();
  }, [camera, size, invalidate]);
  return null;
}

function Scene({ active, docCount, tiles, iterations, failedAt, pal }: SceneProps & { pal: Palette }) {
  const lastIter = useRef(iterations);
  const [targets, setTargets] = useState<number[]>([X(Math.max(active, 0))]);
  useEffect(() => {
    const goal = X(Math.max(active, 0));
    if (iterations > lastIter.current) {
      // loop back between Evals and Optimise once per real iteration
      const loops: number[] = [];
      for (let k = lastIter.current; k < iterations; k++) loops.push(X(6), X(5));
      lastIter.current = iterations;
      setTargets([...loops, goal]);
    } else {
      setTargets([goal]);
    }
  }, [active, iterations]);
  return (
    <>
      <FitCamera />
      <ambientLight intensity={0.85} />
      <directionalLight position={[6, 10, 4]} intensity={1.1} />
      <mesh position={[0, 0.1, 0.55]}>
        <boxGeometry args={[STATIONS.length * SPACING + 1, 0.2, 1.2]} />
        <meshStandardMaterial color={pal.rule} flatShading roughness={1} />
      </mesh>
      {STATIONS.map((s, i) => (
        <Station key={s.key} i={i} active={i === active} failed={i === failedAt} pal={pal} />
      ))}
      <DocSheets count={docCount} pal={pal} />
      <EvalTiles tiles={tiles} pal={pal} />
      <WorkPiece targets={targets} pal={pal} />
    </>
  );
}

export default function AssemblyScene(props: SceneProps & { idle?: boolean }) {
  const pal = usePalette();
  const [idleStep, setIdleStep] = useState(0);
  useEffect(() => {
    if (!props.idle) return;
    const t = setInterval(() => setIdleStep((s) => (s + 1) % STATIONS.length), 1700);
    return () => clearInterval(t);
  }, [props.idle]);
  const active = props.idle ? idleStep : props.active;
  if (!pal) return <div className="h-full w-full" />;
  return (
    <Canvas dpr={[1, 1.5]} frameloop="demand" gl={{ antialias: true, alpha: true }} aria-hidden>
      <OrthographicCamera makeDefault position={[3.5, 8, 12]} zoom={30} near={0.1} far={100} onUpdate={(c) => c.lookAt(0, 0.4, 0)} />
      <Scene {...props} active={active} pal={pal} />
    </Canvas>
  );
}
