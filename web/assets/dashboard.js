"use strict";

const scanButton = document.getElementById("scan-button");
const scanButtonLabel = document.getElementById("scan-button-label");
const scanFeedback = document.getElementById("scan-feedback");
const connectionState = document.getElementById("connection-state");
const candidateRows = document.getElementById("candidate-rows");
const candidateEmpty = document.getElementById("candidate-empty");
const rejectionList = document.getElementById("rejection-list");
const historyChart = document.getElementById("history-chart");

const compactNumber = new Intl.NumberFormat(undefined, {
  notation: "compact",
  maximumFractionDigits: 2,
});
const priceNumber = new Intl.NumberFormat(undefined, {
  maximumSignificantDigits: 6,
});
const moneyNumber = new Intl.NumberFormat(undefined, {
  style: "currency",
  currency: "USD",
  maximumFractionDigits: 2,
});

function setText(id, value) {
  document.getElementById(id).textContent = value;
}

function formatCount(value) {
  return Number.isFinite(Number(value)) ? compactNumber.format(Number(value)) : "--";
}

function formatMoney(value) {
  return Number.isFinite(Number(value)) ? moneyNumber.format(Number(value)) : "--";
}

function formatPrice(value) {
  return Number.isFinite(Number(value)) ? `$${priceNumber.format(Number(value))}` : "--";
}

function formatAge(value) {
  if (!Number.isFinite(Number(value))) return "--";
  const minutes = Number(value);
  if (minutes >= 1440) return `${(minutes / 1440).toFixed(1)} d`;
  if (minutes >= 60) return `${(minutes / 60).toFixed(1)} h`;
  return `${Math.round(minutes)} min`;
}

function formatTimestamp(value) {
  if (!value) return "No scan yet";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "Time unavailable" : date.toLocaleString();
}

function renderCandidates(report) {
  candidateRows.replaceChildren();
  const candidates = report?.candidates ?? [];
  candidateEmpty.classList.toggle("is-visible", candidates.length === 0);

  for (const candidate of candidates) {
    const row = document.createElement("tr");
    const assetCell = document.createElement("td");
    const ticker = document.createElement("span");
    const address = document.createElement("span");
    ticker.className = "asset-primary";
    ticker.textContent = candidate.ticker || candidate.name || "Unknown asset";
    address.className = "asset-secondary";
    address.textContent = candidate.address || "Address unavailable";
    assetCell.append(ticker, address);

    const networkCell = document.createElement("td");
    const network = document.createElement("span");
    network.className = "network-pill";
    network.textContent = candidate.network || "unknown";
    networkCell.append(network);

    const priceCell = document.createElement("td");
    priceCell.textContent = formatPrice(candidate.price_usd);
    const liquidityCell = document.createElement("td");
    liquidityCell.textContent = formatMoney(candidate.liquidity_usd);
    const volumeCell = document.createElement("td");
    volumeCell.textContent = formatMoney(candidate.volume_24h_usd);
    const ageCell = document.createElement("td");
    ageCell.textContent = formatAge(candidate.age_minutes);

    row.append(assetCell, networkCell, priceCell, liquidityCell, volumeCell, ageCell);
    candidateRows.append(row);
  }
}

function renderRejections(report) {
  rejectionList.replaceChildren();
  const entries = Object.entries(report?.rejected_counts ?? {})
    .sort((left, right) => right[1] - left[1])
    .slice(0, 7);

  if (entries.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty-copy";
    empty.textContent = report ? "No pools were rejected by the market filters." : "Run a scan to see the filter breakdown.";
    rejectionList.append(empty);
    return;
  }

  const maximum = Math.max(...entries.map(([, count]) => Number(count)), 1);
  for (const [reason, count] of entries) {
    const row = document.createElement("div");
    row.className = "reason-row";
    const label = document.createElement("span");
    label.className = "reason-label";
    label.textContent = reason.replaceAll("_", " ");
    const track = document.createElement("span");
    track.className = "reason-track";
    const fill = document.createElement("span");
    fill.className = "reason-fill";
    fill.style.width = `${Math.max(3, (Number(count) / maximum) * 100)}%`;
    track.append(fill);
    const amount = document.createElement("span");
    amount.className = "reason-count";
    amount.textContent = formatCount(count);
    row.append(label, track, amount);
    rejectionList.append(row);
  }
}

