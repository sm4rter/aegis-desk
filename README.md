# AEGIS Desk — read-only paper scanner

The scanner reads public GeckoTerminal new-pool data and reports pools that pass the configured
market-data filters. It runs in paper mode, does not load wallet or LLM credentials, and never
signs or broadcasts transactions. It does not perform contract-security, social, or LLM review,
so a reported pool is not a trade recommendation.

## Browser dashboard

Start the local dashboard:

```bash
./.venv/bin/python main.py dashboard
```

Open <http://127.0.0.1:8765>, then choose **Run market scan**. The dashboard shows the latest
scan, rejection breakdown, recent scan history, and market-filter matches. Results stay in memory
until the dashboard process stops. The server binds to localhost and adds no new dependencies.

## Command-line scanner

Run continuously:

```bash
./.venv/bin/python main.py run
```

Run one scan cycle and exit:

```bash
./.venv/bin/python main.py run --once
```

The scanner makes read-only public API requests. Press Ctrl+C to stop the continuous scan.
