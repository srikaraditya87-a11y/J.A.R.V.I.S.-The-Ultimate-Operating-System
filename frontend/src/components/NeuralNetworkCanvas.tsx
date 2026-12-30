"use client";

import React, { useEffect, useMemo, useRef } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import * as THREE from "three";
import {
  generateNeuralTopology,
  NeuralStimulusEngine,
  type AudioBands,
} from "../lib/neuralStimulus";
import { useAudioReactivity } from "../lib/useAudioReactivity";
import {
  FILAMENT_FRAGMENT_SHADER,
  FILAMENT_VERTEX_SHADER,
  NODE_FRAGMENT_SHADER,
  NODE_VERTEX_SHADER,
  PACKET_FRAGMENT_SHADER,
  PACKET_VERTEX_SHADER,
} from "./NeuralNetworkShaders";

export interface StimulusPulseSignal {
  seq: number;
  strength: number;
  shockwave: boolean;
}

export interface NeuralNetworkCanvasProps {
  accentHex: string;
  posture: string;
  voiceState: string;
  stimulusEnergy: number;
  activeAgentsCount: number;
  lockdownActive: boolean;
  reducedMotion: boolean;
  micReactive: boolean;
  pulseSignal: StimulusPulseSignal;
}

interface SceneRigProps extends Omit<NeuralNetworkCanvasProps, "micReactive"> {
  audioBandsRef: React.MutableRefObject<AudioBands>;
}

