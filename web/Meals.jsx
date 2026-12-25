import React, { useEffect, useState } from 'react'
import { tool } from './api'
import { Clock, Minus, Plus, RefreshCw, ShoppingBag, Star } from 'lucide-react'

export const money = (total) => '₹' + total.toLocaleString('en-IN')
const reasons = {
  best: 'Top rated',
  cheapest_remaining: 'Cheapest remaining',
  fastest_remaining: 'Fastest remaining',
}
const types = { veg: 'Veg', egg: 'Egg', nonveg: 'Non-veg' }

function Dish({ dish, heading, add, busy, forOrder }) {
  return (
    <div className="dish">
      <div>
        {heading && <strong>{heading}</strong>}
        <h3>{dish.name}</h3>
        <div className="facts">
          <Star size={16} fill="#ffdc3b" />
          {dish.rating}
          <Clock size={16} />
          {dish.eta_minutes} min
          <span>
            {types[dish.veg_type]}
            {dish.jain_friendly ? ' · Jain friendly' : ''}
          </span>
        </div>
        <small>
          {dish.allergens?.length
            ? 'Contains ' + dish.allergens.join(', ').replaceAll('_', ' ')
            : 'No allergens listed'}
        </small>
      </div>
      <div className="price">
        {money(dish.price)}
        <button
          aria-label={'Add ' + dish.name + (forOrder ? ' to order' : '')}
          disabled={busy}
          onClick={() => add(dish)}
        >
          <Plus />
          Add
        </button>
      </div>
    </div>
  )
}

export function Dishes({ data, find, add, busy, picksOnly }) {
  if (!data) return null
  if (picksOnly && data.picks?.length)
    return data.picks
      .slice(0, 3)
      .map(({ dish, reason }) => (
        <Dish dish={dish} key={dish.dish_id} heading={reasons[reason]} add={add} busy={busy} />
      ))
  if (!data.dishes && !data.restaurants) return null
  if (!data.dishes?.length && !data.restaurants?.length) {
    return (
      <div>
        <p>No matches. Try another dish or restaurant.</p>
        {data.relaxations?.budget && (
          <p>The closest match is {money(data.relaxations.budget)} over budget.</p>
        )}
      </div>
    )
  }
  const groups = data.restaurants || [data]
  if (picksOnly) {
    return groups
      .flatMap((group) => group.dishes)
      .slice(0, 3)
      .map((dish) => (
        <Dish dish={dish} key={dish.dish_id} add={add} busy={busy || data.is_open === false} />
      ))
  }
  return groups.map((group) => (
    <section key={group.restaurant_id}>
      {group.name && <h2>{group.name}</h2>}
      {group.cuisine && (
        <p>
          {group.cuisine} · {group.rating} stars
        </p>
      )}
      {group.dishes.map((dish) => (
        <Dish key={dish.dish_id} dish={dish} busy={busy || group.is_open === false} add={add} />
      ))}
      {group.name && (
        <button disabled={busy} onClick={() => find({ restaurant_id: group.restaurant_id })}>
          See full menu
        </button>
      )}
    </section>
  ))
}

function Lines({ items, edit, busy }) {
  return items.map((item) => (
    <div className="line" key={item.dish_id}>
      <div>
        {!edit && item.quantity + ' × '}
        {item.name}
        {edit && (
          <div className="stepper">
            <button
              disabled={busy}
              aria-label={'Decrease ' + item.name}
              onClick={() => edit(item, item.quantity - 1)}
            >
              <Minus />
            </button>
            {item.quantity}
            <button
              disabled={busy || item.quantity >= 20}
              aria-label={'Increase ' + item.name}
              onClick={() => edit(item, item.quantity + 1)}
            >
              <Plus />
            </button>
          </div>
        )}
      </div>
      <b>{money(item.line_total)}</b>
    </div>
  ))
}

export function Cart({ cart, edit, busy, review, profile, refresh, clear }) {
  return (
    <>
      <div className="apart">
        <h2>Your cart</h2>
        <button disabled={busy} onClick={refresh} aria-label="Refresh cart">
          <RefreshCw />
        </button>
      </div>
      <p>{profile.address}</p>
      {!cart ? (
        <p>Refresh to load your cart.</p>
      ) : cart.blocked ? (
        <div>
          <p>Your cart no longer matches the menu or your preferences.</p>
          <button disabled={busy} onClick={clear}>Clear cart</button>
        </div>
      ) : !cart.items.length ? (
        <div className="empty">
          <ShoppingBag />
          <h3>What’s for lunch?</h3>
          <p>Add a dish to get started.</p>
        </div>
      ) : (
        <>
          <Lines items={cart.items} edit={edit} busy={busy} />
          <div className="apart">
            <h3>Total</h3>
            <b>{money(cart.total)}</b>
          </div>
          <p>Arrives in about {cart.eta_minutes} minutes</p>
          {profile.budget && cart.total > profile.budget && (
            <p>Over your budget by {money(cart.total - profile.budget)}</p>
          )}
          <button className="primary" disabled={busy} onClick={review}>
            Review order
          </button>
        </>
      )}
      <small>Simulated orders only. No payment or delivery.</small>
    </>
  )
}

