import { PERIODS, isoDate, periodRange } from '../../lib/format';

/** Today / Yesterday / 7 days / 30 days / This month / Custom, in one row above what it filters. */
export default function PeriodPicker({ period, range, onChange }) {
  const [start, end] = range;
  const today = isoDate(new Date());

  function setCustom(index, value) {
    if (!value) return;
    const next = [...range];
    next[index] = value;
    if (next[0] > next[1]) next[index === 0 ? 1 : 0] = value;
    onChange('custom', next);
  }

  return (
    <div className="admin-toolbar">
      <div className="segmented period-picker" role="group" aria-label="Period">
        {PERIODS.map((option) => (
          <button key={option.id} type="button" aria-pressed={period === option.id}
            onClick={() => onChange(option.id, option.id === 'custom' ? range : periodRange(option.id))}>
            {option.label}
          </button>
        ))}
      </div>
      {period === 'custom' && (
        <div className="date-range">
          <label><span>From</span><input type="date" value={start} max={today} onChange={(event) => setCustom(0, event.target.value)} /></label>
          <label><span>To</span><input type="date" value={end} max={today} onChange={(event) => setCustom(1, event.target.value)} /></label>
        </div>
      )}
    </div>
  );
}
