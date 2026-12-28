export interface WorldLightingState {
  minuteOfDay: number;
  normalizedDay: number;
  sunHeight: number;
  daylight: number;
  ambientIntensity: number;
  directionalIntensity: number;
  skyColor: number;
}

/** Pure, deterministic lighting curve; 0 minutes is midnight. */
export function worldLightingAt(minuteOfDay: number): WorldLightingState {
  if (!Number.isFinite(minuteOfDay)) {
    throw new RangeError("minuteOfDay must be finite");
  }
  const minute = ((Math.floor(minuteOfDay) % 1440) + 1440) % 1440;
  const normalizedDay = minute / 1440;
  const solarAngle = normalizedDay * Math.PI * 2 - Math.PI / 2;
  const sunHeight = Math.sin(solarAngle);
  const daylight = Math.max(0, Math.min(1, (sunHeight + 0.12) / 0.78));
  const twilight = Math.max(0, 1 - Math.abs(sunHeight) / 0.28) * 0.35;
  const ambientIntensity = 0.16 + daylight * 0.72 + twilight;
  const directionalIntensity = 0.08 + daylight * 2.1;
  const skyColor = daylight > 0.12 ? 0x9bbbd0 : 0x101a2d;
  return {
    minuteOfDay: minute,
    normalizedDay,
    sunHeight,
    daylight,
    ambientIntensity,
    directionalIntensity,
    skyColor,
  };
}
