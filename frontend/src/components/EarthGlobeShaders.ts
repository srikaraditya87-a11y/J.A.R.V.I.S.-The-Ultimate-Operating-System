export const GLOBE_SURFACE_VERTEX_SHADER = /* glsl */ `
  varying vec3 vNormalWorld;
  varying vec3 vViewDir;
  varying vec3 vLocalPos;

  void main() {
    vLocalPos = position;
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vNormalWorld = normalize(mat3(modelMatrix) * normal);
    vViewDir = normalize(cameraPosition - worldPos.xyz);
    gl_Position = projectionMatrix * viewMatrix * worldPos;
  }
`;

export const GLOBE_SURFACE_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uAccentColor;
  uniform float uTime;
  uniform float uEnergy;
  uniform float uLockdown;

  varying vec3 vNormalWorld;
  varying vec3 vViewDir;
  varying vec3 vLocalPos;

  void main() {
    vec3 n = normalize(vNormalWorld);
    vec3 v = normalize(vViewDir);
    float fresnel = pow(clamp(1.0 - max(dot(n, v), 0.0), 0.0, 1.0), 2.8);

    // Subtle procedural lat/lon holographic graticule
    vec3 unitPos = normalize(vLocalPos);
    float lat = asin(clamp(unitPos.y, -1.0, 1.0));
    float lon = atan(unitPos.z, unitPos.x);

    float latGrid = smoothstep(0.975, 0.996, abs(cos(lat * 12.0)));
    float lonGrid = smoothstep(0.975, 0.996, abs(cos(lon * 12.0)));
    float grid = max(latGrid, lonGrid) * 0.22;

    // Gentle scanning telemetry meridian sweep
    float sweep = smoothstep(0.96, 1.0, cos(lon - uTime * 0.45)) * (0.14 + uEnergy * 0.25);

    vec3 deepOcean = vec3(0.015, 0.045, 0.11);
    vec3 rimColor = mix(uAccentColor, vec3(1.0, 0.23, 0.36), uLockdown);

    vec3 col = deepOcean;
    col += rimColor * (grid + sweep);
    col += rimColor * fresnel * (1.05 + uEnergy * 0.55);

    gl_FragColor = vec4(col, 0.96);
  }
`;

export const CITY_LIGHTS_VERTEX_SHADER = /* glsl */ `
  uniform float uTime;
  uniform float uEnergy;
  uniform float uPixelRatio;

  attribute float aIntensity;
  attribute float aPhase;

  varying float vIntensity;

  void main() {
    vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
    gl_Position = projectionMatrix * mvPosition;
    float twinkle = 0.78 + 0.22 * sin(uTime * 2.4 + aPhase);
    vIntensity = aIntensity * twinkle * (0.85 + uEnergy * 0.45);
    gl_PointSize = clamp(((5.8 + aIntensity * 6.2) * uPixelRatio) / max(1.0, -mvPosition.z), 1.8, 16.0);
  }
`;

export const CITY_LIGHTS_FRAGMENT_SHADER = /* glsl */ `
  uniform vec3 uWarmColor;
  uniform vec3 uAccentColor;

  varying float vIntensity;

  void main() {
    vec2 uv = gl_PointCoord - vec2(0.5);
    float d = length(uv);
    if (d > 0.5) discard;

    float core = smoothstep(0.24, 0.0, d);
    float halo = pow(clamp(1.0 - d * 2.0, 0.0, 1.0), 2.1);
    vec3 col = mix(uWarmColor, uAccentColor, 0.14);
    col = mix(col, vec3(1.0, 0.97, 0.88), core * 0.72);
    gl_FragColor = vec4(col, halo * clamp(vIntensity, 0.2, 1.0));
  }
`;
