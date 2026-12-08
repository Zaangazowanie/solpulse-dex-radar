/* SolPulse DEX Radar — dashboard logic (vanilla JS, no build step) */

const $ = (id) => document.getElementById(id);
const fmt = (n, d = 0) => (n === null || n === undefined || Number.isNaN(n))
  ? "—" : Number(n).toLocaleString(undefined, { minimumFractionDigits: d, maximumFractionDigits: d });

function pill(el, ok, text) {
  el.textContent = text;
  el.classList.remove("ok", "bad");
  el.classList.add(ok ? "ok" : "bad");
}

async function getJSON(url) {
  const res = await fetch(url, { headers: { Accept: "application/json" } });
  if (!res.ok) throw new Error(`${url} -> ${res.status}`);
  return res.json();
}

/* ---------- health ---------- */
async function health() {
  try {
    const h = await getJSON("/api/health");
    const cg = h.coingecko || {};
    pill($("pill-cg"), !!cg.ok, `CoinGecko ${cg.tier}${cg.key_present ? "" : " (no key)"}`);
    pill($("pill-rpc"), !!h.solana_rpc?.ok, "Solana RPC");
    $("pill-slot").textContent = h.solana_rpc?.slot ? `slot ${fmt(h.solana_rpc.slot)}` : "slot —";
  } catch (e) {
    pill($("pill-cg"), false, "CoinGecko unreachable");
    pill($("pill-rpc"), false, "RPC unreachable");
  }
}

/* ---------- networks ---------- */
async function loadNetworks() {
  try {
    const d = await getJSON("/api/networks");
    const sel = $("network");
    sel.innerHTML = "";
    (d.networks || []).forEach((n) => {
      const opt = document.createElement("option");
      opt.value = n.id;
      opt.textContent = `${n.label}${n.id === "solana" ? " · primary" : ""}`;
      sel.appendChild(opt);
    });
  } catch (e) {
    console.error(e);
  }
}

/* ---------- scan ---------- */
function badge(state) {
  const cls = state === "persistent" ? "persistent" : state === "fragile" ? "fragile"
    : state === "one-block" ? "one-block" : "";
  return `<span class="badge ${cls}">${state}</span>`;
}

function renderScan(data) {
  $("s-venues").textContent = fmt(data.venues);
  $("s-pools").textContent = fmt(data.pools);
  $("s-pairs").textContent = fmt(data.pairs_multi_venue);
  $("s-ghost").textContent = fmt(data.ghost_pools);
  const exec = (data.opportunities || []).filter((o) => o.executable).length;
  $("s-exec").textContent = fmt(exec);
  $("scan-meta").textContent =
    `${data.network} · ${data.took_s}s · scan #${data.scan_id} · ${data.scans_recorded} snapshots stored`;

  const body = $("spread-body");
  const rows = (data.opportunities || []).slice(0, 40);
  if (!rows.length) {
    body.innerHTML = `<tr><td colspan="10" class="empty">No cross-venue pairs survived the ghost filter on this network right now.</td></tr>`;
    return;
  }
  body.innerHTML = rows.map((o) => {
    const netCls = o.net_bp > 0 ? "pos" : "neg";
    return `<tr>
      <td>${o.pair}</td>
      <td class="dim">${o.buy_dex}</td>
      <td class="dim">${o.sell_dex}</td>
      <td class="num">$${fmt(o.size_usd)}</td>
      <td class="num ${o.gross_bp > 0 ? "pos" : "neg"}">${fmt(o.gross_bp, 1)}</td>
      <td class="num dim">${fmt(o.fee_bp, 0)}</td>
      <td class="num dim">${fmt(o.impact_bp, 1)}</td>
      <td class="num ${netCls}">${fmt(o.net_bp, 1)}</td>
      <td class="num ${netCls}">${fmt(o.net_usd, 2)}</td>
      <td>${badge(o.persistence ? o.persistence.state : "n/a")}${o.net_bp > 0 ? ' <span class="badge fragile">verify quote</span>' : ""}</td>
    </tr>`;
  }).join("");
}

async function runScan() {
  const btn = $("scan");
  btn.disabled = true;
  btn.textContent = "Scanning…";
  try {
    const network = $("network").value || "solana";
    const size = $("size").value || "2500";
    const data = await getJSON(`/api/scan?network=${encodeURIComponent(network)}&sizes=500,${size},10000`);
    renderScan(data);
  } catch (e) {
    $("spread-body").innerHTML = `<tr><td colspan="10" class="empty">Scan failed: ${e.message}</td></tr>`;
  } finally {
    btn.disabled = false;
    btn.textContent = "Run scan";
  }
}

