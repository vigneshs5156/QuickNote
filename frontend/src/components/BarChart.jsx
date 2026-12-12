import { useLayoutEffect, useRef, useState } from 'react';

const MARGIN = { top: 12, right: 8, bottom: 28, left: 52 };

function niceStep(raw) {
  const power = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / power;
  return (fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 5 ? 5 : 10) * power;
}

/** Evenly spaced round tick values covering [min, max], always including 0. */
function ticksFor(min, max, target = 4) {
  if (min === max) max = min + 1;
  const step = Math.max(1, niceStep((max - min) / target));
  const ticks = [];
  for (let value = Math.floor(min / step) * step; value <= Math.ceil(max / step) * step + step / 2; value += step) {
    ticks.push(Math.round(value * 1e6) / 1e6);
  }
  return ticks;
}

/** Bar path with 4px rounded corners on the data end only; the baseline end stays square. */
function barPath(x, width, base, end) {
  const radius = Math.min(4, width / 2, Math.abs(end - base));
  if (end <= base) {
    return `M${x},${base}V${end + radius}Q${x},${end} ${x + radius},${end}H${x + width - radius}Q${x + width},${end} ${x + width},${end + radius}V${base}Z`;
  }
  return `M${x},${base}V${end - radius}Q${x},${end} ${x + radius},${end}H${x + width - radius}Q${x + width},${end} ${x + width},${end - radius}V${base}Z`;
}

/**
 * Single-series bar chart with a recessive grid and a per-bar hover tooltip.
 * One series, so no legend: the card title names it.
 */
export default function BarChart({ data, getValue, getLabel, formatAxis, renderTooltip, ariaLabel, height = 232 }) {
  const wrapperRef = useRef(null);
  const [width, setWidth] = useState(640);
  const [active, setActive] = useState(null);

  useLayoutEffect(() => {
    const element = wrapperRef.current;
    setWidth(element.clientWidth);
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const innerWidth = Math.max(0, width - MARGIN.left - MARGIN.right);
  const innerHeight = height - MARGIN.top - MARGIN.bottom;
  const values = data.map(getValue);
  const ticks = ticksFor(Math.min(0, ...values), Math.max(0, ...values));
  const top = ticks[ticks.length - 1];
  const bottom = ticks[0];
  const y = (value) => MARGIN.top + (innerHeight * (top - value)) / (top - bottom);
  const band = innerWidth / Math.max(1, data.length);
  const barWidth = Math.max(2, Math.min(36, band - 2, band * 0.72));
  const labelEvery = Math.max(1, Math.ceil(data.length / Math.max(1, Math.floor(innerWidth / 52))));
  const isEmpty = values.every((value) => value === 0);

  const activeX = active === null ? 0 : MARGIN.left + band * active + band / 2;

  return (
    <div className="bar-chart" ref={wrapperRef} onMouseLeave={() => setActive(null)}>
      <svg width={width} height={height} role="img" aria-label={ariaLabel}>
        {ticks.map((tick) => (
          <g key={tick}>
            <line x1={MARGIN.left} x2={width - MARGIN.right} y1={y(tick)} y2={y(tick)}
              className={tick === 0 ? 'chart-baseline' : 'chart-grid'} />
            <text x={MARGIN.left - 8} y={y(tick)} className="chart-axis-label" textAnchor="end" dominantBaseline="middle">
              {formatAxis(tick)}
            </text>
          </g>
        ))}
        {data.map((point, index) => {
          const x = MARGIN.left + band * index;
          const value = values[index];
          return (
            <g key={index}>
              {value !== 0 && (
                <path d={barPath(x + (band - barWidth) / 2, barWidth, y(0), y(value))}
                  className={active === index ? 'chart-bar is-active' : 'chart-bar'} />
              )}
              {index % labelEvery === 0 && (
                <text x={x + band / 2} y={height - 8} className="chart-axis-label" textAnchor="middle">{getLabel(point)}</text>
              )}
              {/* Hit target spans the whole column so thin bars are easy to hover. */}
              <rect x={x} y={MARGIN.top} width={band} height={innerHeight} fill="transparent"
                onMouseEnter={() => setActive(index)} onClick={() => setActive(index)} />
            </g>
          );
        })}
      </svg>
      {isEmpty && <p className="chart-empty">No sales in this period</p>}
      {active !== null && !isEmpty && (
        <div className="chart-tooltip" role="status"
          style={{ left: Math.min(Math.max(activeX, 90), width - 90), top: Math.max(0, y(Math.max(0, values[active])) - 8) }}>
          {renderTooltip(data[active])}
        </div>
      )}
    </div>
  );
}
