import { expect, test } from '@playwright/test'

function attachSanitizedAuthDiagnostics(page, testInfo) {
  const diagnostics = []
  page.on('response', async (response) => {
    if (!response.url().includes('/api/v1/accounts/login/') || response.status() !== 403) return
    const requestHeaders = await response.request().allHeaders()
    diagnostics.push({
      status: response.status(),
      origin: requestHeaders.origin ?? null,
      hasCsrfHeader: Boolean(requestHeaders['x-csrftoken']),
      contentType: requestHeaders['content-type'] ?? null,
      responseBody: await response.text(),
    })
  })
  return async () => {
    if (diagnostics.length > 0) {
      await testInfo.attach('login-403-diagnostics.json', {
        body: JSON.stringify(diagnostics, null, 2),
        contentType: 'application/json',
      })
    }
  }
}

test('fresh browser registration can immediately log in', async ({ page }, testInfo) => {
  test.setTimeout(120_000)
  const flushDiagnostics = attachSanitizedAuthDiagnostics(page, testInfo)
  const email = `phase-11-10-${Date.now()}@example.com`

  await page.goto('/signup')
  await page.getByLabel('Name').fill('Phase Eleven Tester')
  await page.getByLabel('Email').fill(email)
  await page.getByRole('textbox', { name: 'Password', exact: true }).fill('phase-11-10-password-123')
  await page.getByRole('textbox', { name: 'Confirm password', exact: true }).fill('phase-11-10-password-123')
  await page.getByRole('button', { name: 'Sign Up' }).click()

  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Email').fill(email)
  await page.getByRole('textbox', { name: 'Password', exact: true }).fill('incorrect-password')
  await page.getByRole('button', { name: 'Login' }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByRole('textbox', { name: 'Password', exact: true }).fill('phase-11-10-password-123')
  await page.getByRole('button', { name: 'Login' }).click()

  await expect(page).toHaveURL(/\/dashboard$/)
  await expect(page.getByRole('heading', { name: /Welcome back,/i })).toBeVisible()
  await flushDiagnostics()
})

test('session survives a second tab and stale cookies cannot restore access', async ({ page, context }) => {
  test.setTimeout(120_000)
  const email = `phase-11-10-tabs-${Date.now()}@example.com`
  const password = 'phase-11-10-tabs-password-123'

  await page.goto('/signup')
  await page.getByLabel('Name').fill('Phase Eleven Tabs Tester')
  await page.getByLabel('Email').fill(email)
  await page.getByRole('textbox', { name: 'Password', exact: true }).fill(password)
  await page.getByRole('textbox', { name: 'Confirm password', exact: true }).fill(password)
  await page.getByRole('button', { name: 'Sign Up' }).click()
  await expect(page).toHaveURL(/\/login$/)
  await page.getByLabel('Email').fill(email)
  await page.getByRole('textbox', { name: 'Password', exact: true }).fill(password)
  await page.getByRole('button', { name: 'Login' }).click()
  await expect(page).toHaveURL(/\/dashboard$/)

  const secondTab = await context.newPage()
  await secondTab.goto('/dashboard')
  await expect(secondTab).toHaveURL(/\/dashboard$/)
  await expect(secondTab.getByRole('heading', { name: /Welcome back,/i })).toBeVisible()

  await secondTab.getByRole('button', { name: 'Log out' }).click()
  await expect(secondTab).toHaveURL(/\/login$/)
  await page.reload()
  await expect(page).toHaveURL(/\/login$/)

  await context.addCookies([
    { name: 'foody_access', value: 'stale-access-token', domain: '127.0.0.1', path: '/' },
    { name: 'foody_refresh', value: 'stale-refresh-token', domain: '127.0.0.1', path: '/' },
  ])
  await page.goto('/dashboard')
  await expect(page).toHaveURL(/\/login$/)
  await secondTab.close()
})

test('two authenticated users complete friendship, group rotation, payments, and profile sync', async ({ page, browser }) => {
  test.setTimeout(120_000)
  const stamp = Date.now()
  const userA = {
    name: 'Phase Eleven Payer A',
    email: `phase-11-10-a-${stamp}@example.com`,
    password: 'phase-11-10-a-password-123',
  }
  const userB = {
    name: 'Phase Eleven Payer B',
    email: `phase-11-10-b-${stamp}@example.com`,
    password: 'phase-11-10-b-password-123',
  }

  async function registerAndLogin(targetPage, user) {
    await targetPage.goto('/signup')
    await targetPage.getByLabel('Name').fill(user.name)
    await targetPage.getByLabel('Email').fill(user.email)
    await targetPage.getByRole('textbox', { name: 'Password', exact: true }).fill(user.password)
    await targetPage.getByRole('textbox', { name: 'Confirm password', exact: true }).fill(user.password)
    await targetPage.getByRole('button', { name: 'Sign Up' }).click()
    await expect(targetPage).toHaveURL(/\/login$/)
    await targetPage.getByLabel('Email').fill(user.email)
    await targetPage.getByRole('textbox', { name: 'Password', exact: true }).fill(user.password)
    await targetPage.getByRole('button', { name: 'Login' }).click()
    await expect(targetPage).toHaveURL(/\/dashboard$/)
  }

  const userBContext = await browser.newContext()
  const pageB = await userBContext.newPage()
  try {
    await registerAndLogin(page, userA)
    await registerAndLogin(pageB, userB)

    await page.goto('/friends/add')
    await page.getByLabel('Search Foody by name or email').fill(userB.email)
    await expect(page.getByRole('heading', { name: userB.name })).toBeVisible({ timeout: 10000 })
    await page.getByRole('button', { name: 'Send Request' }).click()
    await expect(page.getByRole('button', { name: 'Request sent' })).toBeVisible()

    await pageB.goto('/friends')
    await expect(pageB.getByRole('heading', { name: userA.name })).toBeVisible({ timeout: 10000 })
    await pageB.getByRole('button', { name: 'Accept' }).click()
    await expect(pageB.getByRole('button', { name: 'Accept' })).toHaveCount(0)

    await page.goto('/groups/create')
    await expect(page.getByRole('checkbox', { name: `Add ${userB.name}` })).toBeVisible({ timeout: 10000 })
    await page.getByRole('checkbox', { name: `Add ${userB.name}` }).check()
    await expect(page.getByRole('checkbox', { name: `Remove ${userB.name}` })).toBeChecked()
    await expect(page.getByText('1 of 1 friends selected')).toBeVisible()
    await page.getByRole('textbox', { name: 'Group name (optional)' }).fill('Phase Eleven Shared Table')
    await expect(page.getByRole('button', { name: 'Continue' })).toBeEnabled()
    await page.getByRole('button', { name: 'Continue' }).click()
    await expect(page).toHaveURL(/\/groups\/preview$/)
    await expect(page.getByRole('heading', { name: 'Your circle, ready to go.' })).toBeVisible({ timeout: 10000 })
    await expect(page.getByLabel('Group name', { exact: true })).toHaveText('Phase Eleven Shared Table')
    await expect(page.getByText('First payer is selected automatically')).toBeVisible()
    await expect(page.getByRole('radio')).toHaveCount(0)
    await page.getByRole('button', { name: 'Create Group' }).click()
    await expect(page).toHaveURL(/\/groups\/[0-9a-f-]{36}$/i)
    const groupUrl = new URL(page.url())
    const groupPath = groupUrl.pathname
    await expect(page.getByRole('heading', { name: 'Phase Eleven Shared Table' })).toBeVisible()
    await expect(page.getByRole('heading', { name: /Payment rotation/ })).toBeVisible({ timeout: 10000 })
    await expect(page.getByRole('status')).toContainText('Your first payer has been randomly selected!')
    const firstPayerName = (await page.locator('#current-payer-heading').innerText()).replace(' (you)', '')
    expect([userA.name, userB.name]).toContain(firstPayerName)
    const firstPayerPage = firstPayerName === userA.name ? page : pageB
    const secondPayerPage = firstPayerPage === page ? pageB : page
    if (firstPayerPage === pageB) await pageB.goto(groupPath)
    await expect(firstPayerPage.getByRole('link', { name: 'Confirm Payment' })).toBeVisible()
    await firstPayerPage.getByRole('link', { name: 'Confirm Payment' }).click()
    await firstPayerPage.getByLabel('Amount').fill('125.50')
    await firstPayerPage.getByRole('button', { name: 'Confirm Payment' }).click()
    await expect(firstPayerPage).toHaveURL(new RegExp(`${groupPath.replaceAll('/', '\\/')}(?:\\?.*)?$`))
    await expect(firstPayerPage.getByText(/1 payments recorded/)).toBeVisible()

    await secondPayerPage.goto(groupPath)
    const secondPayerName = firstPayerName === userA.name ? userB.name : userA.name
    await expect(secondPayerPage.getByRole('heading', { name: `${secondPayerName} (you)` })).toBeVisible({ timeout: 10000 })
    await expect(secondPayerPage.getByRole('link', { name: 'Confirm Payment' })).toBeVisible()
    await secondPayerPage.getByRole('link', { name: 'Confirm Payment' }).click()
    await secondPayerPage.getByLabel('Amount').fill('88.25')
    await secondPayerPage.getByRole('button', { name: 'Confirm Payment' }).click()
    await expect(secondPayerPage).toHaveURL(new RegExp(`${groupPath.replaceAll('/', '\\/')}(?:\\?.*)?$`))
    await expect(secondPayerPage.getByText(/2 payments recorded/)).toBeVisible()

    await page.goto('/profile')
    await expect(page.getByRole('heading', { name: 'Profile & settings' })).toBeVisible({ timeout: 10000 })
    await page.getByRole('button', { name: 'Edit profile' }).click()
    await page.getByRole('button', { name: 'Upload photo' }).click()
    await page.locator('input[type="file"]').setInputFiles('src/assets/hero-chai-circle.jpg')
    await page.getByRole('button', { name: 'Save photo' }).click()
    await expect(page.getByRole('status')).toContainText('Profile photo updated.')

    await pageB.goto(groupPath)
    await expect(pageB.getByRole('heading', { name: `${firstPayerName}${firstPayerName === userB.name ? ' (you)' : ''}`, exact: true })).toBeVisible({ timeout: 10000 })
  } finally {
    await userBContext.close().catch(() => {})
  }
})