function renderHistory(history) {
  historyChart.replaceChildren();
  if (!history.length) {
    const empty = document.createElement("p");
    empty.className = "empty-copy";
    empty.textContent = "Recent scans will appear here.";
    historyChart.append(empty);
    return;
  }

  const maximum = Math.max(...history.map((entry) => entry.market_filter_pass_count), 1);
  history.forEach((entry, index) => {
    const column = document.createElement("div");
    column.className = "history-column";
    column.title = `${formatTimestamp(entry.scanned_at)}: ${entry.market_filter_pass_count} filter hits`;
    column.setAttribute(
      "aria-label",
      `Scan ${index + 1}: ${entry.market_filter_pass_count} market-filter hits`,
    );
    const bar = document.createElement("span");
    bar.className = "history-bar";
    bar.style.height = `${Math.max(3, (entry.market_filter_pass_count / maximum) * 100)}%`;
    const label = document.createElement("span");
    label.className = "history-index";
    label.textContent = String(index + 1).padStart(2, "0");
    column.append(bar, label);
    historyChart.append(column);
  });
}

function renderStatus(status) {
  const report = status.report;
  connectionState.dataset.state = "online";
  document.getElementById("connection-label").textContent = "LOCAL / CONNECTED";
  scanButton.disabled = Boolean(status.scanning);
  scanButtonLabel.textContent = status.scanning ? "Scan in progress" : "Run market scan";

  if (status.last_error) {
    scanFeedback.dataset.state = "error";
    scanFeedback.textContent = status.last_error;
  } else if (status.scanning) {
    scanFeedback.dataset.state = "";
    scanFeedback.textContent = "Fetching public pool data...";
  } else if (status.last_scan_at) {
    scanFeedback.dataset.state = "success";
    scanFeedback.textContent = "Latest scan complete.";
  } else {
    scanFeedback.dataset.state = "";
    scanFeedback.textContent = "Ready when you are.";
  }

  setText("last-scan", formatTimestamp(status.last_scan_at));
  setText("metric-fetched", report ? formatCount(report.fetched_pool_count) : "--");
  setText("metric-normalized", report ? formatCount(report.normalized_pool_count) : "--");
  setText(
    "metric-passed",
    report ? formatCount(report.market_filter_pass_count) : "--",
  );
  setText(
    "metric-failures",
    report ? formatCount(report.provider_failure_count) : "--",
  );
  setText(
    "metric-failure-note",
    report?.provider_failure_count ? "Check connection / provider" : "Latest cycle",
  );
  setText(
    "reported-count",
    `${report?.reported_count ?? 0} REPORTED`,
  );
  const passRate =
    report && report.normalized_pool_count > 0
      ? (100 * report.market_filter_pass_count) / report.normalized_pool_count
      : null;
  setText("pass-rate", passRate === null ? "PASS RATE --" : `PASS RATE ${passRate.toFixed(1)}%`);

  renderRejections(report);
  renderCandidates(report);
  renderHistory(status.history ?? []);
}

async function refreshStatus() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw new Error(`Dashboard status returned HTTP ${response.status}`);
    renderStatus(await response.json());
  } catch (error) {
    connectionState.dataset.state = "error";
    document.getElementById("connection-label").textContent = "API UNAVAILABLE";
    scanFeedback.dataset.state = "error";
    scanFeedback.textContent = error.message;
    scanButton.disabled = true;
  }
}

