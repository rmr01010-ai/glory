from flask import Flask, jsonify, render_template_string, request

import config as C
import store

app = Flask(__name__)

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="bn">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Guild Glory Bot Dashboard</title>
  <style>
    * { box-sizing: border-box; }
    body { font-family: system-ui, -apple-system, sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 20px; }
    .wrap { max-width: 900px; margin: 0 auto; }
    h1 { font-size: 1.5rem; margin: 0 0 16px; color: #38bdf8; }
    h2 { font-size: 1.1rem; margin: 0 0 12px; color: #f8fafc; }
    .card { background: #1e293b; border: 1px solid #334155; border-radius: 10px; padding: 18px; margin-bottom: 18px; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; }
    label { display: block; font-size: 0.85rem; color: #94a3b8; margin-bottom: 4px; }
    input, textarea { width: 100%; padding: 9px 10px; border-radius: 6px; border: 1px solid #475569; background: #0f172a; color: #f8fafc; font-size: 0.95rem; }
    button { background: #0ea5e9; color: #fff; border: none; border-radius: 6px; padding: 9px 16px; font-weight: 600; cursor: pointer; margin-top: 10px; }
    button:hover { background: #0284c7; }
    .btn-del { background: #ef4444; padding: 4px 10px; font-size: 0.8rem; margin: 0; }
    .btn-del:hover { background: #dc2626; }
    .msg { margin-top: 10px; font-size: 0.9rem; color: #4ade80; }
    .err { color: #f87171; }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 999px; font-size: 0.8rem; background: #334155; }
    table { width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 0.9rem; }
    th, td { text-align: left; padding: 8px; border-bottom: 1px solid #334155; }
    th { color: #94a3b8; }
    .note { font-size: 0.85rem; color: #fbbf24; margin-top: 6px; }
  </style>
</head>
<body>
  <div class="wrap">
    <h1>Guild Glory Bot Control Panel</h1>

    <div class="card">
      <h2>Guild ও Server সেটিংস</h2>
      <div class="grid">
        <div>
          <label>Guild ID</label>
          <input id="guild_id" type="text" placeholder="যেমন: 12345678" />
        </div>
        <div>
          <label>Region</label>
          <input id="region" type="text" placeholder="BD" />
        </div>
        <div>
          <label>Daily Cap (per account)</label>
          <input id="daily_cap" type="number" placeholder="80" />
        </div>
        <div>
          <label>JWT API URL (Public HTTPS)</label>
          <input id="jwt_api" type="text" placeholder="https://your-jwt-api.onrender.com" />
        </div>
      </div>
      <button onclick="saveSettings()">Save Settings</button>
      <div id="settings-msg" class="msg"></div>
    </div>

    <div class="card">
      <h2>অ্যাকাউন্ট যোগ করুন</h2>
      <div class="note">নোট: বট নিজে থেকে নতুন Free Fire অ্যাকাউন্ট তৈরি করতে পারে না (এখানে কোনো গেস্ট-রেজিস্ট্রেশন API নেই)। তবে নিচে UID ও Password যোগ করলে সেগুলো অটোমেটিক ডেটাবেজে সেভ হয়ে লুপে যুক্ত হয়ে যাবে।</div>
      <div class="grid" style="margin-top:10px;">
        <div>
          <label>UID</label>
          <input id="acc_uid" type="text" placeholder="1111111111" />
        </div>
        <div>
          <label>Password / Hash</label>
          <input id="acc_pass" type="text" placeholder="aabbcc..." />
        </div>
      </div>
      <button onclick="addAccount()">Add Account</button>
      <div id="acc-msg" class="msg"></div>
    </div>

    <div class="card">
      <h2>অ্যাকাউন্ট তালিকা ও স্ট্যাটাস <span id="total-badge" class="badge">Total Today: 0</span></h2>
      <table>
        <thead>
          <tr><th>UID</th><th>Points</th><th>Last Error</th><th>Action</th></tr>
        </thead>
        <tbody id="acc-table"></tbody>
      </table>
    </div>
  </div>

  <script>
    async function loadStatus() {
      const r = await fetch('/status');
      const d = await r.json();
      document.getElementById('guild_id').value = d.guild_id || '';
      document.getElementById('region').value = d.region || 'BD';
      document.getElementById('daily_cap').value = d.cap || 80;
      document.getElementById('jwt_api').value = d.jwt_api || '';
      document.getElementById('total-badge').textContent = 'Total Today: ' + (d.total_today || 0);

      const tb = document.getElementById('acc-table');
      tb.innerHTML = '';
      if (!d.accounts || d.accounts.length === 0) {
        tb.innerHTML = '<tr><td colspan="4" style="color:#94a3b8;">কোনো অ্যাকাউন্ট যোগ করা হয়নি</td></tr>';
        return;
      }
      for (const a of d.accounts) {
        const tr = document.createElement('tr');
        tr.innerHTML = `<td>${a.uid}</td><td>${a.points}</td><td>${a.last_err || '-'}</td><td><button class="btn-del" onclick="delAccount('${a.uid}')">Remove</button></td>`;
        tb.appendChild(tr);
      }
    }

    async function saveSettings() {
      const msg = document.getElementById('settings-msg');
      msg.className = 'msg';
      const payload = {
        guild_id: document.getElementById('guild_id').value.trim(),
        region: document.getElementById('region').value.trim(),
        daily_cap: document.getElementById('daily_cap').value.trim(),
        jwt_api: document.getElementById('jwt_api').value.trim(),
      };
      const r = await fetch('/api/settings', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(payload)
      });
      const d = await r.json();
      if (!r.ok) { msg.className = 'msg err'; msg.textContent = d.error || 'Error'; return; }
      msg.textContent = 'সেটিংস সেভ হয়েছে! বট নতুন Guild ID অনুযায়ী কাজ করবে।';
      loadStatus();
    }

    async function addAccount() {
      const msg = document.getElementById('acc-msg');
      msg.className = 'msg';
      const uid = document.getElementById('acc_uid').value.trim();
      const password = document.getElementById('acc_pass').value.trim();
      const r = await fetch('/api/accounts', {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({uid, password})
      });
      const d = await r.json();
      if (!r.ok) { msg.className = 'msg err'; msg.textContent = d.error || 'Error'; return; }
      msg.textContent = 'অ্যাকাউন্ট যোগ হয়েছে!';
      document.getElementById('acc_uid').value = '';
      document.getElementById('acc_pass').value = '';
      loadStatus();
    }

    async function delAccount(uid) {
      await fetch('/api/accounts/' + encodeURIComponent(uid), {method: 'DELETE'});
      loadStatus();
    }

    loadStatus();
    setInterval(loadStatus, 10000);
  </script>
</body>
</html>
"""


@app.route("/", methods=["GET", "HEAD"])
def root():
    if request.method == "HEAD":
        return "", 200
    return render_template_string(DASHBOARD_HTML)


@app.get("/health")
def health():
    return jsonify({"status": "alive", "guild": store.guild_id(), "region": store.region()})


@app.get("/status")
def status():
    return jsonify(store.snapshot())


@app.post("/api/settings")
def save_settings():
    data = request.get_json(silent=True) or {}
    gid = str(data.get("guild_id", "")).strip()
    if gid:
        if not gid.isdigit():
            return jsonify({"error": "Guild ID অবশ্যই সংখ্যা হতে হবে"}), 400
        store.set_setting("guild_id", gid)
    region = str(data.get("region", "")).strip()
    if region:
        store.set_setting("region", region)
    cap = str(data.get("daily_cap", "")).strip()
    if cap.isdigit():
        store.set_setting("daily_cap", cap)
    jwt_api = str(data.get("jwt_api", "")).strip()
    if jwt_api:
        store.set_setting("jwt_api", jwt_api)
    return jsonify({"ok": True, "guild_id": store.guild_id()})


@app.post("/api/accounts")
def add_account():
    data = request.get_json(silent=True) or {}
    uid = str(data.get("uid", "")).strip()
    password = str(data.get("password", "")).strip()
    if not uid or not password:
        return jsonify({"error": "UID ও Password দুটোই দিতে হবে"}), 400
    store.add_account(uid, password)
    return jsonify({"ok": True, "uid": uid})


@app.delete("/api/accounts/<uid>")
def remove_account(uid: str):
    store.delete_account(uid)
    return jsonify({"ok": True})


def serve():
    app.run(host="0.0.0.0", port=C.PORT, threaded=True, debug=False)
