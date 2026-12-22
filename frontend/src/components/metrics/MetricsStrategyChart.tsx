import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export interface ChartBarDatum {
  label: string;
  value: number;
  displayValue: string;
  sampleNote?: string;
}

interface MetricsStrategyChartProps {
  title: string;
  subtitle?: string;
  icon: React.ReactNode;
  data: ChartBarDatum[];
  unitSuffix?: string;
  emptyMessage?: string;
  headerRight?: React.ReactNode;
}

// Palette lavanda → viola profondo identica al Mockup 3 (03_dashboard_metriche.webp)
const BAR_COLORS = ["#DDD4FE", "#C0AEFC", "#9B7DF7", "#6D4BE8"];

export const MetricsStrategyChart: React.FC<MetricsStrategyChartProps> = ({
  title,
  subtitle,
  icon,
  data,
  unitSuffix = "",
  emptyMessage = "Nessuna run registrata nel filtro corrente.",
  headerRight,
}) => {
  const hasValues = data.some((d) => d.value > 0);

  return (
    <section className="rounded-2xl border border-[#EAE5FA] bg-white p-5 shadow-card">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="text-[#6D4BE8]">{icon}</div>
          <div>
            <h2 className="text-[16px] font-bold text-[#171630]">{title}</h2>
            {subtitle && <p className="text-[12px] text-[#7A759C]">{subtitle}</p>}
          </div>
        </div>
        {headerRight}
      </div>

      <div className="mt-4 h-[230px] w-full">
        {!hasValues ? (
          <div className="flex h-full flex-col items-center justify-center rounded-2xl border border-dashed border-[#E4DFF8] bg-[#FAF9FF] p-6 text-center">
            <p className="text-[13.5px] font-medium text-[#5E597E]">{emptyMessage}</p>
          </div>
        ) : (
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 24, right: 12, left: 0, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#EFEBFB" />
              <XAxis
                dataKey="label"
                axisLine={{ stroke: "#E6E1F8" }}
                tickLine={false}
                tick={{ fill: "#3B375C", fontSize: 12.5, fontWeight: 500 }}
              />
              <YAxis
                axisLine={false}
                tickLine={false}
                tick={{ fill: "#7C779E", fontSize: 11.5 }}
                tickFormatter={(v) => `${v}${unitSuffix}`}
                width={48}
              />
              <Tooltip
                cursor={{ fill: "#F5F2FF" }}
                contentStyle={{
                  borderRadius: "12px",
                  border: "1px solid #E3DCFA",
                  boxShadow: "0 6px 20px rgba(72,48,168,0.1)",
                  fontSize: "12.5px",
                }}
                formatter={(_value: unknown, _name: unknown, props: { payload?: ChartBarDatum }) => [
                  props?.payload?.displayValue || "",
                  props?.payload?.sampleNote || title,
                ]}
              />
              <Bar dataKey="value" radius={[10, 10, 0, 0]} maxBarSize={68} isAnimationActive={false}>
                {data.map((_, index) => (
                  <Cell key={`bar_${index}`} fill={BAR_COLORS[index % BAR_COLORS.length]} />
                ))}
                <LabelList
                  dataKey="displayValue"
                  position="top"
                  style={{ fill: "#1A1835", fontSize: 12, fontWeight: 700 }}
                />
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </div>
    </section>
  );
};
