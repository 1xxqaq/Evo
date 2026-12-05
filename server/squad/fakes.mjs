// 组队大厅的假环境（test.mjs、dev.mjs 共用）：Node 自带的 SQLite 当 D1（建表用 schema.sql）、假的限速、
// 假的 Cloudflare 缓存、假的账户服务器和发信。不用 wrangler、不联网。

import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

export class FakeCache {
  constructor() { this.store = new Map(); }
  async match(req) { const r = this.store.get(req.url); return r ? new Response(r.body, { headers: r.headers }) : undefined; }
  async put(req, res) { this.store.set(req.url, { body: await res.text(), headers: Object.fromEntries(res.headers) }); }
  clear() { this.store.clear(); }
}
export class FakeD1 {
  constructor() {
    this.db = new DatabaseSync(":memory:");
    this.db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf-8"));
  }
  prepare(sql) {
    const d1 = this;
    const make = (args) => ({
      bind: (...more) => make(more),
      exec() {
        const stmt = d1.db.prepare(sql);
        if (/^\s*(INSERT|UPDATE|DELETE)/i.test(sql) && !/RETURNING/i.test(sql)) {
          const r = stmt.run(...args);
          return { results: [], meta: { changes: Number(r.changes), last_row_id: Number(r.lastInsertRowid) } };
        }
        return { results: stmt.all(...args).map((row) => ({ ...row })), meta: {} };
      },
      async all() { return this.exec(); },
      async run() { return this.exec(); },
      async first() { return this.exec().results[0] ?? null; },
    });
    return make([]);
  }
  async batch(list) {
    this.db.exec("BEGIN");
    try {
      const out = list.map((st) => st.exec());
      this.db.exec("COMMIT");
      return out;
    } catch (e) {
      this.db.exec("ROLLBACK");
      throw e;
    }
  }
  one(sql, ...args) { return this.db.prepare(sql).get(...args); }
  all(sql, ...args) { return this.db.prepare(sql).all(...args); }
  run(sql, ...args) { this.db.prepare(sql).run(...args); }
}

export class FakeLimiter {
  constructor(limit) { this.limit_ = limit; this.counts = new Map(); }
  async limit({ key }) {
    const n = (this.counts.get(key) ?? 0) + 1;
    this.counts.set(key, n);
    return { success: n <= this.limit_ };
  }
}

export const hex = (n) => [...crypto.getRandomValues(new Uint8Array(n))].map((b) => b.toString(16).padStart(2, "0")).join("");
export const keyChars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-";
export const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(43)), (b) => keyChars[b % 64]).join("");

export class FakeAccount {
  constructor() { this.tokens = new Map(); this.accounts = new Map(); this.down = false; }
  add(email, nickname) {
    const id = hex(16);
    this.accounts.set(email, { id, email, nickname });
    const token = hex(20);
    this.tokens.set(token, email);
    return { id, token, signed: true };
  }
  async fetch(request) {
    if (this.down) return new Response("{}", { status: 502 });
    const auth = /^Bearer (\S+)$/.exec(request.headers.get("Authorization") || "");
    const email = auth && this.tokens.get(auth[1]);
    return email ? new Response(JSON.stringify({ ok: true, account: this.accounts.get(email) }))
      : new Response(JSON.stringify({ ok: false, error: "signed_out" }), { status: 401 });
  }
}

export class FakeMail {
  constructor() { this.sent = []; this.broken = false; }
  async mail(accountId, kind, info) {
    if (this.broken) throw new Error("mail down");
    this.sent.push({ accountId, kind, info });
    return true;
  }
}
