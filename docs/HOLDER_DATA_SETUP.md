# Holder data setup

The holder check needs a **complete** list of token holders. The free RPC only returns the 20 largest accounts, which can't prove the distribution. Until a complete source is configured, every token fails the holder check, so the scanner never selects a candidate. This is intentional.

## What you need

One data account that covers **Solana, Base, and BSC**. Holder data is needed on all three chains, and mixing vendors is possible but adds setup work.

### Option A: Moralis (recommended to try first)

- **Why:** a single account can cover Solana and EVM chains, including Base and BSC.
- **Open an account:** <https://admin.moralis.io/> (sign up, then create a project).
- **Create a key:** in the project, open the API keys section and create a key.
- **Confirm before relying on it:**
  - The plan includes the token-holder endpoints for Solana and for ERC-20 tokens on Base and BSC.
  - The holder list is paginated, so the full list can be read. A top-N response is not enough.
  - Compute-unit limits are enough for the scan volume. Holder results are cached for 120 seconds (`filters.holders.cache_seconds`).

### Option B: Helius for Solana, plus one EVM provider

- **Solana:** <https://www.helius.dev> (sign up, then create an API key in the dashboard). The `getTokenAccounts` method filtered by mint can list all holders with pagination.
- **EVM (Base and BSC):** one provider that offers a full holder list for both chains. GoldRush is one candidate: <https://goldrush.dev/platform>. Check its plan first, because it may be paid only.

I have **not** verified current prices or exact endpoint paths for either option. I'll confirm them against the vendor's documentation and a live call once you have a key.

## Where the key goes

Don't paste the key into chat, and don't commit it. The repo already ignores `.env`.

Set the key in the shell that runs the app. The app doesn't read `.env` files yet.

```bash
export HOLDERS_API_KEY="your-key-here"
# Only if the provider needs a custom base URL:
export HOLDERS_API_URL="https://provider.example.com"
```

`config.yaml` reads these variables into `security.holders_api_key` and `security.holders_api_url`. The repo ignores `.env` files, so a `.env` file wouldn't be committed, but it wouldn't be loaded either.

## Checklist

1. Create the account, then create a **read-only** API key. No wallet key is needed.
2. Confirm the plan covers full holder lists on Solana, Base, and BSC.
3. Set `HOLDERS_API_KEY` in your environment, following the steps above.
4. Send me the provider name. If it has a custom endpoint, include the base URL. Don't include the key.

After that I'll implement the holder adapter, verify it with live calls against a known token, and re-run the scan on live data.
