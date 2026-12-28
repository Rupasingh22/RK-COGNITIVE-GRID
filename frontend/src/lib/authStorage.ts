const ACCESS_TOKEN_KEY = 'rk_grid_access_token';
const REFRESH_TOKEN_KEY = 'rk_grid_refresh_token';
const WORKSPACE_ID_KEY = 'rk_grid_workspace_id';

export function getAccessToken(): string | null {
  try {
    return localStorage.getItem(ACCESS_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getRefreshToken(): string | null {
  try {
    return localStorage.getItem(REFRESH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function getActiveWorkspaceId(): string | null {
  try {
    return localStorage.getItem(WORKSPACE_ID_KEY);
  } catch {
    return null;
  }
}

export function setAuthTokens(accessToken: string, refreshToken: string, workspaceId?: string | null): void {
  try {
    localStorage.setItem(ACCESS_TOKEN_KEY, accessToken);
    localStorage.setItem(REFRESH_TOKEN_KEY, refreshToken);
    if (workspaceId) {
      localStorage.setItem(WORKSPACE_ID_KEY, workspaceId);
    }
  } catch {
    // Ignore storage quota errors in restricted browsing modes
  }
}

export function setActiveWorkspaceId(workspaceId: string): void {
  try {
    localStorage.setItem(WORKSPACE_ID_KEY, workspaceId);
  } catch {
    // ignore
  }
}

export function clearAuthTokens(): void {
  try {
    localStorage.removeItem(ACCESS_TOKEN_KEY);
    localStorage.removeItem(REFRESH_TOKEN_KEY);
    localStorage.removeItem(WORKSPACE_ID_KEY);
  } catch {
    // ignore
  }
}
