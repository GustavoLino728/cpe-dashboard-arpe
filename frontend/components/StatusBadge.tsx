import { StatusType, getStatusVisual } from "@/lib/api";

interface StatusBadgeProps {
  status: StatusType;
  label?: string | null;
}

export function StatusBadge({ status, label }: StatusBadgeProps) {
  const statusInfo = getStatusVisual(status, label);

  return (
    <span
      className={`inline-block text-[11px] font-semibold px-2.5 py-1 rounded-full whitespace-nowrap select-none ${statusInfo.corTailwind}`}
    >
      {statusInfo.label}
    </span>
  );
}
