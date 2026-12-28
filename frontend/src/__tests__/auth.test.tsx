import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { AuthProvider } from '../context/AuthContext';
import { ProtectedRoute } from '../components/auth/ProtectedRoute';
import { LoginPage } from '../pages/LoginPage';
import { RegisterPage } from '../pages/RegisterPage';

// Tell React 19 this test environment supports act()
(globalThis as unknown as { IS_REACT_ACT_ENVIRONMENT: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(async () => {
  await act(async () => {
    root.unmount();
  });
  container.remove();
});

async function renderWithAuth(initialEntry: string) {
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[initialEntry]}>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route
              path="/"
              element={
                <ProtectedRoute>
                  <div>Protected Dashboard</div>
                </ProtectedRoute>
              }
            />
            <Route
              path="/knowledge"
              element={
                <ProtectedRoute>
                  <div>Protected Knowledge</div>
                </ProtectedRoute>
              }
            />
          </Routes>
        </AuthProvider>
      </MemoryRouter>,
    );
  });
  // Allow async bootstrap effect to settle
  await act(async () => {
    await Promise.resolve();
  });
}

describe('Phase 14 Frontend Auth Routing', () => {
  it('redirects unauthenticated users from root to login', async () => {
    await renderWithAuth('/');
    expect(container.textContent).toContain('Sign in to your workspace');
    expect(container.textContent).not.toContain('Protected Dashboard');
  });

  it('blocks direct URL access to protected workspace routes', async () => {
    await renderWithAuth('/knowledge');
    expect(container.textContent).toContain('Sign in to your workspace');
    expect(container.textContent).not.toContain('Protected Knowledge');
  });

  it('allows unauthenticated users to access registration page', async () => {
    await renderWithAuth('/register');
    expect(container.textContent).toContain('Create your account');
    expect(container.querySelector('#register-name')).not.toBeNull();
    expect(container.querySelector('#register-confirm-password')).not.toBeNull();
  });

  it('restores authenticated session and renders protected dashboard', async () => {
    localStorage.setItem('rk_grid_access_token', 'valid-token');
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          id: 'usr_1',
          email: 'alice@example.com',
          full_name: 'Alice Mercer',
          is_active: true,
          is_verified: true,
          default_workspace_id: 'ws_1',
          workspace_id: 'ws_1',
          role: 'owner',
          workspaces: [
            { workspace_id: 'ws_1', workspace_name: 'Alice Ops', role: 'owner', is_default: true },
          ],
          last_login_at: null,
          created_at: new Date().toISOString(),
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      ),
    );

    await renderWithAuth('/');
    expect(container.textContent).toContain('Protected Dashboard');
  });
});
