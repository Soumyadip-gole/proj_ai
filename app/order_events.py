"""Committed order changes and deadline-driven delivery updates for web sessions."""
import asyncio
import json
import logging
from collections import defaultdict
from contextlib import contextmanager
from hashlib import sha256
from threading import Event, Thread

import psycopg
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.identity import resolve


def order_channel(owner):
    return sha256(str(owner).encode()).hexdigest()


class OrderBus:
    """Share a single session-mode listener per API process across browser tabs."""

    def __init__(self, db):
        self.db = db
        self.watchers = defaultdict(set)
        self.stop = Event()
        self.thread = None

    @contextmanager
    def watch(self, owner):
        key = order_channel(owner)
        wake = asyncio.Event()
        self.watchers[key].add(wake)
        if self.thread is None:
            loop = asyncio.get_running_loop()
            self.thread = Thread(target=self.listen, args=(loop,), daemon=True, name="genie-orders")
            self.thread.start()
        try:
            yield wake
        finally:
            self.watchers[key].remove(wake)
            if not self.watchers[key]:
                del self.watchers[key]

    def dispatch(self, key=None):
        # Run only on the ASGI event loop. A reconnect invalidates all old snapshots.
        groups = self.watchers.values() if key is None else [self.watchers.get(key, ())]
        for group in groups:
            for wake in group:
                wake.set()

    def listen(self, loop):
        # A long-lived LISTEN connection must never compete for request pool slots.
        url = self.db.url
        params = url.translate_connect_args(username="user", database="dbname") | dict(url.query)
        params.setdefault("connect_timeout", 6)
        while not self.stop.is_set():
            try:
                with psycopg.connect(**params, autocommit=True) as conn:
                    conn.execute("LISTEN genie_orders")
                    loop.call_soon_threadsafe(self.dispatch)
                    while not self.stop.is_set():
                        for note in conn.notifies(timeout=1, stop_after=1):
                            loop.call_soon_threadsafe(self.dispatch, note.payload)
            except psycopg.Error:
                logging.getLogger(__name__).warning("Order listener unavailable. Retrying in five seconds.")
                self.stop.wait(5)

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join(timeout=8)


def snapshot(db, token, owner):
    from app.commerce import now, receipt, timeline, track

    with db.begin() as conn:
        if resolve(conn, token, "web") != owner:
            return None
        rows = conn.execute(text("""
            SELECT * FROM genie.orders WHERE owner=:owner ORDER BY placed_at DESC, order_id LIMIT 10
        """), {"owner": owner}).mappings().all()
        at = now(conn)
        records = []
        upcoming = []
        for row in rows:
            current = receipt(row, at)
            if not row["cancelled_at"]:
                steps = timeline(row)
                upcoming.extend(due for _, due in steps if due > at)
                if current["status"] != "PLACED":
                    # Recover committed transitions that fell due while nobody was watching.
                    current = track(conn, owner, row["order_id"])
            records.append(current)
        wait = min(15.0, max(0.01, (min(upcoming) - at).total_seconds())) if upcoming else 15.0
        return records, wait


async def stream(bus, owner, token):
    last = None
    with bus.watch(owner) as wake:
        while True:
            wake.clear()
            state = await run_in_threadpool(snapshot, bus.db, token, owner)
            if state is None:
                yield "event: expired\ndata: {}\n\n"
                return
            orders, wait = state
            if orders != last:
                yield "data: " + json.dumps({"orders": orders}, allow_nan=False) + "\n\n"
                last = orders
            else:
                yield ": keepalive\n\n"
            try:
                await asyncio.wait_for(wake.wait(), timeout=wait)
            except TimeoutError:
                pass