/* ---------- long-tail lab ---------- */
async function runLab() {
  const panel = $("lab-panel");
  panel.hidden = false;
  const body = $("lab-body");
  body.innerHTML = `<tr><td colspan="8" class="empty">Scanning six networks…</td></tr>`;
  try {
    const size = $("size").value || "2500";
    const d = await getJSON(`/api/lab?size=${size}`);
    body.innerHTML = (d.networks || []).map((n) => {
      if (n.error) {
        return `<tr><td>${n.label}</td><td colspan="7" class="dim">error: ${n.error}</td></tr>`;
      }
      const verdict = n.executable ? `<span class="badge persistent">executable</span>`
        : `<span class="badge one-block">no net edge</span>`;
      return `<tr>
        <td>${n.label}</td>
        <td class="num">${fmt(n.venues)}</td>
        <td class="num">${fmt(n.pools)}</td>
        <td class="num dim">${fmt(n.ghost_pools)}</td>
        <td class="dim">${n.best_pair || "—"}</td>
        <td class="num ${n.best_net_bp > 0 ? "pos" : "neg"}">${fmt(n.best_net_bp, 1)}</td>
        <td class="num">${fmt(n.best_net_usd, 2)}</td>
        <td>${verdict}</td>
      </tr>`;
    }).join("");
  } catch (e) {
    body.innerHTML = `<tr><td colspan="8" class="empty">Lab failed: ${e.message}</td></tr>`;
  }
}

/* ---------- wallet ---------- */
async function runWallet() {
  const address = $("wallet-input").value.trim();
  const out = $("wallet-result");
  if (!address) { out.innerHTML = `<p class="dim">Paste a wallet address first.</p>`; return; }
  out.innerHTML = `<p class="dim">Reading recent transactions and pool OHLCV…</p>`;
  try {
    const d = await getJSON(`/api/wallet?address=${encodeURIComponent(address)}&limit=8`);
    if (d.error) { out.innerHTML = `<p class="neg">${d.error}</p>`; return; }
    const rows = (d.trades || []).map((t) => `
      <tr>
        <td>${t.age_min}m ago</td>
        <td class="num">$${fmt(t.notional_usd, 2)}</td>
        <td class="num ${t.slippage_bp > 0 ? "neg" : "pos"}">${fmt(t.slippage_bp, 1)} bp</td>
        <td class="num ${t.slippage_usd > 0 ? "neg" : "pos"}">$${fmt(t.slippage_usd, 2)}</td>
        <td class="dim">${t.reference_source}${t.approximate ? " · approx" : ""}${t.quality === "suspect" ? ' <span class="badge one-block">suspect ref</span>' : ""}</td>
      </tr>`).join("");
    out.innerHTML = `
      <dl class="kv">
        <dt>Swaps scored</dt><dd>${fmt(d.swaps_scored)} of ${fmt(d.transactions_scanned)} txs</dd>
        <dt>Notional</dt><dd>$${fmt(d.notional_usd, 2)}</dd>
        <dt>Weighted slippage</dt><dd class="${d.weighted_slippage_bp > 0 ? "neg" : "pos"}">${fmt(d.weighted_slippage_bp, 1)} bp</dd>
        <dt>Hidden cost</dt><dd>$${fmt(d.hidden_slippage_usd, 2)}</dd>
      </dl>
      ${rows ? `<div class="table-wrap"><table><thead><tr><th>When</th><th class="num">Notional</th><th class="num">Slippage</th><th class="num">USD</th><th>Reference</th></tr></thead><tbody>${rows}</tbody></table></div>` : `<p class="dim">No two-legged swaps found in the recent history.</p>`}
      <p class="fine">${d.method || ""}</p>`;
  } catch (e) {
    out.innerHTML = `<p class="neg">Audit failed: ${e.message}</p>`;
  }
}

/* ---------- safety ---------- */
async function runSafety() {
  const mint = $("mint-input").value.trim();
  const out = $("mint-result");
  if (!mint) { out.innerHTML = `<p class="dim">Paste a mint address first.</p>`; return; }
  out.innerHTML = `<p class="dim">Querying Solana Mainnet RPC…</p>`;
  try {
    const d = await getJSON(`/api/safety?mint=${encodeURIComponent(mint)}`);
    if (d.error) { out.innerHTML = `<p class="neg">${d.error}</p>`; return; }
    const okMint = d.mint_authority_revoked;
    const okFreeze = d.freeze_authority_revoked;
    out.innerHTML = `
      <dl class="kv">
        <dt>Found</dt><dd>${d.found ? "yes" : "no account at this address"}</dd>
        <dt>Owner program</dt><dd>${d.owner_program || "—"}</dd>
        <dt>Decimals</dt><dd>${fmt(d.decimals)}</dd>
        <dt>Supply</dt><dd>${d.supply_ui || "—"}</dd>
        <dt>Mint authority</dt><dd class="${okMint ? "pos" : "neg"}">${d.mint_authority || "revoked"}</dd>
        <dt>Freeze authority</dt><dd class="${okFreeze ? "pos" : "neg"}">${d.freeze_authority || "revoked"}</dd>
        <dt>Slot</dt><dd>${fmt(d.slot)}</dd>
      </dl>`;
  } catch (e) {
    out.innerHTML = `<p class="neg">RPC failed: ${e.message}</p>`;
  }
}

/* ---------- boot ---------- */
$("scan").addEventListener("click", runScan);
$("lab").addEventListener("click", runLab);
$("wallet-run").addEventListener("click", runWallet);
$("mint-run").addEventListener("click", runSafety);
$("network").addEventListener("change", runScan);

(async function boot() {
  await loadNetworks();
  await health();
  await runScan();
  setInterval(health, 30000);
})();
