import { expect, test } from '@playwright/test'

test('public authentication routes render without browser errors', async ({ page }) => {
  const consoleErrors = []
  page.on('console', (message) => {
    if (
      message.type() === 'error'
      && !message.text().includes('status of 401 (Unauthorized)')
    ) {
      consoleErrors.push(message.text())
    }
  })
  page.on('pageerror', (error) => consoleErrors.push(error.message))

  await page.goto('/login')
  await expect(page.getByRole('heading', { name: 'Welcome back' })).toBeVisible()
  await page.goto('/signup')
  await expect(page.getByRole('heading', { name: 'Create your account' })).toBeVisible()
  expect(consoleErrors).toEqual([])
})

