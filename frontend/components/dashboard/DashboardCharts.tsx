import React from "react";
import { DonutChart } from "@/components/DonutChart";
import {
  ACTIVITY_STATUS_FILTER_BY_LABEL,
  buildActivitiesHref,
} from "@/lib/activity-filters";
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip as ChartTooltip,
  Legend as ChartLegend,
  ResponsiveContainer,
} from "recharts";

interface ChartItem {
  name: string;
  value: number;
  color: string;
}

interface BarSeriesItem {
  label: string;
  color: string;
}

const DEFAULT_BAR_SERIES: BarSeriesItem[] = [
  { label: "Concluído", color: "#10B981" },
  { label: "Em andamento", color: "#F59E0B" },
  { label: "A Iniciar", color: "#6B7280" },
  { label: "Atrasado", color: "#EF4444" },
];

interface DashboardChartsProps {
  mounted: boolean;
  loading: boolean;
  hasActivities: boolean;
  donutCoordData: ChartItem[];
  donutStatusData: ChartItem[];
  donutRespData: ChartItem[];
  barChartData: Array<Record<string, string | number>>;
  barStatusSeries?: BarSeriesItem[];
  selectedCoord?: string;
  selectedProject?: string;
  includeCoordFilter?: boolean;
}

export function DashboardCharts({
  mounted,
  loading,
  hasActivities,
  donutCoordData,
  donutStatusData,
  donutRespData,
  barChartData,
  barStatusSeries = DEFAULT_BAR_SERIES,
  selectedCoord = "todas",
  selectedProject = "todos",
  includeCoordFilter = false,
}: DashboardChartsProps) {
  const activityFilterContext = {
    selectedCoord,
    selectedProject,
    includeCoordFilter,
  };

  const linkedCoordData = donutCoordData.map((item) => ({
    ...item,
    href: buildActivitiesHref({ coordenadoria: item.name }, activityFilterContext),
  }));

  const linkedStatusData = donutStatusData.map((item) => ({
    ...item,
    href: buildActivitiesHref(
      { status: ACTIVITY_STATUS_FILTER_BY_LABEL[item.name] ?? item.name },
      activityFilterContext
    ),
  }));

  const linkedRespData = donutRespData.map((item) => ({
    ...item,
    href: buildActivitiesHref({ responsavel: item.name }, activityFilterContext),
  }));

  return (
    <div className="flex flex-col gap-6">
      <section className="grid grid-cols-3 gap-5 max-xl:grid-cols-1">
        {loading ? (
          <>
            <div className="bg-panel border border-line/30 rounded-custom p-6 h-[260px] animate-pulse" />
            <div className="bg-panel border border-line/30 rounded-custom p-6 h-[260px] animate-pulse" />
            <div className="bg-panel border border-line/30 rounded-custom p-6 h-[260px] animate-pulse" />
          </>
        ) : hasActivities ? (
          <>
            <DonutChart
              data={linkedCoordData}
              title="Atividades por responsável"
            />
            <DonutChart
              data={linkedStatusData}
              title="Distribuição por status"
            />
            <DonutChart
              data={linkedRespData}
              title="Atividades por setor (top 5)"
            />
          </>
        ) : null}
      </section>

      <section className="bg-panel border border-line/30 rounded-custom p-6 transition-all duration-200">
        <h2 className="font-display font-semibold text-[13.5px] text-ink mb-4">
          Atividades por mês e status
        </h2>
        <div className="w-full min-h-[230px] flex items-center justify-center">
          {mounted && !loading ? (
            <ResponsiveContainer width="100%" height={230}>
              <BarChart
                data={barChartData}
                margin={{ top: 10, right: 10, left: -25, bottom: 0 }}
                barSize={34}
              >
                <CartesianGrid
                  strokeDasharray="3 3"
                  vertical={false}
                  stroke="var(--line)"
                />
                <XAxis
                  dataKey="name"
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "var(--ink-soft)", fontSize: 11 }}
                />
                <YAxis
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: "var(--ink-soft)", fontSize: 11 }}
                  allowDecimals={false}
                />
                <ChartTooltip
                  contentStyle={{
                    backgroundColor: "var(--panel)",
                    borderColor: "var(--line)",
                    borderRadius: 8,
                    fontSize: 12,
                  }}
                  labelStyle={{ color: "var(--ink)", fontWeight: 600 }}
                  itemStyle={{ color: "var(--ink)" }}
                />
                <ChartLegend
                  verticalAlign="bottom"
                  height={36}
                  iconType="circle"
                  iconSize={8}
                  wrapperStyle={{ fontSize: 11, color: "var(--ink-soft)" }}
                />
                {barStatusSeries.map((series, idx) => {
                  const isFirst = idx === 0;
                  const isLast = idx === barStatusSeries.length - 1;
                  const radius: [number, number, number, number] = isFirst
                    ? isLast
                      ? [4, 4, 4, 4]
                      : [0, 0, 4, 4]
                    : isLast
                      ? [4, 4, 0, 0]
                      : [0, 0, 0, 0];
                  return (
                    <Bar
                      key={series.label}
                      dataKey={series.label}
                      stackId="statusStack"
                      fill={series.color}
                      radius={radius}
                    />
                  );
                })}
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="w-full h-[230px] bg-line/10 rounded-lg animate-pulse flex items-center justify-center text-[11px] text-ink-soft">
              Carregando gráfico...
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
