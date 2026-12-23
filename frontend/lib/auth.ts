// ---------------------------------------------------------------------------
// lib/auth.ts — Camada de autenticação do frontend
// ---------------------------------------------------------------------------
// Gerencia tokens JWT (access + refresh), login, logout e estado de sessão.
// Usa localStorage como armazenamento (migrar para httpOnly cookies em prod).
// ---------------------------------------------------------------------------

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";

// ========================== TIPOS ==========================================

export interface AuthTokens {
  access_token: string;
  refresh_token?: string;
  token_type: string;
}

export interface AuthUser {
  id: string | number;
  email: string;
  name: string;
  is_active: boolean;
  role: string;
}

export interface LoginCredentials {
  email: string;
  password: string;
}

// ========================== STORAGE ========================================

const STORAGE_KEYS = {
  ACCESS_TOKEN: "arpe-access-token",
  REFRESH_TOKEN: "arpe-refresh-token",
  USER: "arpe-user",
} as const;

// Alinhado ao ACCESS_TOKEN_EXPIRE_MINUTES=1440 (24h / 1 dia) no backend
export const SESSION_MAX_AGE_SECONDS = 24 * 3600;

export function getAccessToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const token = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
    if (token?.startsWith("mock-")) {
      clearAuth();
      return null;
    }
    return token;
  } catch {
    return null;
  }
}

export function getRefreshToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return localStorage.getItem(STORAGE_KEYS.REFRESH_TOKEN);
  } catch {
    return null;
  }
}

export function getStoredUser(): AuthUser | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = localStorage.getItem(STORAGE_KEYS.USER);
    return raw ? (JSON.parse(raw) as AuthUser) : null;
  } catch {
    return null;
  }
}

export function syncAccessTokenCookie(token: string): void {
  if (typeof window === "undefined" || !token) return;
  try {
    document.cookie = `arpe-access-token=${token}; path=/; SameSite=Lax; max-age=${SESSION_MAX_AGE_SECONDS}`;
  } catch {
    // silently ignore
  }
}

function saveTokens(tokens: AuthTokens): void {
  try {
    localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, tokens.access_token);
    if (tokens.refresh_token) {
      localStorage.setItem(STORAGE_KEYS.REFRESH_TOKEN, tokens.refresh_token);
    }

    // Salvar em cookie para o Next.js proxy/middleware (server-side)
    syncAccessTokenCookie(tokens.access_token);
  } catch {
    console.warn("[Auth] Não foi possível salvar tokens no localStorage.");
  }
}

function saveUser(user: AuthUser): void {
  try {
    localStorage.setItem(STORAGE_KEYS.USER, JSON.stringify(user));
  } catch {
    console.warn("[Auth] Não foi possível salvar usuário no localStorage.");
  }
}

function clearAuth(): void {
  try {
    localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
    localStorage.removeItem(STORAGE_KEYS.REFRESH_TOKEN);
    localStorage.removeItem(STORAGE_KEYS.USER);
    
    // Limpar cookie
    if (typeof window !== "undefined") {
      document.cookie = "arpe-access-token=; path=/; expires=Thu, 01 Jan 1970 00:00:01 GMT; SameSite=Lax";
    }
  } catch {
    // silently ignore
  }
}

// ========================== API CALLS ======================================

/** Erro de autenticação. */
export class AuthError extends Error {
  constructor(
    message: string,
    public statusCode: number = 401
  ) {
    super(message);
    this.name = "AuthError";
  }
}

/**
 * Realiza login com email e senha.
 * Envia como JSON para o endpoint /api/v1/auth/login.
 * Em caso de falha de conexão, usa mock para demonstração.
 */
export async function login(credentials: LoginCredentials): Promise<AuthUser> {
  const url = `${API_BASE}/api/v1/auth/login`;

  try {
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        email: credentials.email,
        password: credentials.password,
      }),
    });

    if (!res.ok) {
      let detail = "Credenciais inválidas";
      try {
        const body = await res.json();
        detail = body.detail ?? detail;
      } catch {
        // ignora parsing errors
      }
      throw new AuthError(detail, res.status);
    }

    const tokens: AuthTokens = await res.json();
    saveTokens(tokens);

    // Buscar dados do usuário autenticado
    const user = await fetchCurrentUser(tokens.access_token);
    saveUser(user);
    return user;
  } catch (err) {
    if (err instanceof AuthError) throw err;

    console.error("[Auth] Falha de conexão com o servidor de autenticação.", err);
    throw new AuthError(
      "Não foi possível conectar ao servidor de autenticação. Tente novamente em instantes.",
      503
    );
  }
}

/**
 * Busca os dados do usuário autenticado via /api/v1/auth/me.
 */
async function fetchCurrentUser(accessToken: string): Promise<AuthUser> {
  const url = `${API_BASE}/api/v1/auth/me`;

  const res = await fetch(url, {
    headers: { Authorization: `Bearer ${accessToken}` },
  });

  if (!res.ok) {
    if (res.status === 401) {
      if (typeof window !== "undefined") {
        window.dispatchEvent(new Event("api-unauthorized"));
      }
    }
    throw new AuthError("Não foi possível obter dados do usuário", res.status);
  }

  return (await res.json()) as AuthUser;
}

/**
 * Tenta renovar o access token usando o refresh token.
 */
export async function refreshAccessToken(): Promise<string | null> {
  const refreshToken = getRefreshToken();
  if (!refreshToken) return null;

  try {
    const url = `${API_BASE}/api/v1/auth/refresh`;
    const res = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: refreshToken }),
    });

    if (!res.ok) {
      clearAuth();
      return null;
    }

    const data = await res.json();
    try {
      localStorage.setItem(STORAGE_KEYS.ACCESS_TOKEN, data.access_token);
      syncAccessTokenCookie(data.access_token);
    } catch {
      // silently ignore
    }
    return data.access_token;
  } catch {
    return null;
  }
}

/**
 * Faz logout — limpa todos os dados de sessão.
 */
export function logout(): void {
  clearAuth();
}

/**
 * Verifica se há um token de acesso salvo (check rápido, sem validação).
 */
export function isAuthenticated(): boolean {
  return !!getAccessToken();
}