function Remaining({ until }) {
  const [now, setNow] = useState(Date.now)
  const seconds = Math.max(0, Math.ceil((Date.parse(until) - now) / 1000))
  useEffect(() => {
    if (!seconds) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [until, !!seconds])
  return (
    <span>
      {seconds
        ? Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0') + ' left'
        : 'Window closed'}
    </span>
  )
}

export function Review({ event, result, approve, busy }) {
  const labels = {
    budget: 'Approve budget exception',
    second: 'Confirm again',
    cancel: 'Cancel order',
    edit: 'Confirm changes',
    alternative: 'Accept alternative',
    clarify: 'Continue',
    review: 'Place order',
  }
  const stage = event?.stage
  const label =
    result.code === 'SECOND_CONFIRMATION_REQUIRED'
      ? 'Confirm again'
      : result.code === 'BUDGET_REVIEW'
        ? 'Approve budget exception'
        : labels[stage] || 'Place order'
  return (
    <section className="review">
      {result.status && <h3>{result.status.replaceAll('_', ' ')}</h3>}
      {result.budget != null && <p>One-time exception to your {money(result.budget)} budget</p>}
      {result.previous_total != null && (
        <p>
          Previously {money(result.previous_total)} ({result.difference >= 0 ? '+' : '−'}
          {money(Math.abs(result.difference))})
        </p>
      )}
      {result.previous_lines && (
        <>
          <h4>Before</h4>
          <Lines items={result.previous_lines} />
          <h4>After</h4>
        </>
      )}
      <Lines items={result.lines || result.items || []} />
      {result.total != null && (
        <div className="apart">
          <b>Total</b>
          <b>{money(result.total)}</b>
        </div>
      )}
      {result.address && <p>{result.address}</p>}
      {result.eta_minutes != null && <p>ETA {result.eta_minutes} min</p>}
      {result.expires_at && (
        <p>
          Approval expires in <Remaining until={result.expires_at} />
        </p>
      )}
      {approve && (
        <div className="row">
          <button disabled={busy} onClick={() => approve(false)}>
            Decline
          </button>
          <button className="primary" disabled={busy} onClick={() => approve(true)}>
            {label}
          </button>
        </div>
      )}
    </section>
  )
}

function AddToOrder({ order, busy, send, run }) {
  const [menu, setMenu] = useState(null)
  const load = (cursor) =>
    run(async () => {
      setMenu(await tool('get_menu', { restaurant_id: order.restaurant_id, cursor }))
    })
  if (!menu)
    return (
      <button disabled={busy} onClick={() => load(null)}>
        Add another dish
      </button>
    )
  const options = menu.dishes.filter(
    (dish) => !order.items.some((item) => item.dish_id === dish.dish_id),
  )
  return (
    <>
      <h3>More from this restaurant</h3>
      {options.map((dish) => (
        <Dish
          key={dish.dish_id}
          dish={dish}
          busy={busy || !menu.is_open}
          add={() => send(['edit', order.order_id, dish.dish_id, 1].join(' '), 'Add ' + dish.name + ' to my order.')}
          forOrder
        />
      ))}
      {!options.length && <p>No more eligible dishes on this page.</p>}
      {menu.next_cursor && (
        <button disabled={busy} onClick={() => load(menu.next_cursor)}>
          Next dishes
        </button>
      )}
      <button onClick={() => setMenu(null)}>Close menu</button>
    </>
  )
}

export function Orders({ orders, setHistory, send, busy, run }) {
  const [live, setLive] = useState('Connecting to live updates…')
  useEffect(() => {
    const feed = new EventSource('/api/orders/stream')
    feed.onmessage = (event) => {
      setHistory(JSON.parse(event.data).orders)
      setLive('Live order updates')
    }
    feed.onerror = () => setLive('Reconnecting… You can still track an order manually.')
    feed.addEventListener('expired', () => {
      feed.close()
      setHistory([])
      setLive('Session expired. Please sign in again.')
    })
    return () => feed.close()
  }, [setHistory])
  return (
    <>
      <h1>Your orders</h1>
      <p role="status">{live}</p>
      {!orders.length && <p>Your first order will appear here.</p>}
      {orders.map((order) => (
        <section key={order.order_id}>
          <h2>{new Date(order.placed_at).toLocaleString('en-IN')}</h2>
          <small>Order {order.order_id}</small>
          <div aria-live="polite"><Review result={order} /></div>
          <div className="suggestions">
            <button disabled={busy} onClick={() => send('track ' + order.order_id, 'Track my order.')}>
              Track order
            </button>
            {order.can_cancel && (
              <button disabled={busy} onClick={() => send('cancel ' + order.order_id, 'Cancel my order.')}>
                Cancel order
              </button>
            )}
          </div>
          {order.can_edit && (
            <>
              <h3>
                Edit order · <Remaining until={order.edit_until} />
              </h3>
              <p>
                Change a quantity or set it to zero to remove a dish. Review and approve each
                change.
              </p>
              {order.items.map((item) => (
                <form
                  className="row"
                  key={item.dish_id}
                  onSubmit={(e) => {
                    e.preventDefault()
                    const quantity = Number(e.target.quantity.value)
                    const display = quantity
                      ? 'Change ' + item.name + ' to ' + quantity + ' in my order.'
                      : 'Remove ' + item.name + ' from my order.'
                    send(['edit', order.order_id, item.dish_id, quantity].join(' '), display)
                  }}
                >
                  <label>
                    {item.name}
                    <input
                      name="quantity"
                      type="number"
                      min={order.items.length > 1 ? 0 : 1}
                      max="20"
                      defaultValue={item.quantity}
                      required
                    />
                  </label>
                  <button disabled={busy}>Review change</button>
                </form>
              ))}
              <AddToOrder order={order} busy={busy} run={run} send={send} />
            </>
          )}
        </section>
      ))}
    </>
  )
}