scanButton.addEventListener("click", async () => {
  scanButton.disabled = true;
  scanButtonLabel.textContent = "Scanning...";
  scanFeedback.dataset.state = "";
  scanFeedback.textContent = "Reading public pool data and applying filters...";
  try {
    const response = await fetch("/api/scan", {
      method: "POST",
      headers: { Accept: "application/json" },
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.error || `Scan returned HTTP ${response.status}`);
    renderStatus(body);
  } catch (error) {
    scanFeedback.dataset.state = "error";
    scanFeedback.textContent = error.message;
    await refreshStatus();
  } finally {
    scanButton.disabled = false;
    scanButtonLabel.textContent = "Run market scan";
  }
});

refreshStatus();
window.setInterval(refreshStatus, 8000);

/* ------------------------------------------------------------------ */
/* Desk control room                                                   */
/* ------------------------------------------------------------------ */

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatSigned(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return "--";
  const text = moneyNumber.format(Math.abs(number));
  return number < 0 ? `-${text}` : `+${text}`;
}

function formatClock(epochSeconds) {
  if (!epochSeconds) return "--";
  return new Date(epochSeconds * 1000).toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatDuration(seconds) {
  const total = Number(seconds);
  if (!Number.isFinite(total)) return "--";
  if (total >= 3600) return `${(total / 3600).toFixed(1)} h`;
  if (total >= 60) return `${Math.round(total / 60)} min`;
  return `${Math.round(total)} s`;
}

function shortAddress(address) {
  if (!address) return "--";
  return address.length > 14 ? `${address.slice(0, 6)}...${address.slice(-4)}` : address;
}

function tone(node, value) {
  node.classList.remove("is-positive", "is-negative");
  if (value > 0) node.classList.add("is-positive");
  if (value < 0) node.classList.add("is-negative");
}

function fillTable(bodyId, emptyId, rows, build, emptyIsRow) {
  const body = document.getElementById(bodyId);
  const empty = document.getElementById(emptyId);
  body.replaceChildren();
  empty.classList.toggle("is-visible", rows.length === 0);
  if (emptyIsRow) empty.style.display = rows.length === 0 ? "block" : "none";
  for (const row of rows) body.append(build(row));
}

function cell(content, className) {
  const td = document.createElement("td");
  if (className) td.className = className;
  if (content instanceof Node) td.append(content);
  else td.textContent = content;
  return td;
}

function assetCell(ticker, network, address) {
  const wrap = document.createDocumentFragment();
  wrap.append(el("span", "asset-primary", ticker || "Unknown"));
  wrap.append(el("span", "asset-secondary", `${network || ""} ${shortAddress(address)}`.trim()));
  return cell(wrap);
}

function renderBanner(desk, readiness) {
  const banner = document.getElementById("desk-banner");
  const pill = document.getElementById("desk-pill");
  const title = document.getElementById("banner-title");
  const detail = document.getElementById("banner-detail");

  let state = "idle";
  let headline = "Desk is not running";
  let note = "Start it with: python main.py --paper";
  let pillText = "DESK OFFLINE";

  if (!desk.db_exists) {
    headline = "No desk database yet";
    note = `Nothing found at ${desk.db_path}. Start the desk once to create it.`;
  } else if (desk.breaker?.frozen) {
    state = "error";
    headline = "Desk frozen by circuit breaker";
    note = `Reason: ${desk.breaker.reason || "drawdown"}. Clear with: python main.py --reset-freeze`;
    pillText = "FROZEN";
  } else if (desk.desk?.running) {
    const components = desk.desk.status?.components ?? {};
    const missing = Object.entries(components)
      .filter(([, wired]) => !wired)
      .map(([name]) => name.replaceAll("_", " "));
    if (missing.length) {
      state = "warn";
      headline = "Desk running, but it cannot enter trades";
      note = `Not wired: ${missing.join(", ")}. Missing stages fail closed.`;
      pillText = "RUNNING / NO ENTRIES";
    } else {
      state = "ok";
      headline = "Desk running";
      note = `Last scan ${formatDuration(desk.desk.last_scan_age_seconds)} ago.`;
      pillText = "RUNNING";
    }
  } else if (desk.desk?.last_scan) {
    headline = "Desk stopped";
    note = `Last scan ${formatDuration(desk.desk.last_scan_age_seconds)} ago.`;
  }

  banner.dataset.state = state;
  pill.dataset.state = state;
  pill.textContent = pillText;
  title.textContent = headline;
  detail.textContent = note;
}

function renderMetrics(desk, limits) {
  const equity = desk.equity ?? [];
  const latest = equity.length ? equity[equity.length - 1].equity_usd : limits.starting_bankroll_usd;
  setText("m-equity", formatMoney(latest));
  setText(
    "m-equity-foot",
    equity.length ? `Start ${formatMoney(limits.starting_bankroll_usd)}` : "Starting bankroll (no snapshots yet)",
  );

  const windowStart = (desk.now ?? 0) - 86400;
  const recent = equity.filter((point) => point.ts >= windowStart).map((p) => p.equity_usd);
  const peak = recent.length ? Math.max(...recent) : latest;
  const drawdown = peak > 0 ? ((peak - latest) / peak) * 100 : 0;
  setText("m-drawdown", `${drawdown.toFixed(2)}%`);
  setText("m-drawdown-foot", `Freeze at ${limits.breaker_drawdown_pct}%`);
  const drawdownNode = document.getElementById("m-drawdown");
  drawdownNode.classList.toggle("is-negative", drawdown >= limits.breaker_drawdown_pct * 0.6);

  const stats = desk.trade_stats ?? { count: 0, wins: 0, losses: 0, pnl_usd: 0 };
  setText("m-pnl", stats.count ? formatSigned(stats.pnl_usd) : "--");
  tone(document.getElementById("m-pnl"), stats.pnl_usd);
  setText("m-pnl-foot", `${stats.count} closed trade${stats.count === 1 ? "" : "s"}`);
  setText("m-winrate", stats.count ? `${Math.round((100 * stats.wins) / stats.count)}%` : "--");
  setText("m-winrate-foot", `${stats.wins} win / ${stats.losses} loss`);
}

function renderEquity(equity) {
  const chart = document.getElementById("equity-chart");
  chart.replaceChildren();
  if (equity.length < 2) {
    chart.append(el("p", "empty-copy", "Equity snapshots appear once the desk is running."));
    setText("equity-tag", "NO DATA");
    return;
  }
  const values = equity.map((p) => p.equity_usd);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const width = 600;
  const height = 150;
  const points = equity
    .map((p, i) => {
      const x = (i / (equity.length - 1)) * width;
      const y = height - 8 - ((p.equity_usd - min) / span) * (height - 16);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Equity over time");
  const area = document.createElementNS(ns, "polygon");
  area.setAttribute("points", `0,${height} ${points} ${width},${height}`);
  area.setAttribute("class", "equity-area");
  const line = document.createElementNS(ns, "polyline");
  line.setAttribute("points", points);
  line.setAttribute("class", "equity-line");
  svg.append(area, line);
  chart.append(svg);
  setText("equity-tag", `${formatMoney(min)} - ${formatMoney(max)}`);
}

function renderPosition(position) {
  const body = document.getElementById("position-body");
  body.replaceChildren();
  if (!position) {
    setText("position-tag", "FLAT");
    body.append(el("p", "empty-copy", "No open position. The desk holds at most one at a time."));
    return;
  }
  setText("position-tag", String(position.stage || "OPEN").replaceAll("_", " "));
  const grid = el("dl", "kv-grid kv-compact");
  const rows = [
    ["Asset", `${position.ticker} (${position.network})`],
    ["Size", formatMoney(position.size_usd)],
    ["Entry", formatPrice(position.entry_price)],
    ["Peak", formatPrice(position.peak_price)],
    ["Trailing stop", formatPrice(position.trailing_stop_price)],
    ["Realized so far", formatMoney(position.realized_usd)],
    ["Opened", formatClock(position.opened_at)],
    ["Mode", position.is_paper ? "paper" : "LIVE"],
  ];
  for (const [key, value] of rows) {
    grid.append(el("dt", "", key), el("dd", "", value));
  }
  body.append(grid);
}

function renderTrades(desk) {
  const trades = desk.trades ?? [];
  setText("trades-tag", `${desk.trade_stats?.count ?? 0} TRADES`);
  fillTable("trade-rows", "trades-empty", trades, (t) => {
    const row = document.createElement("tr");
    const pnl = cell(`${formatSigned(t.pnl_usd)} (${Number(t.pnl_percent).toFixed(1)}%)`);
    tone(pnl, t.pnl_usd);
    row.append(
      assetCell(t.ticker, t.network, t.token_address),
      cell(formatClock(t.closed_at)),
      cell(formatPrice(t.entry_price)),
      cell(formatPrice(t.exit_price)),
      cell(formatMoney(t.size_usd)),
      pnl,
      cell(formatDuration(t.holding_seconds)),
      cell(String(t.exit_reason || "").replaceAll("_", " ")),
    );
    return row;
  });
}

function renderFunnel(desk) {
  const list = document.getElementById("funnel-list");
  list.replaceChildren();
  const entries = desk.funnel ?? [];
  setText("funnel-tag", `${entries.reduce((sum, e) => sum + e.n, 0)} DECISIONS`);
  if (!entries.length) {
    list.append(el("p", "empty-copy", "No pipeline decisions recorded yet."));
    return;
  }
  const maximum = Math.max(...entries.map((e) => e.n), 1);
  for (const entry of entries.slice(0, 10)) {
    const row = el("div", "reason-row");
    row.append(el("span", "reason-label", `${entry.stage} / ${entry.outcome}`));
    const track = el("span", "reason-track");
    const fill = el("span", "reason-fill");
    fill.style.width = `${Math.max(3, (entry.n / maximum) * 100)}%`;
    track.append(fill);
    row.append(track, el("span", "reason-count", formatCount(entry.n)));
    list.append(row);
  }
}

function renderLastScan(desk) {
  const body = document.getElementById("lastscan-body");
  body.replaceChildren();
  const last = desk.desk?.last_scan;
  if (!last) {
    setText("lastscan-tag", "--");
    body.append(el("p", "empty-copy", "The desk has not completed a scan yet."));
    return;
  }
  setText("lastscan-tag", `${formatDuration(desk.desk.last_scan_age_seconds)} AGO`);
  const grid = el("dl", "kv-grid kv-compact");
  grid.append(el("dt", "", "Outcome"), el("dd", "", String(last.summary?.status ?? "completed").replaceAll("_", " ")));
  if (last.summary?.reason) grid.append(el("dt", "", "Reason"), el("dd", "", String(last.summary.reason)));
  grid.append(el("dt", "", "Selected"), el("dd", "", last.selected ? shortAddress(last.selected) : "none"));
  grid.append(el("dt", "", "At"), el("dd", "", formatClock(last.ts)));
  body.append(grid);
}

function renderBench(desk) {
  const bench = desk.bench ?? { counts: {}, recent: [] };
  const total = Object.values(bench.counts).reduce((sum, n) => sum + n, 0);
  setText("bench-tag", `${total} ACTIVE`);
  const counts = document.getElementById("bench-counts");
  counts.replaceChildren();
  for (const [category, n] of Object.entries(bench.counts)) {
    counts.append(el("span", `tier-pill tier-${category}`, `${category} ${n}`));
  }
  const body = document.getElementById("bench-rows");
  body.replaceChildren();
  document.getElementById("bench-empty").style.display = bench.recent.length ? "none" : "block";
  for (const item of bench.recent) {
    const row = document.createElement("tr");
    row.append(
      assetCell(item.ticker, item.network, item.token_address),
      cell(String(item.reason || "").replaceAll("_", " ")),
      cell(item.category),
      cell(item.until_timestamp > 4e9 ? "permanent" : formatClock(item.until_timestamp)),
    );
    body.append(row);
  }
}

function renderDecisions(desk) {
  const decisions = desk.decisions ?? [];
  setText("decisions-tag", String(decisions.length));
  const body = document.getElementById("decision-rows");
  body.replaceChildren();
  document.getElementById("decisions-empty").style.display = decisions.length ? "none" : "block";
  for (const d of decisions) {
    const row = document.createElement("tr");
    row.append(
      cell(formatClock(d.ts)),
      assetCell(d.ticker, d.network, d.token_address),
      cell(d.stage),
      cell(d.outcome),
      cell(String(d.reason || "").replaceAll("_", " ")),
    );
    body.append(row);
  }
}

function renderChecks(listId, tagId, items) {
  const list = document.getElementById(listId);
  list.replaceChildren();
  let good = 0;
  for (const item of items) {
    if (item.state === "ok") good += 1;
    const li = el("li", "check-item");
    li.dataset.state = item.state;
    li.append(el("span", "check-dot"), el("span", "check-name", item.name), el("span", "check-detail", item.detail));
    list.append(li);
  }
  setText(tagId, `${good} / ${items.length} OK`);
}

function renderSystem(payload) {
  const { desk, readiness, limits } = payload;
  renderChecks("readiness-list", "readiness-tag", readiness);

  const components = desk.desk?.status?.components;
  const componentItems = components
    ? Object.entries(components).map(([name, wired]) => ({
        name: name.replaceAll("_", " "),
        state: wired ? "ok" : "missing",
        detail: wired ? "wired" : "not wired",
      }))
    : [{ name: "desk", state: "warn", detail: "desk has not reported yet - start it first" }];
  renderChecks("components-list", "components-tag", componentItems);

  setText("schema-tag", desk.db_exists ? `DB SCHEMA v${desk.schema_version}` : "NO DB");
  const grid = document.getElementById("limits-grid");
  grid.replaceChildren();
  const rows = [
    ["Networks", limits.networks.join(", ")],
    ["Scan interval", `${limits.scan_interval_seconds} s`],
    ["Starting bankroll", formatMoney(limits.starting_bankroll_usd)],
    ["Position size", `${limits.position_size_pct}% of bankroll`],
    ["Max / min position", `${formatMoney(limits.max_position_usd)} / ${formatMoney(limits.min_position_usd)}`],
    ["Initial stop", `-${limits.initial_stop_pct}%`],
    ["Time stop", `${limits.time_stop_minutes} min`],
    ["Min composite score", String(limits.min_composite)],
    ["Breaker: losses", `${limits.breaker_consecutive_losses} in a row`],
    ["Breaker: drawdown", `${limits.breaker_drawdown_pct}% / 24h`],
    ["Min liquidity", formatMoney(limits.filters.liquidity_usd_min)],
    ["Min 24h volume", formatMoney(limits.filters.volume_24h_usd_min)],
    ["Min 24h tx count", String(limits.filters.tx_count_24h_min)],
  ];
  for (const [key, value] of rows) {
    const wrap = el("div", "kv-item");
    wrap.append(el("dt", "", key), el("dd", "", value));
    grid.append(wrap);
  }
}

function renderOverview(payload) {
  const { desk, readiness, limits } = payload;
  const modeBadge = document.getElementById("mode-badge");
  modeBadge.dataset.live = limits.paper_trading ? "false" : "true";
  setText("mode-label", limits.paper_trading ? "PAPER" : "LIVE - REAL FUNDS");

  renderBanner(desk, readiness);
  renderMetrics(desk, limits);
  renderEquity(desk.equity ?? []);
  renderPosition(desk.position);
  renderTrades(desk);
  renderFunnel(desk);
  renderLastScan(desk);
  renderBench(desk);
  renderDecisions(desk);
  renderSystem(payload);
}

async function refreshOverview() {
  try {
    const response = await fetch("/api/overview", { cache: "no-store" });
    if (!response.ok) throw new Error(`Overview returned HTTP ${response.status}`);
    renderOverview(await response.json());
  } catch (error) {
    connectionState.dataset.state = "error";
    document.getElementById("connection-label").textContent = "API UNAVAILABLE";
    setText("banner-title", "Dashboard cannot reach its API");
    setText("banner-detail", error.message);
  }
}

function activateTab(name) {
  for (const tab of document.querySelectorAll(".tab")) {
    tab.classList.toggle("is-active", tab.dataset.tab === name);
  }
  for (const panel of document.querySelectorAll(".tab-panel")) {
    panel.classList.toggle("is-active", panel.id === `tab-${name}`);
  }
  if (window.location.hash !== `#${name}`) history.replaceState(null, "", `#${name}`);
}

document.getElementById("tabs").addEventListener("click", (event) => {
  const tab = event.target.closest(".tab");
  if (tab) activateTab(tab.dataset.tab);
});

const initialTab = window.location.hash.slice(1);
if (document.getElementById(`tab-${initialTab}`)) activateTab(initialTab);

refreshOverview();
window.setInterval(refreshOverview, 5000);
