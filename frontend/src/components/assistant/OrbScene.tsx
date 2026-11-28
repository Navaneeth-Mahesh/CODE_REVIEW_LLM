import { Canvas, useFrame } from "@react-three/fiber";
import { useRef, useState } from "react";
import * as THREE from "three";

/** A faceted black core inside a fine white lattice, with two tilted orbits. */
function Orb({ still }: { still: boolean }) {
  const group = useRef<THREE.Group>(null);
  const core = useRef<THREE.Mesh>(null);
  const shell = useRef<THREE.LineSegments>(null);
  const rings = useRef<THREE.Group>(null);
  const energy = useRef(0);
  const [hover, setHover] = useState(false);
  const [lattice] = useState(() => new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.42, 1)));

  useFrame(({ clock, pointer }, delta) => {
    if (still) return;
    const t = clock.elapsedTime;
    energy.current = THREE.MathUtils.damp(energy.current, hover ? 1 : 0, 4, delta);
    const e = energy.current;
    const g = group.current!;
    g.position.y = Math.sin(t * 0.9) * 0.09;
    g.rotation.x = THREE.MathUtils.damp(g.rotation.x, -pointer.y * 0.22, 3, delta);
    g.rotation.y = THREE.MathUtils.damp(g.rotation.y, pointer.x * 0.35, 3, delta);
    g.scale.setScalar(1 + e * 0.06);
    core.current!.rotation.y += delta * (0.18 + e * 0.5);
    core.current!.rotation.x += delta * 0.05;
    shell.current!.rotation.y -= delta * (0.09 + e * 0.25);
    shell.current!.rotation.z += delta * 0.03;
    shell.current!.scale.setScalar(1 + e * 0.09 + Math.sin(t * 1.4) * 0.008);
    rings.current!.rotation.z += delta * (0.12 + e * 0.4);
    (shell.current!.material as THREE.LineBasicMaterial).opacity = 0.3 + e * 0.25;
  });

  return (
    <group ref={group} onPointerOver={() => setHover(true)} onPointerOut={() => setHover(false)}>
      <mesh ref={core} rotation={[0.4, 0.3, 0]}>
        <icosahedronGeometry args={[1, 1]} />
        <meshPhysicalMaterial color="#242424" metalness={0.75} roughness={0.24} clearcoat={1} clearcoatRoughness={0.15} flatShading />
      </mesh>
      <lineSegments ref={shell} geometry={lattice}>
        <lineBasicMaterial color="#ffffff" transparent opacity={0.3} />
      </lineSegments>
      <group ref={rings}>
        <mesh rotation={[1.28, 0.25, 0]}>
          <torusGeometry args={[1.82, 0.006, 8, 160]} />
          <meshBasicMaterial color="#ffffff" transparent opacity={0.6} />
        </mesh>
        <mesh rotation={[1.75, -0.5, 0]}>
          <torusGeometry args={[2.05, 0.003, 8, 160]} />
          <meshBasicMaterial color="#ffffff" transparent opacity={0.25} />
        </mesh>
        <mesh position={[1.76, 0.12, 0.45]}>
          <sphereGeometry args={[0.045, 16, 16]} />
          <meshBasicMaterial color="#ffffff" />
        </mesh>
      </group>
    </group>
  );
}

export default function OrbScene() {
  const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  return (
    <Canvas camera={{ position: [0, 0, 6], fov: 40 }} dpr={[1, 1.8]} gl={{ antialias: true, alpha: true }} frameloop={still ? "demand" : "always"}>
      <ambientLight intensity={0.35} />
      <directionalLight position={[-3, 4, 4]} intensity={3.2} />
      <directionalLight position={[4, -1, 2]} intensity={0.9} />
      <pointLight position={[0, -3, 2]} intensity={9} />
      <pointLight position={[2, 2, -3]} intensity={30} />
      <Orb still={still} />
    </Canvas>
  );
}
