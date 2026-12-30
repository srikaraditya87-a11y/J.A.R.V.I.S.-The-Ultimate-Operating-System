"use client";

import React, { useEffect, useMemo, useRef } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import {
  generateGreatCircleArc,
  generateProceduralCityLights,
  latLonToVec3,
  SIX_CONTINENT_HUBS,
} from "../lib/globeGeometry";
import {
  CITY_LIGHTS_FRAGMENT_SHADER,
  CITY_LIGHTS_VERTEX_SHADER,
  GLOBE_SURFACE_FRAGMENT_SHADER,
  GLOBE_SURFACE_VERTEX_SHADER,
} from "./EarthGlobeShaders";

export interface EarthGlobeCanvasProps {
  accentHex: string;
  stimulusEnergy: number;
  lockdownActive: boolean;
  reducedMotion: boolean;
}

const GLOBE_RADIUS = 1.62;

function HolographicEarthRig({
  accentHex,
  stimulusEnergy,
  lockdownActive,
  reducedMotion,
}: EarthGlobeCanvasProps) {
  const earthGroupRef = useRef<THREE.Group>(null);
  const ringARef = useRef<THREE.Mesh>(null);
  const ringBRef = useRef<THREE.Mesh>(null);
  const ringCRef = useRef<THREE.Mesh>(null);
  const satARef = useRef<THREE.Mesh>(null);
  const satBRef = useRef<THREE.Mesh>(null);
  const pointerRef = useRef({ x: 0, y: 0 });

  const { gl } = useThree();
  const activeHex = lockdownActive ? "#FF3B5C" : accentHex || "#00D4FF";

  useEffect(() => {
    const onMove = (ev: PointerEvent) => {
      pointerRef.current.x = (ev.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
      pointerRef.current.y = -((ev.clientY / Math.max(1, window.innerHeight)) * 2 - 1);
    };
    window.addEventListener("pointermove", onMove, { passive: true });
    return () => window.removeEventListener("pointermove", onMove);
  }, []);

  const cityLights = useMemo(() => generateProceduralCityLights(GLOBE_RADIUS + 0.015), []);
  const cityGeo = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(cityLights.positions, 3));
    geo.setAttribute("aIntensity", new THREE.BufferAttribute(cityLights.intensities, 1));
    geo.setAttribute("aPhase", new THREE.BufferAttribute(cityLights.phases, 1));
    return geo;
  }, [cityLights]);

  const hubPins = useMemo(
    () =>
      SIX_CONTINENT_HUBS.map((hub) => ({
        ...hub,
        pos: latLonToVec3(hub.lat, hub.lon, GLOBE_RADIUS + 0.03),
      })),
    []
  );

  const arcLineObjects = useMemo(() => {
    const home = SIX_CONTINENT_HUBS[0];
    return SIX_CONTINENT_HUBS.slice(1).map((target) => {
      const pts = generateGreatCircleArc(home, target, GLOBE_RADIUS + 0.02, 0.44, 40);
      const geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.BufferAttribute(pts, 3));
      const mat = new THREE.LineBasicMaterial({
        color: new THREE.Color("#38BDF8"),
        transparent: true,
        opacity: 0.42,
        blending: THREE.AdditiveBlending,
      });
      return { id: target.id, line: new THREE.Line(geo, mat), geo, mat };
    });
  }, []);

  const surfaceMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: GLOBE_SURFACE_VERTEX_SHADER,
        fragmentShader: GLOBE_SURFACE_FRAGMENT_SHADER,
        transparent: true,
        uniforms: {
          uAccentColor: { value: new THREE.Color("#00D4FF") },
          uTime: { value: 0 },
          uEnergy: { value: 0.15 },
          uLockdown: { value: 0 },
        },
      }),
    []
  );

  const cityMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: CITY_LIGHTS_VERTEX_SHADER,
        fragmentShader: CITY_LIGHTS_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uEnergy: { value: 0.15 },
          uPixelRatio: { value: Math.min(2, gl.getPixelRatio()) },
          uWarmColor: { value: new THREE.Color("#FBBF24") },
          uAccentColor: { value: new THREE.Color("#00D4FF") },
        },
      }),
    [gl]
  );

  useEffect(() => {
    return () => {
      cityGeo.dispose();
      surfaceMaterial.dispose();
      cityMaterial.dispose();
      for (const item of arcLineObjects) {
        item.geo.dispose();
        item.mat.dispose();
      }
    };
  }, [arcLineObjects, cityGeo, cityMaterial, surfaceMaterial]);

  const accentColorObj = useMemo(() => new THREE.Color(), []);

  useFrame((state, delta) => {
    const t = state.clock.elapsedTime;
    accentColorObj.set(activeHex);

    surfaceMaterial.uniforms.uTime.value = t;
    surfaceMaterial.uniforms.uEnergy.value = stimulusEnergy;
    surfaceMaterial.uniforms.uLockdown.value = lockdownActive ? 1.0 : 0.0;
    surfaceMaterial.uniforms.uAccentColor.value.lerp(accentColorObj, 0.12);

    cityMaterial.uniforms.uTime.value = t;
    cityMaterial.uniforms.uEnergy.value = stimulusEnergy;
    cityMaterial.uniforms.uAccentColor.value.lerp(accentColorObj, 0.12);

    if (earthGroupRef.current) {
      const spinSpeed = reducedMotion ? 0.02 : 0.12 + stimulusEnergy * 0.16;
      earthGroupRef.current.rotation.y += delta * spinSpeed;
      if (!reducedMotion) {
        const pulseScale = 1.0 + Math.sin(t * 6.0) * stimulusEnergy * 0.014;
        earthGroupRef.current.scale.setScalar(pulseScale);
        earthGroupRef.current.rotation.x +=
          (pointerRef.current.y * 0.14 - earthGroupRef.current.rotation.x) * 0.04;
      }
    }

    if (!reducedMotion) {
      if (ringARef.current) ringARef.current.rotation.z += delta * (0.18 + stimulusEnergy * 0.25);
      if (ringBRef.current) ringBRef.current.rotation.z -= delta * (0.14 + stimulusEnergy * 0.18);
      if (ringCRef.current) ringCRef.current.rotation.y += delta * 0.11;

      if (satARef.current) {
        const a = t * 0.65;
        satARef.current.position.set(Math.cos(a) * 2.38, Math.sin(a) * 0.68, Math.sin(a) * 2.15);
      }
      if (satBRef.current) {
        const b = -t * 0.52 + 1.8;
        satBRef.current.position.set(Math.cos(b) * 2.68, Math.cos(b) * 0.55, Math.sin(b) * 2.45);
      }
    }
  });

  return (
    <group>
      <group ref={earthGroupRef} rotation={[0.18, -2.6, 0]}>
        <mesh material={surfaceMaterial}>
          <sphereGeometry args={[GLOBE_RADIUS, 64, 64]} />
        </mesh>

        <mesh>
          <sphereGeometry args={[GLOBE_RADIUS * 1.06, 48, 48]} />
          <meshBasicMaterial
            color={activeHex}
            transparent
            opacity={0.11 + stimulusEnergy * 0.08}
            side={THREE.BackSide}
            blending={THREE.AdditiveBlending}
            depthWrite={false}
          />
        </mesh>

        <points geometry={cityGeo} material={cityMaterial} />

        {hubPins.map((pin) => (
          <mesh key={pin.id} position={[pin.pos.x, pin.pos.y, pin.pos.z]}>
            <sphereGeometry args={[pin.isHome ? 0.042 : 0.028, 12, 12]} />
            <meshBasicMaterial
              color={pin.isHome ? "#FFFFFF" : activeHex}
              transparent
              opacity={0.95}
            />
          </mesh>
        ))}

        {arcLineObjects.map((item) => (
          <primitive key={item.id} object={item.line} />
        ))}
      </group>

      <mesh ref={ringARef} rotation={[Math.PI * 0.43, 0.16, 0]}>
        <torusGeometry args={[2.38, 0.008, 12, 128]} />
        <meshBasicMaterial
          color={activeHex}
          transparent
          opacity={0.55}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
        />
      </mesh>

      <mesh ref={ringBRef} rotation={[Math.PI * 0.48, -0.22, 0.25]}>
        <torusGeometry args={[2.68, 0.006, 12, 128]} />
        <meshBasicMaterial
          color="#FDE68A"
          transparent
          opacity={0.38}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
        />
      </mesh>

      <mesh ref={ringCRef} rotation={[Math.PI * 0.36, 0.35, -0.2]}>
        <torusGeometry args={[2.06, 0.006, 12, 96]} />
        <meshBasicMaterial
          color={activeHex}
          transparent
          opacity={0.34}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
        />
      </mesh>

      <mesh ref={satARef} position={[2.38, 0.2, 0]}>
        <octahedronGeometry args={[0.045, 0]} />
        <meshBasicMaterial color="#FFFFFF" />
      </mesh>
      <mesh ref={satBRef} position={[-2.68, -0.2, 0]}>
        <octahedronGeometry args={[0.038, 0]} />
        <meshBasicMaterial color="#FDE68A" />
      </mesh>
    </group>
  );
}

export function EarthGlobeCanvas(props: EarthGlobeCanvasProps) {
  return (
    <div
      className="absolute inset-0 bg-black"
      aria-label="J.A.R.V.I.S. 3D Holographic Earth Globe"
    >
      <Canvas
        camera={{ position: [0, 0.15, 5.7], fov: 44 }}
        dpr={[1, 2]}
        gl={{ antialias: true, alpha: false, powerPreference: "high-performance" }}
      >
        <color attach="background" args={["#000000"]} />
        <ambientLight intensity={0.35} />
        <HolographicEarthRig {...props} />
      </Canvas>
    </div>
  );
}
