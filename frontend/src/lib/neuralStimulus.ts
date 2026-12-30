export interface AudioBands {
  bass: number; // 0..1 low-frequency expansion
  mid: number;  // 0..1 vocal range radial vibration
  high: number; // 0..1 crisp shimmer & synaptic spark burst
}

export interface ResonanceProfile {
  baseAmp: number;
  baseFreq: number;
  breathingRate: number;
  packetSpeed: number;
  primaryColor: string;
  sparkColor: string;
}

export interface StimulusSnapshot {
  energy: number;
  vibrationAmp: number;
  vibrationFreq: number;
  shockwaveRadius: number;
  shockwaveIntensity: number;
  pointerX: number;
  pointerY: number;
  pointerStrength: number;
  bass: number;
  mid: number;
  high: number;
  packetSpeed: number;
  primaryColor: string;
  sparkColor: string;
}

export interface NeuralNodeData {
  positions: Float32Array;
  phases: Float32Array;
  sizes: Float32Array;
  coreWeights: Float32Array;
  count: number;
}

export interface NeuralFilamentData {
  positions: Float32Array;
  phases: Float32Array;
  midpoints: Float32Array;
  segmentCount: number;
  edges: Array<{ ax: number; ay: number; az: number; bx: number; by: number; bz: number }>;
}

export interface NeuralTopology {
  nodes: NeuralNodeData;
  filaments: NeuralFilamentData;
  dustPositions: Float32Array;
  dustCount: number;
}

/** Deterministic PRNG (Mulberry32) so the 3D neural constellation is stable across renders. */
function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function resolveResonanceProfile(
  posture: string,
  accentHex: string,
  lockdownActive: boolean
): ResonanceProfile {
  const safeAccent = accentHex || "#00D4FF";

  if (lockdownActive) {
    return {
      baseAmp: 0.085,
      baseFreq: 18.0,
      breathingRate: 3.4,
      packetSpeed: 2.2,
      primaryColor: "#FF3B5C",
      sparkColor: "#FFB3C1",
    };
  }

  switch (posture) {
    case "urgent_crisis":
      return {
        baseAmp: 0.075,
        baseFreq: 15.5,
        breathingRate: 2.9,
        packetSpeed: 2.0,
        primaryColor: "#FF6B4A",
        sparkColor: "#FFD166",
      };
    case "meeting_imminent":
      return {
        baseAmp: 0.052,
        baseFreq: 11.0,
        breathingRate: 2.1,
        packetSpeed: 1.55,
        primaryColor: safeAccent,
        sparkColor: "#FFD166",
      };
    case "in_meeting":
      return {
        baseAmp: 0.012,
        baseFreq: 4.5,
        breathingRate: 0.9,
        packetSpeed: 0.55,
        primaryColor: safeAccent,
        sparkColor: "#93C5FD",
      };
    case "deep_work":
      return {
        baseAmp: 0.032,
        baseFreq: 8.5,
        breathingRate: 1.35,
        packetSpeed: 1.15,
        primaryColor: safeAccent,
        sparkColor: "#7DD3FC",
      };
    case "collaborating_in_room":
      return {
        baseAmp: 0.044,
        baseFreq: 10.2,
        breathingRate: 1.75,
        packetSpeed: 1.35,
        primaryColor: safeAccent,
        sparkColor: "#FDE68A",
      };
    default:
      return {
        baseAmp: 0.024,
        baseFreq: 7.2,
        breathingRate: 1.2,
        packetSpeed: 0.95,
        primaryColor: safeAccent,
        sparkColor: "#FFE29A",
      };
  }
}

/**
 * Generates a multi-layered 3D neural network constellation:
 * - Dense luminous inner core
 * - Interconnected mid-shell synaptic lattice
 * - Distant cosmic dust field
 */
