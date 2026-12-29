import React from "react";

function RollingChart({ title, readings, field, color, unit, safeRange, safeField, ariaLabel }) {
  const width = 660;
  const height = 220;
  const padding = { top: 18, right: 18, bottom: 30, left: 44 };
  const values = readings
    .map((reading) => Number(reading[field]))
    .filter(Number.isFinite);
  const rangeValues = safeRange && safeField
    ? [Number(safeRange.min_temp), Number(safeRange.max_temp)].filter(Number.isFinite)
    : [];
  const allValues = [...values, ...rangeValues];
  const minimum = allValues.length ? Math.min(...allValues) : 0;
  const maximum = allValues.length ? Math.max(...allValues) : 100;
  const spread = Math.max(maximum - minimum, 1);
  const yMin = allValues.length ? minimum - spread * 0.14 : 0;
  const yMax = allValues.length ? maximum + spread * 0.14 : 100;
  const plotWidth = width - padding.left - padding.right;
  const plotHeight = height - padding.top - padding.bottom;
  const x = (index) => padding.left + (values.length < 2 ? plotWidth / 2 : (index / (values.length - 1)) * plotWidth);
  const y = (value) => padding.top + ((yMax - value) / (yMax - yMin)) * plotHeight;
  const points = values.map((value, index) => `${x(index)},${y(value)}`).join(" ");
  const showBand = safeRange && safeField &&
    Number.isFinite(Number(safeRange.min_temp)) &&
    Number.isFinite(Number(safeRange.max_temp));

  return (
    <article className="chart-card panel">
      <div className="panel-heading">
        <div>
          <p className="eyebrow">LIVE TELEMETRY</p>
          <h2>{title}</h2>
        </div>
        <span className="chart-legend"><i style={{ backgroundColor: color }} /> Current</span>
      </div>
      <svg className="telemetry-chart" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={ariaLabel}>
        {[0, 1, 2, 3].map((step) => {
          const value = yMin + (spread * (1 + step * 0.25));
          const gridY = padding.top + (plotHeight * step) / 3;
          return (
            <g key={step}>
              <line x1={padding.left} x2={width - padding.right} y1={gridY} y2={gridY} className="chart-gridline" />
              <text x={padding.left - 8} y={gridY + 4} textAnchor="end" className="chart-label">
                {(yMax - (step / 3) * (yMax - yMin)).toFixed(0)}{unit}
              </text>
              <title>{value.toFixed(1)}</title>
            </g>
          );
        })}
        {showBand && (
          <rect
            x={padding.left}
            y={y(Number(safeRange.max_temp))}
            width={plotWidth}
            height={Math.max(0, y(Number(safeRange.min_temp)) - y(Number(safeRange.max_temp)))}
            className="safe-band"
          />
        )}
        {showBand && (
          <>
            <line x1={padding.left} x2={width - padding.right} y1={y(Number(safeRange.max_temp))} y2={y(Number(safeRange.max_temp))} className="safe-edge" />
            <line x1={padding.left} x2={width - padding.right} y1={y(Number(safeRange.min_temp))} y2={y(Number(safeRange.min_temp))} className="safe-edge" />
          </>
        )}
        {values.length > 1 && <polyline points={points} fill="none" stroke={color} strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />}
        {values.length === 1 && <circle cx={x(0)} cy={y(values[0])} r="5" fill={color} />}
        {!values.length && <text x={width / 2} y={height / 2} textAnchor="middle" className="chart-empty">Waiting for telemetry…</text>}
        <text x={padding.left} y={height - 7} className="chart-label">OLDER</text>
        <text x={width - padding.right} y={height - 7} textAnchor="end" className="chart-label">NOW</text>
      </svg>
      {showBand && <p className="chart-footnote">Safe cargo band: {safeRange.min_temp}°C–{safeRange.max_temp}°C</p>}
    </article>
  );
}

export function TelemetryCharts({ readings, safeRange }) {
  return (
    <section className="chart-grid" aria-label="Telemetry charts">
      <RollingChart
        title="Temperature"
        readings={readings}
        field="temperature"
        unit="°"
        color="#ffad52"
        safeRange={safeRange}
        safeField
        ariaLabel="Rolling shipment temperature chart with cargo safe range"
      />
      <RollingChart
        title="Humidity"
        readings={readings}
        field="humidity"
        unit="%"
        color="#55c9ef"
        ariaLabel="Rolling shipment humidity chart"
      />
    </section>
  );
}
