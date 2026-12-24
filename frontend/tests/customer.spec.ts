import { test, expect } from '@playwright/test'

for (const width of [1440, 768, 390, 375]) {
  test('Schedule and reload at ' + width, async ({ page }) => {
    await page.setViewportSize({ width, height: width > 800 ? 900 : 812 })
    await page.goto('/')
    const snap = async (name: string) => {
      await page.evaluate(() => document.fonts.ready)
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
      await page.screenshot({ path: 'test-results/' + name + '-' + width + '.png', fullPage: true })
    }
    await expect(page.locator('.primary')).toBeEnabled()
    await expect(page.locator('.primary')).toBeInViewport({ ratio: 1 })
    await snap('entry')
    await page.locator('.primary').click()
    await expect(page.locator('.bubble')).toHaveCount(1)
    await snap('chat')
    if (width < 768) {
      await page.locator('.chatHead button').click()
      await expect(page.locator('aside')).toBeVisible()
      await page.locator('.chatHead button').click()
    }
    await page.getByRole('button', { name: 'Schedule delivery' }).click()
    await expect(page.locator('.choices button').nth(1)).toContainText('Jan')
    await page.locator('.choices button').nth(1).click()
    await page.getByRole('button', { name: 'Morning' }).click()
    await expect(page.locator('.summary')).toHaveCount(1)
    await page.reload()
    await expect(page.locator('.bubble')).toHaveCount(7)
    if (width === 390 || width === 768) {
      const lang = width === 390 ? 'ta' : 'hi'
      await page.locator('select').selectOption(lang)
      await expect(page.locator('main')).toHaveAttribute('lang', lang)
    }
    await expect(page.locator('.summary')).toBeInViewport({ ratio: 1 })
    await snap('proposal')
    await page.locator('.choices .solid').click()
    await expect(page.locator('.complete')).toBeVisible()
    await page.reload()
    await expect(page.locator('.complete')).toBeVisible()
    await expect(page.locator('.bubble')).toHaveCount(9)
    await expect(page.locator('.complete')).toBeInViewport({ ratio: 1 })
    await snap('done')
  })
}
test('Retry an interrupted typed turn and stop', async ({ page }) => {
  await page.goto('/')
  await page.locator('.scenario').last().click()
  await page.locator('.primary').click()
  const input = page.locator('textarea')
  await input.fill('Please pay online')
  await page.route('**/api/customer/messages', (route) => route.abort(), { times: 1 })
  await input.press('Enter')
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(input).toHaveValue('Please pay online')
  await input.press('Enter')
  await expect(page.locator('.summary')).toBeVisible()
  await input.fill('STOP')
  await input.press('Enter')
  await expect(page.locator('.end')).toBeVisible()
  await expect(page.locator('.bubble').last()).toContainText('STOP')
  await expect(input).toHaveCount(0)
})

test('Recover a committed turn if the response disappears', async ({ page }) => {
  await page.goto('/')
  await page.locator('.scenario').nth(2).click()
  await page.locator('.langs label[lang="hinglish"]').click()
  await page.locator('.primary').click()
  await expect(page.locator('main')).toHaveAttribute('lang', 'hinglish')
  await expect(page.locator('.bubble').first()).toContainText('Kaunsa din')
  const input = page.locator('textarea')
  await input.fill('Tomorrow morning')
  await page.route(
    '**/api/customer/messages',
    async (route) => {
      await route.fetch()
      await route.abort()
    },
    { times: 1 },
  )
  await input.press('Enter')
  await expect(page.locator('.summary')).toBeVisible()
  await expect(input).toHaveValue('')
  await expect(page.locator('.bubble.own')).toHaveCount(1)
  await expect(page.getByRole('alert')).toHaveCount(0)
})

test('Change a proposal and hand off without confirming', async ({ page }) => {
  await page.goto('/')
  await page.locator('.scenario').nth(3).click()
  await page.locator('.primary').click()
  await page.getByRole('button', { name: 'Return order' }).click()
  await expect(page.locator('.summary')).toBeVisible()
  await page.getByRole('button', { name: 'Change details' }).click()
  await expect(page.locator('.summary')).toHaveCount(0)
  await page.getByRole('button', { name: 'Talk to support' }).click()
  await expect(page.locator('.choices button')).toHaveCount(0)
  const input = page.locator('textarea')
  await input.fill('Hi')
  await input.press('Shift+Enter')
  await input.pressSequentially('Can you help?')
  await input.press('Enter')
  await expect(page.locator('.bubble').last()).toContainText('Can you help?')
  await expect(input).toHaveValue('')
  await page.reload()
  await expect(page.locator('.bubble').last()).toContainText('Private message')
})
