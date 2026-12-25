import React, { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowUp, History, LogOut, MapPin, Search, ShoppingBag, Sparkles, X } from 'lucide-react'
import { api, chat, tool } from './api'
import { Account, Brand, Profile, diets } from './Account'
import { Cart, Dishes, Orders, Review, money } from './Meals'
import './style.css'

function App() {
  const [page, setPage] = useState('loading')
  const [profile, setProfile] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const lock = useRef(false)

  function signedIn(saved) {
    setProfile(saved)
    setPage(saved ? 'menu' : 'profile')
  }

  async function run(action) {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (e) {
      if (e.status === 401) {
        setProfile(null)
        setPage('auth')
      }
      setError(e.message)
    } finally {
      lock.current = false
      setBusy(false)
    }
  }

  function start() {
    run(async () => {
      try {
        signedIn(await api('profile'))
      } catch (e) {
        if (e.status === 404) signedIn(null)
        else if (e.status === 401) setPage('auth')
        else {
          setPage('retry')
          throw e
        }
      }
    })
  }
  useEffect(start, [])
  const logout = () =>
    run(async () => {
      await api('auth/logout', {})
      setProfile(null)
      setPage('auth')
    })

  const shared = { profile, logout, run, busy }
  return (
    <>
      {page === 'loading' && <p role="status">Loading your preferences…</p>}
      {page === 'retry' && <button onClick={start}>Try again</button>}
      {page === 'auth' && <Account {...shared} signedIn={signedIn} />}
      {page === 'profile' && (
        <Profile
          {...shared}
          back={() => setPage('menu')}
          save={(data) => run(async () => signedIn(await api('profile', data, 'PATCH')))}
        />
      )}
      {page === 'menu' && <Kitchen {...shared} settings={() => setPage('profile')} />}
      {error && (
        <div className="alert" role="alert">
          {error}
          <button aria-label="Dismiss error" onClick={() => setError('')}>
            <X />
          </button>
        </div>
      )}
    </>
  )
}

