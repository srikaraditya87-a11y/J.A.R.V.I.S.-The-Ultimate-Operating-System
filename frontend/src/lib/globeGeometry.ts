export interface ContinentHub {
  id: string;
  city: string;
  continent: string;
  timezone: string;
  lat: number;
  lon: number;
  isHome?: boolean;
}

export interface Vec3Tuple {
  x: number;
  y: number;
  z: number;
}

export interface CityLightField {
  positions: Float32Array;
  intensities: Float32Array;
  phases: Float32Array;
  count: number;
}

/** 6 inhabited continents + Hyderabad home anchor matching backend/agents/domain/agent_05_navigation.py */
export const SIX_CONTINENT_HUBS: ContinentHub[] = [
  {
    id: "hyderabad",
    city: "Hyderabad",
    continent: "Asia",
    timezone: "Asia/Kolkata",
    lat: 17.385,
    lon: 78.4867,
    isHome: true,
  },
  {
    id: "london",
    city: "London",
    continent: "Europe",
    timezone: "Europe/London",
    lat: 51.5072,
    lon: -0.1276,
  },
  {
    id: "new_york",
    city: "New York",
    continent: "North America",
    timezone: "America/New_York",
    lat: 40.7128,
    lon: -74.006,
  },
  {
    id: "sao_paulo",
    city: "Sao Paulo",
    continent: "South America",
    timezone: "America/Sao_Paulo",
    lat: -23.5505,
    lon: -46.6333,
  },
  {
    id: "johannesburg",
    city: "Johannesburg",
    continent: "Africa",
    timezone: "Africa/Johannesburg",
    lat: -26.2041,
    lon: 28.0473,
  },
  {
    id: "tokyo",
    city: "Tokyo",
    continent: "Asia",
    timezone: "Asia/Tokyo",
    lat: 35.6762,
    lon: 139.6503,
  },
  {
    id: "sydney",
    city: "Sydney",
    continent: "Oceania",
    timezone: "Australia/Sydney",
    lat: -33.8688,
    lon: 151.2093,
  },
];

/** Converts geographic (lat, lon) in degrees to Three.js right-handed 3D sphere coordinates. */
export function latLonToVec3(latDeg: number, lonDeg: number, radius: number): Vec3Tuple {
  const phi = ((90 - latDeg) * Math.PI) / 180;
  const theta = ((lonDeg + 180) * Math.PI) / 180;
  return {
    x: -radius * Math.sin(phi) * Math.cos(theta),
    y: radius * Math.cos(phi),
    z: radius * Math.sin(phi) * Math.sin(theta),
  };
}

/** Deterministic PRNG for zero-flicker procedural continental city lights. */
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

interface ContinentalCluster {
  latCenter: number;
  lonCenter: number;
  latSpread: number;
  lonSpread: number;
  weight: number;
}

const CONTINENTAL_CLUSTERS: ContinentalCluster[] = [
  { latCenter: 20.5, lonCenter: 78.5, latSpread: 11.0, lonSpread: 10.5, weight: 185 },
  { latCenter: 49.0, lonCenter: 10.0, latSpread: 8.5, lonSpread: 18.0, weight: 195 },
  { latCenter: 26.0, lonCenter: 48.0, latSpread: 7.5, lonSpread: 12.0, weight: 85 },
  { latCenter: 34.0, lonCenter: 122.0, latSpread: 10.5, lonSpread: 16.0, weight: 190 },
  { latCenter: 7.0, lonCenter: 106.0, latSpread: 9.0, lonSpread: 14.0, weight: 95 },
  { latCenter: 39.0, lonCenter: -84.0, latSpread: 9.5, lonSpread: 16.0, weight: 170 },
  { latCenter: 37.5, lonCenter: -120.0, latSpread: 8.0, lonSpread: 6.5, weight: 85 },
  { latCenter: -20.0, lonCenter: -50.0, latSpread: 14.0, lonSpread: 12.0, weight: 110 },
  { latCenter: 28.0, lonCenter: 18.0, latSpread: 6.0, lonSpread: 15.0, weight: 75 },
  { latCenter: -18.0, lonCenter: 26.0, latSpread: 14.0, lonSpread: 10.0, weight: 80 },
  { latCenter: -30.0, lonCenter: 146.0, latSpread: 8.5, lonSpread: 9.5, weight: 65 },
];

/** Generates realistic offline golden night-side city light clusters across all 6 continents. */
export function generateProceduralCityLights(radius = 1.62, seed = 20261230): CityLightField {
  const rand = mulberry32(seed);
  const total = CONTINENTAL_CLUSTERS.reduce((acc, c) => acc + c.weight, 0);
  const positions = new Float32Array(total * 3);
  const intensities = new Float32Array(total);
  const phases = new Float32Array(total);

  let cursor = 0;
  for (const cluster of CONTINENTAL_CLUSTERS) {
    for (let i = 0; i < cluster.weight; i++) {
      const rLat = ((rand() + rand() + rand()) / 3 - 0.5) * 2.0;
      const rLon = ((rand() + rand() + rand()) / 3 - 0.5) * 2.0;
      const lat = Math.max(-75, Math.min(75, cluster.latCenter + rLat * cluster.latSpread));
      const lon = cluster.lonCenter + rLon * cluster.lonSpread;
      const pt = latLonToVec3(lat, lon, radius);

      positions[cursor * 3] = pt.x;
      positions[cursor * 3 + 1] = pt.y;
      positions[cursor * 3 + 2] = pt.z;
      const coreDist = Math.sqrt(rLat * rLat + rLon * rLon);
      intensities[cursor] = Math.max(0.25, 1.0 - coreDist * 0.72);
      phases[cursor] = rand() * Math.PI * 2.0;
      cursor += 1;
    }
  }

  return { positions, intensities, phases, count: total };
}

/** Generates a smooth elevated 3D great-circle arc connecting two geographic hubs. */
export function generateGreatCircleArc(
  from: ContinentHub,
  to: ContinentHub,
  radius = 1.62,
  maxAltitude = 0.42,
  segments = 36
): Float32Array {
  const p0 = latLonToVec3(from.lat, from.lon, 1.0);
  const p1 = latLonToVec3(to.lat, to.lon, 1.0);

  const dot = Math.max(-1, Math.min(1, p0.x * p1.x + p0.y * p1.y + p0.z * p1.z));
  const omega = Math.acos(dot);
  const sinOmega = Math.sin(omega);

  const out = new Float32Array((segments + 1) * 3);
  for (let i = 0; i <= segments; i++) {
    const t = i / segments;
    let x: number;
    let y: number;
    let z: number;

    if (sinOmega < 1e-4) {
      x = p0.x + (p1.x - p0.x) * t;
      y = p0.y + (p1.y - p0.y) * t;
      z = p0.z + (p1.z - p0.z) * t;
    } else {
      const a = Math.sin((1 - t) * omega) / sinOmega;
      const b = Math.sin(t * omega) / sinOmega;
      x = a * p0.x + b * p1.x;
      y = a * p0.y + b * p1.y;
      z = a * p0.z + b * p1.z;
    }

    const len = Math.sqrt(x * x + y * y + z * z) || 1;
    const lift = radius + Math.sin(t * Math.PI) * maxAltitude;
    out[i * 3] = (x / len) * lift;
    out[i * 3 + 1] = (y / len) * lift;
    out[i * 3 + 2] = (z / len) * lift;
  }
  return out;
}
