import React, { useState } from 'react'
import { ArrowRight, Eye, EyeOff, LogOut, Sparkles } from 'lucide-react'
import { api } from './api'
import genie from './genie.png'

const cities = {
  Bengaluru: [12.9716, 77.5946],
  Chennai: [13.0827, 80.2707],
  Delhi: [28.6139, 77.209],
  Hyderabad: [17.385, 78.4867],
  Mumbai: [19.076, 72.8777],
  Pune: [18.5204, 73.8567],
}
export const diets = {
  veg: 'Vegetarian',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Non-vegetarian',
}
const exclusions = ['dairy', 'egg', 'gluten', 'peanut', 'shellfish', 'soy', 'tree_nut']
export function Brand() {
  return (
    <div className="brand">
      <Sparkles fill="currentColor" size={30} />
      Twiggy Genie
    </div>
  )
}

export function Account({ signedIn, run, busy }) {
  const [signup, setSignup] = useState(false)
  const [notice, setNotice] = useState('')
  const [show, setShow] = useState(false)

  function submit(event) {
    event.preventDefault()
    const fields = Object.fromEntries(new FormData(event.target))
    run(async () => {
      setNotice('')
      const result = await api(signup ? 'auth/signup' : 'auth/login', fields)
      if (result.confirmation_pending) {
        setNotice('Check your email to confirm your account, then sign in.')
        setSignup(false)
      } else signedIn(result.profile)
    })
  }

  return (
    <main className="welcome">
      <div className="poster">
        <Brand />
        <h1>
          Your wish,
          <br />
          served hot.
        </h1>
        <img src={genie} alt="A smiling chef genie offering a plate of biryani" />
      </div>
      <div className="access">
        <form onSubmit={submit}>
          <h2>{signup ? 'Create an account' : 'Welcome back'}</h2>
          <p>
            {signup
              ? 'Save your preferences and order with Genie.'
              : 'Sign in to find your next meal.'}
          </p>
          <label>
            Email address
            <input
              name="email"
              type="email"
              placeholder="you@example.com"
              autoComplete="email"
              required
              maxLength="254"
            />
          </label>
          <label htmlFor="password">Password</label>
          <div className="password">
            <input
              id="password"
              name="password"
              type={show ? 'text' : 'password'}
              required
              minLength="8"
              maxLength="256"
              placeholder="At least 8 characters"
              autoComplete={signup ? 'new-password' : 'current-password'}
            />
            <button
              type="button"
              aria-label={show ? 'Hide password' : 'Show password'}
              onClick={() => setShow(!show)}
            >
              {show ? <EyeOff /> : <Eye />}
            </button>
          </div>
          {notice && <p role="status">{notice}</p>}
          <button className="primary" disabled={busy}>
            {signup ? 'Create account' : 'Sign in'} <ArrowRight />
          </button>
          {!signup && (
            <button
              type="button"
              disabled={busy}
              onClick={() => run(async () => signedIn((await api('auth/demo', {})).profile))}
            >
              Try demo without email
            </button>
          )}
          <div className="join">
            {signup ? 'Already have an account?' : 'New to Twiggy Genie?'}{' '}
            <button
              type="button"
              onClick={() => {
                setSignup(!signup)
                setNotice('')
              }}
            >
              {signup ? 'Sign in' : 'Create account'}
            </button>
          </div>
          <small>Demo orders only. No payments or deliveries.</small>
        </form>
      </div>
    </main>
  )
}

export function Profile({ profile, save, back, logout, busy }) {
  const [city, setCity] = useState(profile?.city || 'Bengaluru')
  const [demo, setDemo] = useState(!profile || profile.address === city + ' demo location')
  function submit(event) {
    event.preventDefault()
    const data = new FormData(event.target)
    const [lat, lng] = demo ? cities[city] : [Number(data.get('lat')), Number(data.get('lng'))]
    save({
      city,
      lat,
      lng,
      address: demo ? city + ' demo location' : data.get('address'),
      version: profile?.version || 0,
      diet: data.get('diet'),
      allergens: data.getAll('allergens'),
      ...(data.get('budget') ? { budget: Number(data.get('budget')) } : {}),
    })
  }
  return (
    <main className="settings">
      <header>
        <Brand />
        <button onClick={logout}>
          <LogOut />
          Sign out
        </button>
      </header>
      <form onSubmit={submit}>
        <h1>{profile ? 'Your preferences' : 'Set your preferences'}</h1>
        <div className="row">
          <label>
            City
            <select
              value={city}
              onChange={(e) => {
                setCity(e.target.value)
                setDemo(true)
              }}
            >
              {Object.keys(cities).map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>
          </label>
          <label>
            Diet
            <select name="diet" defaultValue={profile?.diet || 'veg'}>
              {Object.entries(diets).map(([key, label]) => (
                <option value={key} key={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="check">
          <input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} />
          Use a simulated location in {city}
        </label>
        {demo ? (
          <small>Delivery estimates use the city centre.</small>
        ) : (
          <>
            <label>
              Delivery address
              <input
                name="address"
                required
                maxLength="240"
                defaultValue={profile?.city === city ? profile.address : ''}
              />
            </label>
            <div className="row">
              {['lat', 'lng'].map((field, i) => (
                <label key={field}>
                  {i ? 'Longitude' : 'Latitude'}
                  <input
                    name={field}
                    type="number"
                    step="any"
                    required
                    defaultValue={profile?.city === city ? profile[field] : cities[city][i]}
                    min={i ? -180 : -90}
                    max={i ? 180 : 90}
                  />
                </label>
              ))}
            </div>
          </>
        )}
        <fieldset>
          <legend>Allergens to exclude</legend>
          {exclusions.map((a) => (
            <label key={a} className="check">
              <input
                type="checkbox"
                name="allergens"
                value={a}
                defaultChecked={profile?.allergens.includes(a)}
              />
              {a.replace('_', ' ')}
            </label>
          ))}
        </fieldset>
        <small>We filter listed ingredients. Cross-contact is possible.</small>
        <label>
          Budget per order (INR)
          <input
            type="number"
            name="budget"
            min="1"
            max="2147483647"
            defaultValue={profile?.budget}
            placeholder="No limit"
          />
        </label>
        <button className="primary" disabled={busy}>
          Save preferences
        </button>
        {profile && (
          <button type="button" onClick={back}>
            Back to menu
          </button>
        )}
      </form>
    </main>
  )
}