export function generateNeuralTopology(
  nodeCount = 260,
  maxConnectionsPerNode = 4,
  seed = 20261230
): NeuralTopology {
  const rand = mulberry32(seed);
  const positions = new Float32Array(nodeCount * 3);
  const phases = new Float32Array(nodeCount);
  const sizes = new Float32Array(nodeCount);
  const coreWeights = new Float32Array(nodeCount);

  for (let i = 0; i < nodeCount; i++) {
    const u = rand();
    const v = rand();
    const theta = u * Math.PI * 2.0;
    const phi = Math.acos(2.0 * v - 1.0);

    const isCore = i < Math.floor(nodeCount * 0.32);
    const radius = isCore
      ? 0.25 + Math.pow(rand(), 0.75) * 1.15
      : 1.15 + Math.pow(rand(), 0.85) * 1.75;

    const x = radius * Math.sin(phi) * Math.cos(theta) * 1.28;
    const y = radius * Math.cos(phi) * 0.86;
    const z = radius * Math.sin(phi) * Math.sin(theta) * 1.05;

    positions[i * 3] = x;
    positions[i * 3 + 1] = y;
    positions[i * 3 + 2] = z;
    phases[i] = rand() * Math.PI * 2.0;
    sizes[i] = isCore ? 1.15 + rand() * 1.35 : 0.55 + rand() * 1.05;
    coreWeights[i] = Math.max(0.0, 1.0 - radius / 3.1);
  }

  const edges: Array<{ ax: number; ay: number; az: number; bx: number; by: number; bz: number; phaseA: number; phaseB: number }> = [];
  const maxDistSq = 1.05 * 1.05;

  for (let i = 0; i < nodeCount; i++) {
    const ax = positions[i * 3];
    const ay = positions[i * 3 + 1];
    const az = positions[i * 3 + 2];

    let linked = 0;
    for (let j = i + 1; j < nodeCount && linked < maxConnectionsPerNode; j++) {
      const bx = positions[j * 3];
      const by = positions[j * 3 + 1];
      const bz = positions[j * 3 + 2];

      const dx = ax - bx;
      const dy = ay - by;
      const dz = az - bz;
      const distSq = dx * dx + dy * dy + dz * dz;
      if (distSq < maxDistSq && distSq > 0.04) {
        edges.push({
          ax,
          ay,
          az,
          bx,
          by,
          bz,
          phaseA: phases[i],
          phaseB: phases[j],
        });
        linked += 1;
      }
    }
  }

  const segCount = edges.length;
  const fPositions = new Float32Array(segCount * 6);
  const fPhases = new Float32Array(segCount * 2);
  const fMidpoints = new Float32Array(segCount * 2);

  for (let e = 0; e < segCount; e++) {
    const edge = edges[e];
    const base = e * 6;
    fPositions[base] = edge.ax;
    fPositions[base + 1] = edge.ay;
    fPositions[base + 2] = edge.az;
    fPositions[base + 3] = edge.bx;
    fPositions[base + 4] = edge.by;
    fPositions[base + 5] = edge.bz;

    fPhases[e * 2] = edge.phaseA;
    fPhases[e * 2 + 1] = edge.phaseB;

    fMidpoints[e * 2] = 0.0;
    fMidpoints[e * 2 + 1] = 1.0;
  }

  const dustCount = 220;
  const dustPositions = new Float32Array(dustCount * 3);
  for (let d = 0; d < dustCount; d++) {
    dustPositions[d * 3] = (rand() - 0.5) * 14.0;
    dustPositions[d * 3 + 1] = (rand() - 0.5) * 9.0;
    dustPositions[d * 3 + 2] = -2.0 - rand() * 5.0;
  }

  return {
    nodes: { positions, phases, sizes, coreWeights, count: nodeCount },
    filaments: {
      positions: fPositions,
      phases: fPhases,
      midpoints: fMidpoints,
      segmentCount: segCount,
      edges: edges.map(({ ax, ay, az, bx, by, bz }) => ({ ax, ay, az, bx, by, bz })),
    },
    dustPositions,
    dustCount,
  };
}

/**
 * 60 FPS Spring-Damper Stimulus Physics Engine driving physical vibration,
 * shockwaves, pointer magnetic ripple, and live audio reactivity.
 */
export class NeuralStimulusEngine {
  private energy = 0.14;
  private energyVelocity = 0.0;
  private shockwaveRadius = 0.0;
  private shockwaveIntensity = 0.0;
  private pointerX = 0.0;
  private pointerY = 0.0;
  private pointerStrength = 0.0;
  private smoothBass = 0.0;
  private smoothMid = 0.0;
  private smoothHigh = 0.0;

  injectImpulse(strength: number, launchShockwave = false): void {
    const clamped = Math.max(0.05, Math.min(1.0, strength));
    this.energyVelocity += clamped * 3.8;
    this.energy = Math.min(1.0, this.energy + clamped * 0.42);

    if (launchShockwave) {
      this.shockwaveRadius = 0.12;
      this.shockwaveIntensity = Math.min(1.0, 0.55 + clamped * 0.45);
    }
  }

