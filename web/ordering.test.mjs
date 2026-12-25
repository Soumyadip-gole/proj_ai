import { test } from 'node:test'
import assert from 'node:assert/strict'
import { chromium } from 'playwright-core'
import { preview } from 'vite'

const profile = {
  city: 'Pune',
  address: 'Station',
  lat: 18.51,
  lng: 73.85,
  diet: 'veg',
  allergens: ['egg'],
  budget: 800,
  version: 1,
}
const dish = {
  name: 'Paneer roll',
  price: 250,
  rating: 4.8,
  eta_minutes: 22,
  restaurant_id: 'R001',
  dish_id: 'D0001',
  veg_type: 'veg',
  allergens: ['dairy'],
}
const empty = { items: [], total: 0, version: 1 }
const cart = {
  version: 2,
  items: [{ ...dish, quantity: 1, line_total: 250 }],
  total: 250,
  eta_minutes: 22,
}
const result = {
  restaurants: [{ restaurant_id: 'R001', name: 'Test Kitchen', dishes: [dish] }],
  picks: [{ reason: 'best', dish }],
}

test('mobile checkout requires separate presses for both approvals', async (t) => {
  const server = await preview({ preview: { host: '127.0.0.1', port: 0 } })
  t.after(() => server.httpServer.close())
  const browser = await chromium.launch({ channel: 'chrome' })
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport: { width: 375, height: 812 } })
  page.setDefaultTimeout(4500)
  const approvals = []
  const errors = []
  let basket = empty
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/api/**', (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (path === '/api/chat') {
      const event = {
        message: 'Review your order',
        pending_action_id: 'first',
        result: { lines: cart.items, total: 250, address: 'Station' },
      }
      return route.fulfill({
        contentType: 'text/event-stream',
        body: 'data: ' + JSON.stringify(event) + '\n\n',
      })
    }
    const data = {
      '/api/profile': profile,
      '/api/tools/search_restaurants': result,
      '/api/tools/view_cart': basket,
      '/api/orders': { orders: [] },
    }
    if (path === '/api/tools/add_to_cart') {
      assert.ok(req.postDataJSON().conversation_id)
      data[path] = basket = cart
    }
    if (path === '/api/approvals') {
      approvals.push(req.postDataJSON())
      data[path] =
        approvals.length === 1
          ? {
              message: 'Confirm again',
              pending_action_id: 'second',
              result: { total: 250, code: 'SECOND_CONFIRMATION_REQUIRED' },
            }
          : { message: 'Order placed', cart: empty }
    }
    return data[path] ? route.fulfill({ json: data[path] }) : route.abort()
  })
  const click = (name) => page.getByRole('button', { name }).first().click()
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port)
  await click('Add Paneer roll')
  await click(/View cart/)
  await click(/Review order/)
  await click(/Place order/)
  await click(/Confirm again/)
  await page.getByText('Order placed').waitFor()
  assert.deepEqual(
    approvals.map((a) => a.pending_action_id),
    ['first', 'second'],
  )
  assert.ok(approvals.every((a) => a.approved && a.event_id))
  assert.notEqual(approvals[0].event_id, approvals[1].event_id)
  assert.deepEqual(errors, [])
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
})

test('order additions come from the same menu and can be declined', async (t) => {
  const server = await preview({ preview: { host: '127.0.0.1', port: 0 } })
  t.after(() => server.httpServer.close())
  const browser = await chromium.launch({ channel: 'chrome' })
  t.after(() => browser.close())
  const page = await browser.newPage()
  page.setDefaultTimeout(4000)
  const turns = []
  const decisions = []
  const order = {
    ...cart,
    order_id: 'O123',
    restaurant_id: 'R001',
    can_edit: true,
    can_cancel: true,
    status: 'PLACED',
    placed_at: new Date().toISOString(),
    edit_until: new Date(Date.now() + 90000).toISOString(),
  }
  await page.route('**/api/**', (route) => {
    const req = route.request()
    const path = new URL(req.url()).pathname
    if (path === '/api/chat') {
      turns.push(req.postDataJSON())
      const event = {
        stage: 'edit',
        pending_action_id: 'changes',
        message: 'Review your edit',
        result: { previous_total: 250, total: 340, difference: 90, lines: order.items,
                  previous_lines: [{ ...order.items[0], name: 'Original dish' }] },
      }
      return route.fulfill({
        contentType: 'text/event-stream',
        body: 'data: ' + JSON.stringify(event) + '\n\n',
      })
    }
    if (path.endsWith('/get_menu') && req.postDataJSON().restaurant_id === order.restaurant_id) {
      return route.fulfill({
        json: {
          dishes: [dish, { ...dish, name: 'Lassi', dish_id: 'D0002', price: 90 }],
          is_open: true,
        },
      })
    }
    if (path.endsWith('/approvals')) {
      decisions.push(req.postDataJSON())
      return route.fulfill({ json: { message: 'Changes declined' } })
    }
    const data = {
      '/api/profile': profile,
      '/api/tools/search_restaurants': result,
      '/api/tools/view_cart': empty,
      '/api/orders': { orders: [order] },
    }
    return data[path] ? route.fulfill({ json: data[path] }) : route.abort()
  })
  const click = (name) => page.getByRole('button', { name }).first().click()
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port)
  await click('Orders')
  await click('Add another dish')
  await click('Add Lassi to order')
  await page.getByText('Original dish').first().waitFor()
  await page.getByText('Add Lassi to my order.').waitFor()
  assert.equal(await page.getByText('edit O123 D0002 1').count(), 0)
  await click('Decline')
  await page.getByText('Changes declined').waitFor()
  assert.deepEqual(
    turns.map((t) => t.text),
    ['edit O123 D0002 1'],
  )
  assert.equal(decisions.length, 1)
  assert.equal(decisions[0].approved, false)
})

test('orders update from the session stream and stop on navigation', async (t) => {
  const server = await preview({ preview: { host: '127.0.0.1', port: 0 } })
  t.after(() => server.httpServer.close())
  const browser = await chromium.launch({ channel: 'chrome' })
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  page.setDefaultTimeout(3300)
  await page.route('**/api/**', (route) => {
    const path = new URL(route.request().url()).pathname
    const data = {
      '/api/profile': profile,
      '/api/tools/search_restaurants': result,
      '/api/tools/view_cart': empty,
      '/api/orders': { orders: [] },
    }
    return data[path] ? route.fulfill({ json: data[path] }) : route.abort()
  })
  await page.addInitScript(() => {
    window.EventSource = class {
      constructor(url) {
        this.url = url
        window.updates = this
      }
      addEventListener() {}
      close() { this.closed = true }
    }
  })
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port)
  await page.getByRole('button', { name: 'Orders', exact: true }).click()
  await page.waitForFunction(() => window.updates?.url === '/api/orders/stream')
  await page.evaluate((cart) => {
    const record = { ...cart, status: 'ACCEPTED', order_id: 'fresh', placed_at: new Date().toISOString() }
    window.updates.onmessage({ data: JSON.stringify({ orders: [record] }) })
  }, cart)
  await page.getByText('ACCEPTED', { exact: true }).first().waitFor()
  await page.getByRole('button', { name: 'Browse', exact: true }).first().click()
  await page.waitForFunction(() => window.updates.closed)
})
