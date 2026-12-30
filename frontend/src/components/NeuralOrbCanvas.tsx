"use client";

import React, { useMemo, useRef } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import * as THREE from "three";

interface NeuralCoreProps {
  accentHex: string;
  voiceState: string;
  lockdownActive: boolean;
  reducedMotion: boolean;
}

function ProceduralNeuralCore({
  accentHex,
  voiceState,
  lockdownActive,
  reducedMotion,
}: NeuralCoreProps) {
  const outerRingRef = useRef<THREE.Mesh>(null);
  const innerRingRef = useRef<THREE.Mesh>(null);
  const coreMeshRef = useRef<THREE.Mesh>(null);
  const particlesRef = useRef<THREE.InstancedMesh>(null);

  const activeColor = lockdownActive ? "#FF3B5C" : accentHex || "#00D4FF";
  const particleCount = 48;

  const dummy = useMemo(() => new THREE.Object3D(), []);
  const orbitSeeds = useMemo(
    () =>
      Array.from({ length: particleCount }, (_, i) => ({
        radius: 2.05 + (i % 4) * 0.24,
        speed: 0.22 + (i % 5) * 0.07,
        phase: (i / particleCount) * Math.PI * 2,
        tilt: ((i % 7) - 3) * 0.22,
      })),
    []
  );

  useFrame((state, delta) => {
    const dt = reducedMotion ? delta * 0.08 : delta;
    const elapsed = state.clock.elapsedTime;
    const isSpeaking = voiceState === "speaking";
    const isProcessing = voiceState === "processing" || voiceState === "capturing_command";
    const speedMult = isSpeaking ? 2.1 : isProcessing ? 1.5 : 0.7;

    if (coreMeshRef.current) {
      coreMeshRef.current.rotation.y += dt * 0.45 * speedMult;
      coreMeshRef.current.rotation.x += dt * 0.18 * speedMult;
      const pulse = reducedMotion
        ? 1.0
        : 1.0 + Math.sin(elapsed * (isSpeaking ? 7.0 : 2.2)) * (isSpeaking ? 0.085 : 0.025);
      coreMeshRef.current.scale.setScalar(pulse);
    }

    if (outerRingRef.current) {
      outerRingRef.current.rotation.z += dt * 0.35 * speedMult;
      outerRingRef.current.rotation.x = Math.PI * 0.32;
    }

    if (innerRingRef.current) {
      innerRingRef.current.rotation.y -= dt * 0.55 * speedMult;
      innerRingRef.current.rotation.z = Math.PI * 0.18;
    }

    if (particlesRef.current) {
      const t = reducedMotion ? elapsed * 0.12 : elapsed;
      for (let i = 0; i < particleCount; i++) {
        const s = orbitSeeds[i];
        const angle = s.phase + t * s.speed * speedMult;
        dummy.position.set(
          Math.cos(angle) * s.radius,
          Math.sin(angle * 0.8) * s.tilt * 1.4,
          Math.sin(angle) * s.radius
        );
        dummy.scale.setScalar(isSpeaking ? 1.35 : 1.0);
        dummy.updateMatrix();
        particlesRef.current.setMatrixAt(i, dummy.matrix);
      }
      particlesRef.current.instanceMatrix.needsUpdate = true;
    }
  });

  return (
    <group>
      {/* Inner geometric polyhedron core */}
      <mesh ref={coreMeshRef}>
        <icosahedronGeometry args={[1.05, 1]} />
        <meshStandardMaterial
          color={activeColor}
          emissive={activeColor}
          emissiveIntensity={0.42}
          wireframe
        />
      </mesh>

      {/* Precision dual-axis gyroscopic rings */}
      <mesh ref={outerRingRef}>
        <torusGeometry args={[1.65, 0.015, 12, 96]} />
        <meshBasicMaterial color={activeColor} transparent opacity={0.65} />
      </mesh>

      <mesh ref={innerRingRef}>
        <torusGeometry args={[1.38, 0.012, 12, 72]} />
        <meshBasicMaterial color="#E5F6FF" transparent opacity={0.4} />
      </mesh>

      {/* Instanced 60 FPS orbital telemetry nodes */}
      <instancedMesh ref={particlesRef} args={[undefined, undefined, particleCount]}>
        <octahedronGeometry args={[0.032, 0]} />
        <meshBasicMaterial color={activeColor} transparent opacity={0.8} />
      </instancedMesh>
    </group>
  );
}

export function NeuralOrbCanvas(props: NeuralCoreProps) {
  return (
    <div className="absolute inset-0 bg-black" aria-label="J.A.R.V.I.S. 3D Neural Core">
      <Canvas
        camera={{ position: [0, 0, 5.4], fov: 45 }}
        dpr={[1, 2]}
        gl={{ antialias: true, alpha: false, powerPreference: "high-performance" }}
      >
        <color attach="background" args={["#000000"]} />
        <ambientLight intensity={0.35} />
        <pointLight position={[6, 6, 6]} intensity={1.2} color={props.accentHex} />
        <ProceduralNeuralCore {...props} />
      </Canvas>
    </div>
  );
}
