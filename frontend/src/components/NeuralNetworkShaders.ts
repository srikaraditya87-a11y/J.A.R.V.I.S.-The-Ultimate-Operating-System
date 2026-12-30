export const NODE_VERTEX_SHADER = /* glsl */ `
  uniform float uTime;
  uniform float uVibrationAmp;
  uniform float uVibrationFreq;
  uniform float uBass;
  uniform float uEnergy;
  uniform float uShockwaveRadius;
  uniform float uShockwaveIntensity;
  uniform vec3 uPointer3D;
  uniform float uPointerStrength;
  uniform float uPixelRatio;

  attribute float aPhase;
  attribute float aSize;
  attribute float aCoreWeight;

  varying float vGlow;
  varying float vCoreWeight;
  varying float vSpark;

  void main() {
    vec3 pos = position;
    float distFromCenter = length(pos);
    vec3 radialDir = distFromCenter > 0.001 ? normalize(pos) : vec3(0.0, 1.0, 0.0);

    // 1. Organic 3D harmonic breathing + bass expansion
    float breath = sin(uTime * 1.45 + aPhase) * (0.04 + uBass * 0.16);
    pos += radialDir * breath;

    // 2. High-frequency tactile stimulus vibration (voice, typing, active agents)
    float vibWave = sin(uTime * uVibrationFreq + aPhase * 6.2831 + distFromCenter * 3.1);
    vec3 tangentJitter = vec3(
      sin(uTime * (uVibrationFreq * 1.13) + aPhase * 4.7),
      cos(uTime * (uVibrationFreq * 0.91) + aPhase * 5.3),
      sin(uTime * (uVibrationFreq * 1.07) + aPhase * 3.9)
    );
    pos += (radialDir * vibWave * 0.65 + tangentJitter * 0.35) * uVibrationAmp * (0.55 + aCoreWeight * 0.85);

    // 3. Expanding 3D shockwave ring displacement & flare
    float waveDelta = abs(distFromCenter - uShockwaveRadius);
    float shockFlare = smoothstep(0.62, 0.0, waveDelta) * uShockwaveIntensity;
    pos += radialDir * shockFlare * 0.24;

    // 4. Cursor hover magnetic ripple
    vec3 toPointer = pos - uPointer3D;
    float ptrDist = length(toPointer);
    float ptrInfluence = smoothstep(1.9, 0.0, ptrDist) * uPointerStrength;
    if (ptrDist > 0.001) {
      pos += normalize(toPointer) * ptrInfluence * 0.18;
    }

    vec4 mvPosition = modelViewMatrix * vec4(pos, 1.0);
    gl_Position = projectionMatrix * mvPosition;

    vCoreWeight = aCoreWeight;
    vSpark = clamp(shockFlare * 1.2 + ptrInfluence * 0.7 + max(0.0, vibWave) * uEnergy * 0.55, 0.0, 1.0);
    vGlow = clamp(0.45 + aCoreWeight * 0.45 + vSpark * 0.65, 0.0, 1.35);

    float pointSize = aSize * (10.5 + uEnergy * 6.0 + shockFlare * 9.0) * uPixelRatio;
    gl_PointSize = clamp(pointSize / max(1.0, -mvPosition.z), 2.0, 38.0);
  }
`;

export const NODE_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uPrimaryColor;
  uniform vec3 uSparkColor;

  varying float vGlow;
  varying float vCoreWeight;
  varying float vSpark;

  void main() {
    vec2 uv = gl_PointCoord - vec2(0.5);
    float d = length(uv);
    if (d > 0.5) discard;

    float core = smoothstep(0.22, 0.0, d);
    float halo = pow(clamp(1.0 - d * 2.0, 0.0, 1.0), 2.3);

    vec3 baseCol = mix(uPrimaryColor, uSparkColor, clamp(vSpark * 0.8 + vCoreWeight * 0.35, 0.0, 1.0));
    vec3 finalCol = mix(baseCol, vec3(1.0, 0.98, 0.94), core * 0.78);
    float alpha = (halo * 0.72 + core * 0.9) * clamp(vGlow, 0.25, 1.0);

    gl_FragColor = vec4(finalCol, alpha);
  }