  setPointer(ndcX: number, ndcY: number, active: boolean): void {
    this.pointerX = Math.max(-1.0, Math.min(1.0, ndcX));
    this.pointerY = Math.max(-1.0, Math.min(1.0, ndcY));
    this.pointerStrength = active ? 1.0 : 0.0;
  }

  step(
    deltaSec: number,
    params: {
      targetEnergy: number;
      voiceState: string;
      activeAgentsCount: number;
      posture: string;
      accentHex: string;
      lockdownActive: boolean;
      reducedMotion: boolean;
      audioBands?: AudioBands;
    }
  ): StimulusSnapshot {
    const dt = Math.min(0.05, Math.max(0.001, deltaSec));
    const profile = resolveResonanceProfile(
      params.posture,
      params.accentHex,
      params.lockdownActive
    );

    const isSpeaking = params.voiceState === "speaking";
    const isListening =
      params.voiceState === "capturing_command" || params.voiceState === "processing";
    const agentBoost = Math.min(0.4, params.activeAgentsCount * 0.06);
    const voiceBoost = isSpeaking ? 0.52 : isListening ? 0.3 : 0.0;

    const rawBass = params.audioBands?.bass ?? (isSpeaking ? 0.42 : 0.0);
    const rawMid = params.audioBands?.mid ?? (isSpeaking ? 0.58 : isListening ? 0.24 : 0.0);
    const rawHigh = params.audioBands?.high ?? (isSpeaking ? 0.48 : 0.0);
    const audioAlpha = Math.min(1.0, dt * 14.0);
    this.smoothBass += (rawBass - this.smoothBass) * audioAlpha;
    this.smoothMid += (rawMid - this.smoothMid) * audioAlpha;
    this.smoothHigh += (rawHigh - this.smoothHigh) * audioAlpha;

    const restTarget = Math.min(
      1.0,
      Math.max(params.targetEnergy, 0.12 + agentBoost + voiceBoost + this.smoothMid * 0.45)
    );

    const stiffness = 18.0;
    const damping = 5.4;
    const accel = (restTarget - this.energy) * stiffness - this.energyVelocity * damping;
    this.energyVelocity += accel * dt;
    this.energy = Math.max(0.05, Math.min(1.0, this.energy + this.energyVelocity * dt));

    if (this.shockwaveIntensity > 0.005) {
      this.shockwaveRadius += dt * 3.6;
      this.shockwaveIntensity *= Math.exp(-dt * 2.1);
      if (this.shockwaveRadius > 5.2 || this.shockwaveIntensity < 0.005) {
        this.shockwaveIntensity = 0.0;
        this.shockwaveRadius = 0.0;
      }
    }

    this.pointerStrength *= Math.exp(-dt * 1.4);

    if (params.reducedMotion) {
      return {
        energy: Math.min(0.35, this.energy),
        vibrationAmp: 0.0,
        vibrationFreq: 0.0,
        shockwaveRadius: 0.0,
        shockwaveIntensity: 0.0,
        pointerX: 0.0,
        pointerY: 0.0,
        pointerStrength: 0.0,
        bass: 0.0,
        mid: 0.0,
        high: 0.0,
        packetSpeed: 0.15,
        primaryColor: profile.primaryColor,
        sparkColor: profile.sparkColor,
      };
    }

    const vibrationAmp =
      profile.baseAmp + this.energy * 0.095 + this.smoothMid * 0.085 + this.smoothHigh * 0.035;
    const vibrationFreq =
      profile.baseFreq + this.energy * 14.0 + this.smoothHigh * 12.0;

    return {
      energy: this.energy,
      vibrationAmp,
      vibrationFreq,
      shockwaveRadius: this.shockwaveRadius,
      shockwaveIntensity: this.shockwaveIntensity,
      pointerX: this.pointerX,
      pointerY: this.pointerY,
      pointerStrength: this.pointerStrength,
      bass: this.smoothBass,
      mid: this.smoothMid,
      high: this.smoothHigh,
      packetSpeed: profile.packetSpeed + this.energy * 1.4 + agentBoost * 1.8,
      primaryColor: profile.primaryColor,
      sparkColor: profile.sparkColor,
    };
  }
}
