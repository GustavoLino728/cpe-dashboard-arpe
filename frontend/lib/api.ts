import {
  ApiProject,
  ApiProjectSimple,
  ApiProjectSummary,
  ApiPhaseStatus,
  ApiSectorLoad,
  ApiSectorStatus,
  ApiCriticalActivity,
  ApiTimelineEvent,
  ApiSyncStatus,
  ActivityKpis,
  Atividade,
  PaginatedActivitiesQuery,
  PaginatedAtividades,
  ApiUser,
  ApiUserCreate,
  ApiUserUpdate,
  ApiCoordenadoria,
  ApiCoordenadoriaCreate,
  ApiCoordenadoriaUpdate,
  ApiActivity,
  ApiNotification,
  ApiUnreadCount,
  ContractLink,
  ContractLinkUpsert,
} from "./api-types";
import { mapApiToAtividade } from "./api-utils";

export * from "./api-types";
export * from "./api-utils";

import { getAccessToken, refreshAccessToken } from "@/lib/auth";

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";

export class ApiError extends Error {
  constructor(
    message: string,
    public statusCode: number,
    public retryAfterSeconds?: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path}`;

  // Montar headers com token de autenticação (se disponível)
  const token = getAccessToken();
  const authHeaders: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};

  try {
    const res = await fetch(url, {
      ...init,
      headers: {
        ...authHeaders,
        ...(init?.headers ?? {}),
      },
    });

    if (!res.ok) {
      let detail = res.statusText;
      try {
        const body = await res.json();
        detail = body.detail ?? detail;
      } catch {}

      // Verificar se já tentamos reenviar essa requisição para evitar loops
      let isRetry = false;
      if (init?.headers) {
        if (init.headers instanceof Headers) {
          isRetry = init.headers.has("X-Retry-Auth");
        } else if (Array.isArray(init.headers)) {
          isRetry = init.headers.some(([key]) => key.toLowerCase() === "x-retry-auth");
        } else {
          isRetry = !!(init.headers as Record<string, string>)["X-Retry-Auth"];
        }
      }

      if (res.status === 401 && !isRetry) {
        try {
          console.log(`[apiFetch] Token expirado ao acessar ${path}. Tentando renovar...`);
          const newToken = await refreshAccessToken();
          if (newToken) {
            // Clona e atualiza os headers com o novo token
            let headersObj: Record<string, string> = {};
            if (init?.headers) {
              if (init.headers instanceof Headers) {
                init.headers.forEach((value, key) => {
                  headersObj[key] = value;
                });
              } else if (Array.isArray(init.headers)) {
                init.headers.forEach(([key, value]) => {
                  headersObj[key] = value;
                });
              } else {
                headersObj = { ...init.headers } as Record<string, string>;
              }
            }
            
            headersObj["Authorization"] = `Bearer ${newToken}`;
            headersObj["X-Retry-Auth"] = "true";

            return await apiFetch<T>(path, {
              ...init,
              headers: headersObj,
            });
          }
        } catch (refreshErr) {
          console.error("[apiFetch] Erro ao tentar renovar o token:", refreshErr);
        }

        // Se falhou ao renovar
        if (typeof window !== "undefined") {
          window.dispatchEvent(new Event("api-unauthorized"));
        }
      } else if (res.status === 401) {
        // Se já era um retry e deu 401 de novo
        if (typeof window !== "undefined") {
          window.dispatchEvent(new Event("api-unauthorized"));
        }
      }

      const retryHeader = res.headers.get("Retry-After");
      const retryAfterSeconds = retryHeader ? Number.parseInt(retryHeader, 10) : undefined;
      throw new ApiError(
        detail,
        res.status,
        Number.isFinite(retryAfterSeconds) ? retryAfterSeconds : undefined
      );
    }

    if (res.status === 204) return undefined as unknown as T;

    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof ApiError) {
      throw err;
    }
    throw new ApiError("Não foi possível conectar ao servidor de API.", 503);
  }
}

export async function fetchAtividades(): Promise<Atividade[]> {
  const projects = await apiFetch<ApiProject[]>("/api/v1/projects");
  return projects.flatMap((proj) =>
    proj.activities.map((act) => ({
      ...mapApiToAtividade(act),
      projeto: proj.name,
    }))
  );
}

function appendMultiFilterParam(
  params: URLSearchParams,
  key: string,
  raw?: string | string[]
): void {
  if (!raw) return;
  const list = Array.isArray(raw) ? raw : [raw];
  const seen = new Set<string>();
  for (const item of list) {
    const cleaned = item.trim();
    if (!cleaned) continue;
    const lower = cleaned.toLowerCase();
    if (lower === "todos" || lower === "todas") continue;
    if (!seen.has(lower)) {
      seen.add(lower);
      params.append(key, cleaned);
    }
  }
}

function buildActivitiesFilterParams(
  query: PaginatedActivitiesQuery = {}
): URLSearchParams {
  const {
    search = "",
    mrae = "",
    instrumento,
    mes_inicial = "",
    ano_inicial = "",
    mes_final = "",
    ano_final = "",
    periodo_ref,
    executor,
    coordenadoria,
    responsavel = "",
    project,
    status,
    natureza,
    prazo = "",
    sort_by = "",
    sort_dir = "",
    activityId = "",
  } = query;

  const params = new URLSearchParams();
  if (activityId) params.append("activity_id", activityId);
  if (search) params.append("search", search);
  if (mrae && mrae !== "todos") params.append("mrae", mrae);
  appendMultiFilterParam(params, "instrumento", instrumento);
  if (ano_inicial) {
    params.append("ano_inicial", ano_inicial);
    if (mes_inicial) params.append("mes_inicial", mes_inicial);
  } else if (
    mes_inicial &&
    (mes_inicial.includes("-") || mes_inicial.includes("/"))
  ) {
    params.append("mes_inicial", mes_inicial);
  }
  if (ano_final) {
    params.append("ano_final", ano_final);
    if (mes_final) params.append("mes_final", mes_final);
  } else if (
    mes_final &&
    (mes_final.includes("-") || mes_final.includes("/"))
  ) {
    params.append("mes_final", mes_final);
  }
  if (periodo_ref && periodo_ref !== "ambos") {
    params.append("periodo_ref", periodo_ref);
  }
  const hasExecutor =
    Array.isArray(executor)
      ? executor.length > 0
      : Boolean(executor && executor !== "todos" && executor !== "todas");
  if (hasExecutor) {
    appendMultiFilterParam(params, "executor", executor);
  } else {
    appendMultiFilterParam(params, "coordenadoria", coordenadoria);
  }
  if (responsavel) params.append("responsavel", responsavel);
  appendMultiFilterParam(params, "project", project);
  appendMultiFilterParam(params, "status_filter", status);
  appendMultiFilterParam(params, "natureza", natureza);
  if (prazo && prazo !== "todos") params.append("prazo", prazo);
  if (sort_by) {
    params.append("sort_by", sort_by);
    if (sort_dir === "asc" || sort_dir === "desc") {
      params.append("sort_dir", sort_dir);
    }
  }
  return params;
}

export async function fetchPaginatedAtividades(
  query: PaginatedActivitiesQuery = {}
): Promise<PaginatedAtividades> {
  const { page = 1, limit = 15 } = query;
  const params = buildActivitiesFilterParams(query);
  params.set("page", page.toString());
  params.set("limit", limit.toString());

  const res = await apiFetch<{
    total: number;
    page: number;
    limit: number;
    activities: ApiActivity[];
    kpis?: ActivityKpis;
    coordenadorias: string[];
    projetos: string[];
    mraes?: string[];
    instrumentos?: string[];
    executores?: string[];
    statuses?: string[];
    naturezas?: string[];
  }>(`/api/v1/projects/activities/paginated?${params.toString()}`);

  const fallbackKpis: ActivityKpis = {
    total: res.total,
    concluidas: 0,
    atrasadas: 0,
    em_andamento: 0,
    a_iniciar: 0,
  };

  return {
    total: res.total,
    page: res.page,
    limit: res.limit,
    activities: res.activities.map((act) => ({
      ...mapApiToAtividade(act),
      projeto: act.project_name ?? "—",
    })),
    kpis: res.kpis ?? fallbackKpis,
    coordenadorias: res.coordenadorias,
    projetos: res.projetos,
    mraes: res.mraes ?? [],
    instrumentos: res.instrumentos ?? [],
    executores: res.executores ?? res.coordenadorias ?? [],
    statuses: res.statuses ?? [],
    naturezas: res.naturezas ?? [],
  };
}

function extractDownloadFilename(contentDisposition: string | null): string {
  if (contentDisposition) {
    const utf8Match = contentDisposition.match(/filename\*=UTF-8''([^;\s]+)/i);
    if (utf8Match?.[1]) {
      return decodeURIComponent(utf8Match[1]);
    }
    const basicMatch = contentDisposition.match(/filename="?([^";]+)"?/i);
    if (basicMatch?.[1]) {
      return basicMatch[1].trim();
    }
  }
  const todayIso = new Date().toISOString().slice(0, 10);
  return `atividades_arpe_${todayIso}.xlsx`;
}

export async function exportFilteredAtividadesExcel(
  query: PaginatedActivitiesQuery = {},
  isRetry = false
): Promise<void> {
  const params = buildActivitiesFilterParams(query);
  const qs = params.toString();
  const path = qs
    ? `/api/v1/projects/activities/export?${qs}`
    : "/api/v1/projects/activities/export";
  const url = `${API_BASE}${path}`;

  const token = getAccessToken();
  const headers: Record<string, string> = token
    ? { Authorization: `Bearer ${token}` }
    : {};

  let res: Response;
  try {
    res = await fetch(url, { method: "GET", headers });
  } catch {
    throw new ApiError("Não foi possível conectar ao servidor de API.", 503);
  }

  if (res.status === 401 && !isRetry) {
    try {
      const newToken = await refreshAccessToken();
      if (newToken) {
        return await exportFilteredAtividadesExcel(query, true);
      }
    } catch {}
    if (typeof window !== "undefined") {
      window.dispatchEvent(new Event("api-unauthorized"));
    }
  }

  if (!res.ok) {
    let detail = res.statusText || "Erro ao exportar arquivo Excel.";
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = body.detail;
      }
    } catch {}
    throw new ApiError(detail, res.status);
  }

  const blob = await res.blob();
  const filename = extractDownloadFilename(
    res.headers.get("Content-Disposition")
  );
  const objectUrl = window.URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  window.URL.revokeObjectURL(objectUrl);
}

export async function fetchSyncStatus(): Promise<ApiSyncStatus> {
  return apiFetch<ApiSyncStatus>("/api/v1/projects/sync/status");
}

export async function fetchProjects(): Promise<ApiProject[]> {
  return apiFetch<ApiProject[]>("/api/v1/projects");
}

export async function fetchProjectsSimple(): Promise<ApiProjectSimple[]> {
  return apiFetch<ApiProjectSimple[]>("/api/v1/projects/list");
}

export async function uploadPlanilha(file: File): Promise<ApiProject[]> {
  const formData = new FormData();
  formData.append("file", file);

  return apiFetch<ApiProject[]>("/api/v1/projects/upload", {
    method: "POST",
    body: formData,
  });
}

export async function syncGoogleSheets(): Promise<ApiProject[]> {
  return apiFetch<ApiProject[]>("/api/v1/projects/sync", {
    method: "POST",
  });
}

export async function deleteProject(projectId: string): Promise<void> {
  await apiFetch<void>(`/api/v1/projects/${projectId}`, {
    method: "DELETE",
  });
}

export async function fetchDashboardSummary(
  project: string
): Promise<ApiProjectSummary> {
  return apiFetch<ApiProjectSummary>(
    `/api/dashboard/projetos/${encodeURIComponent(project)}/resumo`
  );
}

export async function fetchDashboardPhases(
  project: string
): Promise<ApiPhaseStatus[]> {
  return apiFetch<ApiPhaseStatus[]>(
    `/api/dashboard/projetos/${encodeURIComponent(project)}/fases`
  );
}

export async function fetchDashboardSectors(
  project: string
): Promise<ApiSectorLoad[]> {
  return apiFetch<ApiSectorLoad[]>(
    `/api/dashboard/projetos/${encodeURIComponent(project)}/setores`
  );
}

export async function fetchDashboardSectorsStatus(
  project: string
): Promise<ApiSectorStatus[]> {
  return apiFetch<ApiSectorStatus[]>(
    `/api/dashboard/projetos/${encodeURIComponent(project)}/setores-status`
  );
}

export async function fetchDashboardCritical(
  project: string,
  dias = 7
): Promise<ApiCriticalActivity[]> {
  return apiFetch<ApiCriticalActivity[]>(
    `/api/dashboard/projetos/${encodeURIComponent(project)}/atividades-criticas?dias=${dias}`
  );
}

export async function fetchDashboardTimeline(
  project: string
): Promise<ApiTimelineEvent[]> {
  return apiFetch<ApiTimelineEvent[]>(
    `/api/dashboard/projetos/${encodeURIComponent(project)}/timeline`
  );
}

export async function fetchUsers(): Promise<ApiUser[]> {
  return apiFetch<ApiUser[]>("/api/v1/users");
}

export async function createUser(data: ApiUserCreate): Promise<ApiUser> {
  return apiFetch<ApiUser>("/api/v1/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function updateUser(
  userId: string,
  data: ApiUserUpdate
): Promise<ApiUser> {
  return apiFetch<ApiUser>(`/api/v1/users/${userId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function deleteUser(userId: string): Promise<void> {
  await apiFetch<void>(`/api/v1/users/${userId}`, {
    method: "DELETE",
  });
}

export async function fetchCoordenadorias(): Promise<ApiCoordenadoria[]> {
  return apiFetch<ApiCoordenadoria[]>("/api/v1/coordenadorias");
}

export async function createCoordenadoria(
  data: ApiCoordenadoriaCreate
): Promise<ApiCoordenadoria> {
  return apiFetch<ApiCoordenadoria>("/api/v1/coordenadorias", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function updateCoordenadoria(
  id: string,
  data: ApiCoordenadoriaUpdate
): Promise<ApiCoordenadoria> {
  return apiFetch<ApiCoordenadoria>(`/api/v1/coordenadorias/${id}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function deleteCoordenadoria(id: string): Promise<void> {
  await apiFetch<void>(`/api/v1/coordenadorias/${id}`, {
    method: "DELETE",
  });
}

export async function fetchNotifications(
  onlyUnread = false
): Promise<ApiNotification[]> {
  return apiFetch<ApiNotification[]>(
    `/api/v1/notifications?only_unread=${onlyUnread}`
  );
}

export async function fetchUnreadCount(): Promise<ApiUnreadCount> {
  return apiFetch<ApiUnreadCount>("/api/v1/notifications/unread-count");
}

export async function fetchContractLinks(): Promise<ContractLink[]> {
  return apiFetch<ContractLink[]>("/api/v1/contract-links");
}

export async function saveContractLink(data: ContractLinkUpsert): Promise<ContractLink> {
  return apiFetch<ContractLink>("/api/v1/contract-links", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(data),
  });
}

export async function markNotificationAsRead(
  notificationId: string
): Promise<ApiNotification> {
  return apiFetch<ApiNotification>(
    `/api/v1/notifications/${notificationId}/read`,
    {
      method: "PATCH",
    }
  );
}

export async function markAllNotificationsAsRead(): Promise<void> {
  await apiFetch<void>("/api/v1/notifications/read-all", {
    method: "PATCH",
  });
}
