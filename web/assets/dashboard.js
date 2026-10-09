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
