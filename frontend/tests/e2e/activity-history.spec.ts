import { expect, test } from '@playwright/test';

test('admin activity history shows operational and policy metadata and handles empty and forbidden responses', async ({ page }) => {
  test.skip(process.env.VITE_AUTH_MODE === 'production', 'Demo session check.');
  let activityCalls = 0;
  await page.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === '/api/v1/auth/demo-login') return route.fulfill({ json: { session_id: 'admin-session', actor: { actor_id: 'admin', display_name: 'Admin', role: 'merchant_admin', customer_id: null, permissions: [] } } });
    if (url.pathname === '/api/v1/workspace/activity') {
      expect(request.headers().authorization).toBe('Bearer admin-session');
      expect(url.searchParams.get('limit')).toBe('100');
      activityCalls++;
      if (activityCalls === 2) return route.fulfill({ json: { events: [] } });
      if (activityCalls === 3) return route.fulfill({ status: 403, json: { error: { message: 'Admin access required.' } } });
      return route.fulfill({ json: { events: [
        { event_id: 'op1', action: 'conversation_claimed', actor_id: 'agent', actor_role: 'support_agent', subject_type: 'conversation', subject_id: 'conv1', conversation_id: 'conv1', order_id: null, created_at: '2026-12-04T00:00:00Z' },
        { event_id: 'p1', action: 'publish', actor_id: 'admin', actor_role: 'merchant_admin', subject_type: 'policy_version', subject_id: 'returns@v1', conversation_id: null, order_id: null, created_at: '2026-12-03T00:00:00Z' },
      ] } });
    }
    return route.fulfill({ status: 404, json: { error: { message: 'Not found' } } });
  });
  await page.goto('/?surface=audit');
  await page.getByRole('button', { name: 'Start Demo Workspace session' }).click();
  const refresh = page.getByRole('button', { name: 'Refresh audit history' });
  await refresh.click();
  await expect(page.getByRole('row', { name: /conversation_claimed/ })).toContainText('agent (support_agent)');
  await expect(page.getByRole('row', { name: /publish/ })).toContainText('policy_version: returns@v1');
  await refresh.click();
  await expect(page.getByText('No activity events were returned.')).toBeVisible();
  await refresh.click();
  await expect(page.getByRole('alert')).toContainText('Admin access required.');
  await expect(page.getByText('No activity events were returned.')).toHaveCount(0);
});

test('production activity denial stays visible and expiry returns to sign in', async ({ page }) => {
  test.skip(process.env.VITE_AUTH_MODE !== 'production', 'Production session check.');
  const actor = { actor_id: 'admin', display_name: 'Admin', role: 'merchant_admin', customer_id: null, permissions: [] };
  await page.route('**/api/v1/auth/login', route => route.fulfill({ json: { actor, csrf_token: 'test-csrf' } }));
  await page.route('**/api/v1/me', route => route.fulfill({ json: actor }));
  let calls = 0;
  await page.route('**/api/v1/workspace/activity?*', route => {
    expect(route.request().headers().authorization).toBeUndefined();
    calls++;
    return route.fulfill(calls === 1
      ? { status: 403, json: { error: { code: 'forbidden', message: 'Admin access required.' } } }
      : { status: 401, json: { error: { code: 'session_expired', message: 'Session expired.' } } });
  });
  await page.goto('/?surface=audit');
  await page.getByLabel('Username').fill('admin');
  await page.getByLabel('Password').fill('password');
  await page.getByRole('button', { name: 'Sign in' }).click();
  const refresh = page.getByRole('button', { name: 'Refresh audit history' });
  await refresh.click();
  await expect(page.getByRole('alert')).toContainText('Admin access required.');
  await expect(refresh).toBeVisible();
  await refresh.click();
  await expect(page.getByRole('heading', { name: 'Welcome back.' })).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('session expired');
});