function Kitchen({ profile, settings, logout, run, busy }) {
  const [conversation, setConversation] = useState(() => crypto.randomUUID())
  const [cart, setCart] = useState(null)
  const [history, setHistory] = useState([])
  const [view, setView] = useState('chat')
  const [messages, setMessages] = useState([])
  const [pending, setPending] = useState(null)
  const [browse, setBrowse] = useState(null)
  const [search, setSearch] = useState('')
  const [query, setQuery] = useState(null)
  const [text, setText] = useState('')
  const end = useRef(null)
  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 761px)')
    function showKitchen() {
      if (desktop.matches) setView((current) => (current === 'cart' ? 'chat' : current))
    }
    desktop.addEventListener('change', showKitchen)
    return () => desktop.removeEventListener('change', showKitchen)
  }, [])

  const refresh = async () => {
    const [snapshot, records] = await Promise.all([tool('view_cart'), api('orders')])
    setHistory(records.orders)
    setCart(snapshot)
  }
  useEffect(() => {
    run(async () => {
      setBrowse(await tool('search_restaurants'))
      await refresh()
    })
  }, [])
  useEffect(() => {
    if (view === 'chat' && messages.length) end.current?.scrollIntoView({ block: 'end' })
  }, [messages, view, pending])

  function newChat() {
    setConversation(crypto.randomUUID())
    setPending(null)
    setMessages([])
    setText('')
    setSearch('')
    setQuery(null)
    setView('chat')
    run(async () => setBrowse(await tool('search_restaurants')))
  }

  function receive(event) {
    if (event.tool === 'place_order' && event.result?.order_id) {
      setConversation(crypto.randomUUID())
    }
    if (event.cart) setCart(event.cart)
    if (event.pending_action_id) setPending(event)
    if (event.message || event.tool || event.result) {
      setMessages((previous) => [...previous, event])
    }
  }

  function send(message, display = message) {
    if (!message.trim()) return
    run(async () => {
      setView('chat')
      setPending(null)
      setText('')
      setMessages((previous) => [...previous, { user: display }])
      await chat(
        { conversation_id: conversation, turn_id: crypto.randomUUID(), text: message },
        receive,
      )
      await refresh()
    })
  }

  function approve(approved) {
    run(async () => {
      setPending(null)
      const answer = await api('approvals', {
        pending_action_id: pending.pending_action_id,
        event_id: crypto.randomUUID(),
        approved,
      })
      for (const event of Array.isArray(answer) ? answer : [answer]) receive(event)
      await refresh()
    })
  }

  function find(args = {}) {
    run(async () => {
      setView('menu')
      const result = await tool(args.restaurant_id ? 'get_menu' : 'search_restaurants', {
        ...args, conversation_id: conversation,
      })
      setQuery(args)
      setBrowse(result)
    })
  }
  function change(name, data) {
    run(async () => {
      setPending(null)
      const updated = await tool(name, { ...data, conversation_id: conversation })
      setCart(updated)
    })
  }
  const add = (dish) =>
    change('add_to_cart', { dish_id: dish.dish_id, quantity: 1, request_id: crypto.randomUUID() })
  const setQuantity = (dish, quantity) =>
    change('update_cart', {
      cart_version: cart.version,
      items: cart.items
        .map((item) => ({
          dish_id: item.dish_id,
          quantity: item === dish ? quantity : item.quantity,
        }))
        .filter((item) => item.quantity > 0),
    })
  const count = cart?.items.reduce((n, item) => n + item.quantity, 0) || 0

  return (
    <div className="kitchen">
      <header>
        <Brand />
        <nav>
          <button onClick={settings} disabled={busy}>
            <MapPin />
            {profile.city}
          </button>
          <button
            aria-label="Orders"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await refresh()
                setView('orders')
              })
            }
          >
            <History />
            <span>Orders</span>
          </button>
          <button aria-label="Sign out" onClick={logout} disabled={busy}>
            <LogOut />
            <span>Sign out</span>
          </button>
        </nav>
      </header>
      <div className="layout">
        <main hidden={view === 'cart'}>
          <div className="tabs">
            <button aria-pressed={view === 'chat'} onClick={() => setView('chat')}>
              <Sparkles />
              Ask Genie
            </button>
            <button aria-pressed={view === 'menu'} disabled={busy}
              onClick={() => messages.length ? find() : setView('menu')}>
              <Search />
              Browse
            </button>
          </div>
          {view === 'orders' && <Orders orders={history} setHistory={setHistory} run={run} send={send} busy={busy} />}
          {view === 'menu' && (
            <>
              <form
                className="search"
                onSubmit={(e) => {
                  e.preventDefault()
                  find({ query: search, sort: e.target.sort.value })
                }}
              >
                <input
                  aria-label="Dish or restaurant"
                  placeholder="Dish or restaurant"
                  value={search}
                  maxLength="200"
                  onChange={(e) => setSearch(e.target.value)}
                />
                <select aria-label="Sort by" name="sort">
                  <option value="best">Top rated</option>
                  <option value="price">Cheapest</option>
                  <option value="eta">Fastest</option>
                </select>
                <button className="primary" aria-label="Search" disabled={busy}>
                  <Search />
                </button>
              </form>
              {query?.restaurant_id && <button onClick={() => find()}>All restaurants</button>}
              <Dishes data={browse} find={find} add={add} busy={busy} />
              {browse?.next_cursor && (
                <button onClick={() => find({ ...query, cursor: browse.next_cursor })}>
                  Next page
                </button>
              )}
            </>
          )}
          {view === 'chat' && (
            <>
              <div className="feed" role="log" aria-label="Conversation">
                <div className="intro">
                  <h1>What are you craving?</h1>
                  <button onClick={settings}>Edit preferences</button>
                  {messages.length > 0 && (
                    <button disabled={busy} onClick={newChat}>New chat</button>
                  )}
                  <p>
                    {diets[profile.diet]}
                    {profile.budget
                      ? ' · ' + money(profile.budget) + ' budget'
                      : ' · No budget limit'}
                    {profile.allergens.length
                      ? ' · Excluding ' + profile.allergens.join(', ').replaceAll('_', ' ')
                      : ''}
                  </p>
                </div>
                {!messages.length && (
                  <>
                    <div className="suggestions">
                      {['Find biryani', 'Show me pizza', 'Fastest meals'].map((label) => (
                        <button key={label} disabled={busy} onClick={() => send(label)}>
                          {label}
                        </button>
                      ))}
                    </div>
                    <h2>Top picks in {profile.city}</h2>
                    <Dishes data={browse} picksOnly find={find} add={add} busy={busy} />
                    <button onClick={() => setView('menu')}>Browse all restaurants</button>
                  </>
                )}
                {messages.map((event, i) => (
                  <article key={i} className={event.user ? 'mine' : 'reply'}>
                    {event.tool && <small>{event.tool.replaceAll('_', ' ')}</small>}
                    {event.usage?.model && !['local', 'unavailable'].includes(event.usage.model) && (
                      <small>Meal search · {event.usage.model.split('/').slice(1).join('/')}</small>
                    )}
                    {event.user || event.message}
                    {!event.pending_action_id && event.result && (
                      <>
                        <Dishes data={event.result} picksOnly add={add} busy={busy} find={find} />
                        {event.result.order_id && <Review result={event.result} />}
                      </>
                    )}
                  </article>
                ))}
                {pending && (
                  <Review
                    event={pending}
                    result={pending.result || {}}
                    approve={approve}
                    busy={busy}
                  />
                )}
                <div ref={end} />
              </div>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault()
                  send(text)
                }}
              >
                <input
                  aria-label="Message Genie"
                  autoComplete="off"
                  placeholder="Ask Genie for a meal…"
                  value={text}
                  maxLength="500"
                  onChange={(e) => setText(e.target.value)}
                  required
                />
                <button
                  aria-label="Send message"
                  className="primary"
                  disabled={busy || !text.trim()}
                >
                  <ArrowUp />
                </button>
              </form>
            </>
          )}
        </main>
        <aside className={view === 'cart' ? 'open' : ''}>
          <button className="mobile" onClick={() => setView('chat')}>
            Back to Genie
          </button>
          <Cart
            cart={cart}
            edit={setQuantity}
            busy={busy}
            review={() => send('checkout')}
            profile={profile}
            clear={() => change('update_cart', { cart_version: cart.version, items: [] })}
            refresh={() => run(refresh)}
          />
        </aside>
      </div>
      {view !== 'cart' && (
        <button className="mobile shortcut primary" onClick={() => setView('cart')}>
          <ShoppingBag /> View cart ({count}) {cart && money(cart.total)}
        </button>
      )}
      <div className="status" role="status">
        {busy ? 'Working…' : ''}
      </div>
    </div>
  )
}

createRoot(document.getElementById('root')).render(<App />)
