import {
  Bar,
  BarChart,
  CartesianGrid,
  LabelList,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const HYBRID = "var(--hybrid)";
const BASELINE = "var(--baseline)";
const GRID = "var(--chart-grid)";
const TICK = "var(--chart-tick)";
const MUTED = "var(--muted)";

function ChartTip({ active, payload, label, suffix = "" }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="chart-tip">
      <div className="chart-tip-label">{label}</div>
      {payload.map((item) => (
        <div key={item.dataKey}>
          {item.name}: <strong>{Number(item.value).toFixed(1)}{suffix}</strong>
        </div>
      ))}
    </div>
  );
}

const axis = {
  tick: { fill: TICK, fontSize: 12, fontFamily: "IBM Plex Sans, Segoe UI, sans-serif" },
  axisLine: false,
  tickLine: false,
};

export function ComparisonCharts({ comparison }) {
  const baseline = comparison?.baseline || {};
  const hybrid = comparison?.hybrid || {};
  const headline = [
    { name: "Mean wait", unit: " min", baseline: baseline.mean_wait, hybrid: hybrid.mean_wait },
    { name: "Utilisation", unit: "%", baseline: (baseline.utilisation ?? 0) * 100, hybrid: (hybrid.utilisation ?? 0) * 100 },
    { name: "Throughput", unit: "", baseline: baseline.throughput, hybrid: hybrid.throughput },
  ];

  return (
    <div className="chart-row">
      {headline.map((metric) => (
        <div className="chart-card" key={metric.name}>
          <h3>{metric.name}</h3>
          <p className="chart-caption">Hybrid against the FCFS baseline</p>
          <ResponsiveContainer width="100%" height={196}>
            <BarChart data={[metric]} barGap={10} margin={{ top: 18, right: 8, left: 0, bottom: 0 }}>
              <CartesianGrid stroke={GRID} vertical={false} strokeDasharray="3 6" />
              <XAxis dataKey="name" {...axis} tick={false} height={8} />
              <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} width={36} />
              <Tooltip content={<ChartTip suffix={metric.unit} />} cursor={{ fill: "var(--chart-cursor)" }} />
              <Bar dataKey="baseline" name="FCFS" fill={BASELINE} radius={[4, 4, 0, 0]} maxBarSize={44}>
                <LabelList dataKey="baseline" position="top" fontSize={10} fill={MUTED} formatter={(value) => Number(value).toFixed(1)} />
              </Bar>
              <Bar dataKey="hybrid" name="Hybrid" fill={HYBRID} radius={[4, 4, 0, 0]} maxBarSize={44}>
                <LabelList dataKey="hybrid" position="top" fontSize={10} fill={HYBRID} formatter={(value) => Number(value).toFixed(1)} />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      ))}
    </div>
  );
}

export function TriageChart({ rows }) {
  if (!rows?.length) return null;
  const order = ["EMERGENCY", "URGENT", "ROUTINE"];
  const byClass = {};
  for (const row of rows) {
    const key = row.triage_level || "Unspecified";
    byClass[key] ??= { class: key };
    byClass[key][row.scenario] = row.mean_wait;
  }
  const data = order
    .filter((key) => byClass[key])
    .concat(Object.keys(byClass).filter((key) => !order.includes(key)))
    .map((key) => byClass[key]);

  return (
    <div className="chart-card chart-card-wide">
      <h3>Mean wait by triage class</h3>
      <ResponsiveContainer width="100%" height={236}>
        <BarChart data={data} barGap={6} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} strokeDasharray="3 6" />
          <XAxis dataKey="class" {...axis} />
          <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} width={36} />
          <Tooltip content={<ChartTip suffix=" min" />} cursor={{ fill: "var(--chart-cursor)" }} />
          <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, color: "var(--secondary)" }} />
          <Bar dataKey="baseline" name="FCFS" fill={BASELINE} radius={[4, 4, 0, 0]} maxBarSize={36} />
          <Bar dataKey="hybrid" name="Hybrid" fill={HYBRID} radius={[4, 4, 0, 0]} maxBarSize={36} />
        </BarChart>
      </ResponsiveContainer>
      <p className="chart-caption">Minutes. Unspecified class is typical for on-time booked patients in the hybrid model, who skip re-triage.</p>
    </div>
  );
}

export function HistogramChart({ rows }) {
  if (!rows?.length) return null;
  const dense = rows.length > 18;
  return (
    <div className="chart-card chart-card-full">
      <h3>Waiting-time distribution</h3>
      <ResponsiveContainer width="100%" height={280}>
        <BarChart data={rows} barGap={0} margin={{ top: 8, right: 12, left: 0, bottom: dense ? 18 : 4 }}>
          <CartesianGrid stroke={GRID} vertical={false} strokeDasharray="3 6" />
          <XAxis
            dataKey="label"
            tick={{ fill: TICK, fontSize: 10 }}
            interval={dense ? 1 : 0}
            angle={dense ? -35 : 0}
            textAnchor={dense ? "end" : "middle"}
            height={dense ? 48 : 28}
            axisLine={false}
            tickLine={false}
          />
          <YAxis tick={{ fill: MUTED, fontSize: 11 }} axisLine={false} tickLine={false} width={40} />
          <Tooltip content={<ChartTip suffix=" patients" />} cursor={{ fill: "var(--chart-cursor)" }} />
          <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12, color: "var(--secondary)" }} />
          <Bar dataKey="baseline" name="FCFS" fill={BASELINE} maxBarSize={28} />
          <Bar dataKey="hybrid" name="Hybrid" fill={HYBRID} maxBarSize={28} />
        </BarChart>
      </ResponsiveContainer>
      <p className="chart-caption">Patient counts in 5-minute wait bins. Hybrid typically piles more patients into the short-wait bins.</p>
    </div>
  );
}