function LivingNeuralRig({
  accentHex,
  posture,
  voiceState,
  stimulusEnergy,
  activeAgentsCount,
  lockdownActive,
  reducedMotion,
  pulseSignal,
  audioBandsRef,
}: SceneRigProps) {
  const groupRef = useRef<THREE.Group>(null);
  const shockRingRef = useRef<THREE.Mesh>(null);
  const engineRef = useRef<NeuralStimulusEngine>(new NeuralStimulusEngine());
  const lastSeqRef = useRef<number>(0);

  const { gl } = useThree();
  const topology = useMemo(() => generateNeuralTopology(260, 4, 20261230), []);

  useEffect(() => {
    if (pulseSignal.seq !== lastSeqRef.current) {
      lastSeqRef.current = pulseSignal.seq;
      engineRef.current.injectImpulse(pulseSignal.strength, pulseSignal.shockwave);
    }
  }, [pulseSignal]);

  useEffect(() => {
    const onPointerMove = (ev: PointerEvent) => {
      const ndcX = (ev.clientX / Math.max(1, window.innerWidth)) * 2 - 1;
      const ndcY = -((ev.clientY / Math.max(1, window.innerHeight)) * 2 - 1);
      engineRef.current.setPointer(ndcX, ndcY, true);
    };
    const onPointerLeave = () => {
      engineRef.current.setPointer(0, 0, false);
    };
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("pointerleave", onPointerLeave);
    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerleave", onPointerLeave);
    };
  }, []);

  const nodeGeometry = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(topology.nodes.positions, 3));
    geo.setAttribute("aPhase", new THREE.BufferAttribute(topology.nodes.phases, 1));
    geo.setAttribute("aSize", new THREE.BufferAttribute(topology.nodes.sizes, 1));
    geo.setAttribute("aCoreWeight", new THREE.BufferAttribute(topology.nodes.coreWeights, 1));
    return geo;
  }, [topology]);

  const filamentGeometry = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(topology.filaments.positions, 3));
    geo.setAttribute("aPhase", new THREE.BufferAttribute(topology.filaments.phases, 1));
    geo.setAttribute("aEndpoint", new THREE.BufferAttribute(topology.filaments.midpoints, 1));
    return geo;
  }, [topology]);

  const dustGeometry = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    geo.setAttribute("position", new THREE.BufferAttribute(topology.dustPositions, 3));
    return geo;
  }, [topology]);

  const packetCount = 44;
  const packetSeeds = useMemo(
    () =>
      Array.from({ length: packetCount }, (_, idx) => ({
        edgeIdx: idx % Math.max(1, topology.filaments.edges.length),
        progress: (idx * 0.173) % 1.0,
        speed: 0.35 + (idx % 5) * 0.16,
        warmth: idx % 3 === 0 ? 1.0 : 0.0,
      })),
    [topology.filaments.edges.length]
  );

  const packetPositions = useMemo(() => new Float32Array(packetCount * 3), []);
  const packetGeometry = useMemo(() => {
    const geo = new THREE.BufferGeometry();
    const warmthAttr = new Float32Array(packetCount);
    for (let i = 0; i < packetCount; i++) warmthAttr[i] = packetSeeds[i].warmth;
    geo.setAttribute("position", new THREE.BufferAttribute(packetPositions, 3));
    geo.setAttribute("aWarmth", new THREE.BufferAttribute(warmthAttr, 1));
    return geo;
  }, [packetPositions, packetSeeds]);

  const nodeMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: NODE_VERTEX_SHADER,
        fragmentShader: NODE_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uVibrationAmp: { value: 0.024 },
          uVibrationFreq: { value: 7.2 },
          uBass: { value: 0 },
          uEnergy: { value: 0.15 },
          uShockwaveRadius: { value: 0 },
          uShockwaveIntensity: { value: 0 },
          uPointer3D: { value: new THREE.Vector3(0, 0, 0) },
          uPointerStrength: { value: 0 },
          uPixelRatio: { value: Math.min(2, gl.getPixelRatio()) },
          uPrimaryColor: { value: new THREE.Color("#00D4FF") },
          uSparkColor: { value: new THREE.Color("#FFE29A") },
        },
      }),
    [gl]
  );

  const filamentMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: FILAMENT_VERTEX_SHADER,
        fragmentShader: FILAMENT_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uTime: { value: 0 },
          uVibrationAmp: { value: 0.024 },
          uVibrationFreq: { value: 7.2 },
          uBass: { value: 0 },
          uEnergy: { value: 0.15 },
          uShockwaveRadius: { value: 0 },
          uShockwaveIntensity: { value: 0 },
          uPointer3D: { value: new THREE.Vector3(0, 0, 0) },
          uPointerStrength: { value: 0 },
          uPrimaryColor: { value: new THREE.Color("#00D4FF") },
          uSparkColor: { value: new THREE.Color("#FFE29A") },
        },
      }),
    []
  );

  const packetMaterial = useMemo(
    () =>
      new THREE.ShaderMaterial({
        vertexShader: PACKET_VERTEX_SHADER,
        fragmentShader: PACKET_FRAGMENT_SHADER,
        transparent: true,
        depthWrite: false,
        blending: THREE.AdditiveBlending,
        uniforms: {
          uPixelRatio: { value: Math.min(2, gl.getPixelRatio()) },
          uPrimaryColor: { value: new THREE.Color("#00D4FF") },
          uSparkColor: { value: new THREE.Color("#FFE29A") },
        },
      }),
    [gl]
  );

  useEffect(() => {
    return () => {
      nodeGeometry.dispose();
      filamentGeometry.dispose();
      dustGeometry.dispose();
      packetGeometry.dispose();
      nodeMaterial.dispose();
      filamentMaterial.dispose();
      packetMaterial.dispose();
    };
  }, [
    nodeGeometry,
    filamentGeometry,
    dustGeometry,
    packetGeometry,
    nodeMaterial,
    filamentMaterial,
    packetMaterial,
  ]);

  const primaryColorObj = useMemo(() => new THREE.Color(), []);
  const sparkColorObj = useMemo(() => new THREE.Color(), []);

  useFrame((state, delta) => {
    const snap = engineRef.current.step(delta, {
      targetEnergy: stimulusEnergy,
      voiceState,
      activeAgentsCount,
      posture,
      accentHex,
      lockdownActive,
      reducedMotion,
      audioBands: audioBandsRef.current,
    });

    const elapsed = state.clock.elapsedTime;
    primaryColorObj.set(snap.primaryColor);
    sparkColorObj.set(snap.sparkColor);

    const ptrX = snap.pointerX * 3.1;
    const ptrY = snap.pointerY * 2.1;

    nodeMaterial.uniforms.uTime.value = elapsed;
    nodeMaterial.uniforms.uVibrationAmp.value = snap.vibrationAmp;
    nodeMaterial.uniforms.uVibrationFreq.value = snap.vibrationFreq;
    nodeMaterial.uniforms.uBass.value = snap.bass;
    nodeMaterial.uniforms.uEnergy.value = snap.energy;
    nodeMaterial.uniforms.uShockwaveRadius.value = snap.shockwaveRadius;
    nodeMaterial.uniforms.uShockwaveIntensity.value = snap.shockwaveIntensity;
    nodeMaterial.uniforms.uPointer3D.value.set(ptrX, ptrY, 0.4);
    nodeMaterial.uniforms.uPointerStrength.value = snap.pointerStrength;
    nodeMaterial.uniforms.uPrimaryColor.value.lerp(primaryColorObj, 0.12);
    nodeMaterial.uniforms.uSparkColor.value.lerp(sparkColorObj, 0.12);

    filamentMaterial.uniforms.uTime.value = elapsed;
    filamentMaterial.uniforms.uVibrationAmp.value = snap.vibrationAmp;
    filamentMaterial.uniforms.uVibrationFreq.value = snap.vibrationFreq;
    filamentMaterial.uniforms.uBass.value = snap.bass;
    filamentMaterial.uniforms.uEnergy.value = snap.energy;
    filamentMaterial.uniforms.uShockwaveRadius.value = snap.shockwaveRadius;
    filamentMaterial.uniforms.uShockwaveIntensity.value = snap.shockwaveIntensity;
    filamentMaterial.uniforms.uPointer3D.value.set(ptrX, ptrY, 0.4);
    filamentMaterial.uniforms.uPointerStrength.value = snap.pointerStrength;
    filamentMaterial.uniforms.uPrimaryColor.value.lerp(primaryColorObj, 0.12);
    filamentMaterial.uniforms.uSparkColor.value.lerp(sparkColorObj, 0.12);

    packetMaterial.uniforms.uPrimaryColor.value.lerp(primaryColorObj, 0.12);
    packetMaterial.uniforms.uSparkColor.value.lerp(sparkColorObj, 0.12);

    const edges = topology.filaments.edges;
    if (edges.length > 0) {
      const posAttr = packetGeometry.getAttribute("position") as THREE.BufferAttribute;
      for (let i = 0; i < packetCount; i++) {
        const seed = packetSeeds[i];
        seed.progress += delta * seed.speed * snap.packetSpeed;
        if (seed.progress >= 1.0) {
          seed.progress -= 1.0;
          seed.edgeIdx = (seed.edgeIdx + 17) % edges.length;
        }
        const edge = edges[seed.edgeIdx];
        const t = seed.progress;
        posAttr.setXYZ(
          i,
          edge.ax + (edge.bx - edge.ax) * t,
          edge.ay + (edge.by - edge.ay) * t,
          edge.az + (edge.bz - edge.az) * t
        );
      }
      posAttr.needsUpdate = true;
    }

    if (groupRef.current) {
      if (reducedMotion) {
        groupRef.current.rotation.y += delta * 0.015;
      } else {
        groupRef.current.rotation.y += delta * (0.075 + snap.energy * 0.14);
        groupRef.current.rotation.x += (snap.pointerY * 0.14 - groupRef.current.rotation.x) * 0.05;
        groupRef.current.rotation.z += (-snap.pointerX * 0.08 - groupRef.current.rotation.z) * 0.05;
      }
    }

    if (shockRingRef.current) {
      const visible = snap.shockwaveIntensity > 0.01 && !reducedMotion;
      shockRingRef.current.visible = visible;
      if (visible) {
        shockRingRef.current.scale.setScalar(Math.max(0.15, snap.shockwaveRadius));
        const mat = shockRingRef.current.material as THREE.MeshBasicMaterial;
        mat.opacity = snap.shockwaveIntensity * 0.34;
        mat.color.copy(primaryColorObj);
      }
    }
  });

  return (
    <>
      <points geometry={dustGeometry}>
        <pointsMaterial
          color="#60A5FA"
          size={0.028}
          transparent
          opacity={0.35}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </points>

      <group ref={groupRef}>
        <lineSegments geometry={filamentGeometry} material={filamentMaterial} />
        <points geometry={nodeGeometry} material={nodeMaterial} />
        <points geometry={packetGeometry} material={packetMaterial} />

        <mesh ref={shockRingRef} visible={false}>
          <ringGeometry args={[0.96, 1.0, 72]} />
          <meshBasicMaterial
            color={accentHex}
            transparent
            opacity={0}
            side={THREE.DoubleSide}
            depthWrite={false}
            blending={THREE.AdditiveBlending}
          />
        </mesh>
      </group>
    </>
  );
}

export function NeuralNetworkCanvas(props: NeuralNetworkCanvasProps) {
  const audioBandsRef = useAudioReactivity(props.micReactive && !props.reducedMotion);

  return (
    <div
      className="absolute inset-0 bg-black"
      aria-label="J.A.R.V.I.S. Living 3D Neural Network"
    >
      <Canvas
        camera={{ position: [0, 0, 5.8], fov: 46 }}
        dpr={[1, 2]}
        gl={{ antialias: true, alpha: false, powerPreference: "high-performance" }}
      >
        <color attach="background" args={["#000000"]} />
        <LivingNeuralRig
          accentHex={props.accentHex}
          posture={props.posture}
          voiceState={props.voiceState}
          stimulusEnergy={props.stimulusEnergy}
          activeAgentsCount={props.activeAgentsCount}
          lockdownActive={props.lockdownActive}
          reducedMotion={props.reducedMotion}
          pulseSignal={props.pulseSignal}
          audioBandsRef={audioBandsRef}
        />
      </Canvas>
    </div>
  );
}
