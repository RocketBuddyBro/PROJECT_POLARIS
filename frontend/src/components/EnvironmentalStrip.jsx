import React from "react";

function firstValue(source, paths) {
  for (const path of paths) {
    const value = path.split(".").reduce((object, key) => object?.[key], source);
    if (value !== undefined && value !== null && value !== "") return value;
  }
  return null;
}

function display(value, suffix = "") {
  if (value === null || value === undefined || value === "") return "--";
  if (typeof value === "number") return `${value}${suffix}`;
  return String(value);
}

export function EnvironmentalStrip({ data }) {
  const weatherPayload = data?.weather;
  const spacePayload = data?.space_weather;
  const sources = [weatherPayload?.source, spacePayload?.source].filter(Boolean).map((value) => String(value).toLowerCase());
  const rawStatus = firstValue(data, ["freshness", "cache_status", "data_status"]);
  const statusText = String(rawStatus || "").toLowerCase();
  const freshness = ["fallback", "stale", "cached", "live"].find((status) =>
    statusText.includes(status) || sources.includes(status),
  ) || (
    weatherPayload?.is_stale || spacePayload?.is_stale
      ? "stale"
      : "fallback"
  );
  const weatherCondition = firstValue(data, [
    "weather.summary",
    "weather.condition",
    "weather.weather_summary",
    "weather_data.summary",
  ]);
  const weatherTemperature = firstValue(data, [
    "weather.aggregate.temperature",
    "weather.data.temperature",
    "weather_data.temperature",
  ]);
  const weather = weatherCondition
    ? display(weatherCondition)
    : weatherTemperature !== null
      ? `Ambient ${display(weatherTemperature, "°C")}`
      : "--";
  const solar = firstValue(data, [
    "solar_load",
    "solar.load",
    "solar.radiation",
    "solar_w_m2",
    "weather.aggregate.shortwave_radiation",
    "weather.data.shortwave_radiation",
  ]);
  const gpsRisk = firstValue(data, ["space_weather.data.risk_level", "gps_status", "gps.status"]);
  const gps = gpsRisk === "minimal" ? "Nominal" : gpsRisk;
  const alertsCount = firstValue(data, ["space_weather.data.count"]);
  const spaceWeather = firstValue(data, [
    "space_weather.summary",
    "space_weather.data.reason",
    "space_weather_status",
  ]) ?? (alertsCount !== null ? `${alertsCount} alerts` : gpsRisk);

  return (
    <section className="environment-strip panel" aria-label="Route environmental conditions">
      <div className="environment-title">
        <p className="eyebrow">ROUTE CONDITIONS</p>
        <span className={`freshness freshness-${freshness}`}>{freshness.toUpperCase()}</span>
      </div>
      <EnvironmentalMetric label="Weather" value={display(weather)} />
      <EnvironmentalMetric label="Solar load" value={display(solar, " W/m²")} />
      <EnvironmentalMetric label="GPS integrity" value={display(gps)} />
      <EnvironmentalMetric label="Space weather" value={display(spaceWeather)} />
    </section>
  );
}

function EnvironmentalMetric({ label, value }) {
  return <div className="environment-metric"><span>{label}</span><strong>{value}</strong></div>;
}