`;

export const FILAMENT_VERTEX_SHADER = /* glsl */ `
  uniform float uTime;
  uniform float uVibrationAmp;
  uniform float uVibrationFreq;
  uniform float uBass;
  uniform float uEnergy;
  uniform float uShockwaveRadius;
  uniform float uShockwaveIntensity;
  uniform vec3 uPointer3D;
  uniform float uPointerStrength;

  attribute float aPhase;
  attribute float aEndpoint;

  varying float vIntensity;

  void main() {
    vec3 pos = position;
    float distFromCenter = length(pos);
    vec3 radialDir = distFromCenter > 0.001 ? normalize(pos) : vec3(0.0, 1.0, 0.0);

    float breath = sin(uTime * 1.45 + aPhase) * (0.04 + uBass * 0.16);
    float vibWave = sin(uTime * uVibrationFreq + aPhase * 6.2831 + distFromCenter * 3.1);
    vec3 tangentJitter = vec3(
      sin(uTime * (uVibrationFreq * 1.13) + aPhase * 4.7),
      cos(uTime * (uVibrationFreq * 0.91) + aPhase * 5.3),
      sin(uTime * (uVibrationFreq * 1.07) + aPhase * 3.9)
    );
    float coreWeight = max(0.0, 1.0 - distFromCenter / 3.1);
    pos += radialDir * breath;
    pos += (radialDir * vibWave * 0.65 + tangentJitter * 0.35) * uVibrationAmp * (0.55 + coreWeight * 0.85);

    float waveDelta = abs(distFromCenter - uShockwaveRadius);
    float shockFlare = smoothstep(0.62, 0.0, waveDelta) * uShockwaveIntensity;
    pos += radialDir * shockFlare * 0.24;

    vec3 toPointer = pos - uPointer3D;
    float ptrDist = length(toPointer);
    float ptrInfluence = smoothstep(1.9, 0.0, ptrDist) * uPointerStrength;
    if (ptrDist > 0.001) {
      pos += normalize(toPointer) * ptrInfluence * 0.18;
    }

    gl_Position = projectionMatrix * modelViewMatrix * vec4(pos, 1.0);
    vIntensity = clamp(0.14 + coreWeight * 0.26 + uEnergy * 0.25 + shockFlare * 0.75 + ptrInfluence * 0.45, 0.08, 1.0);
  }
`;

export const FILAMENT_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uPrimaryColor;
  uniform vec3 uSparkColor;
  uniform float uEnergy;

  varying float vIntensity;

  void main() {
    vec3 col = mix(uPrimaryColor, uSparkColor, clamp(vIntensity * 0.45 * uEnergy, 0.0, 0.65));
    gl_FragColor = vec4(col, vIntensity * 0.52);
  }
`;

export const PACKET_VERTEX_SHADER = /* glsl */ `
  uniform float uPixelRatio;
  attribute float aWarmth;
  varying float vWarmth;

  void main() {
    vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mvPosition;
    vWarmth = aWarmth;
    gl_PointSize = clamp((24.0 * uPixelRatio) / max(1.0, -mvPosition.z), 3.0, 26.0);
  }
`;

export const PACKET_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uPrimaryColor;
  uniform vec3 uSparkColor;
  varying float vWarmth;

  void main() {
    vec2 uv = gl_PointCoord - vec2(0.5);
    float d = length(uv);
    if (d > 0.5) discard;
    float core = smoothstep(0.24, 0.0, d);
    float halo = pow(clamp(1.0 - d * 2.0, 0.0, 1.0), 2.0);
    vec3 col = mix(uPrimaryColor, uSparkColor, vWarmth);
    col = mix(col, vec3(1.0), core * 0.85);
    gl_FragColor = vec4(col, halo * 0.92);
  }
`;
