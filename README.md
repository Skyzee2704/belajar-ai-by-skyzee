# Belajar AI by Skyzee

**English** | [Bahasa Indonesia](./README%28ID%29.md)

**[www.belajar-ai.tech](https://www.belajar-ai.tech)** | [Telegram @BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | [GitHub](https://github.com/Skyzee2704/belajar-ai-by-skyzee)

Find an AI tool for a task, see when to use it, and open the original project. Browse on the web or start the Telegram bot to explore in chat and launch the Mini App.

The app starts in Indonesian. Switch to English at any time. Your browser remembers your choice.

## Explore the catalog

- **91 resources across 11 categories** - Search repositories and agent skills, filter by topic, and save favorites on your device.
- **41 prompt themes in 7 groups** - Customize prompts for tasks such as product photography, short films, and document analysis.
- **3 tutorials** - Follow guides to Muse registration, the Muse token offer, and Chrome DevTools Protocol.
- **8 marketplaces** - Compare places to publish digital products and follow links to each platform.

The web app and bot read the same [catalog data](./app/lib/data.json). The [Indonesian catalog archive](./ORIGINAL-REPOS-CATALOG.md) uses an earlier category structure.

## Local preview

From the repository root, use Node.js 22, npm, and Python 3.12. In PowerShell, run

```powershell
npm ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm run preview:local
```

Open <http://127.0.0.1:3010>. The simulator runs without live Telegram, Privy, or PostgreSQL credentials. On macOS or Linux, use `.venv/bin/python` for pip and run `.venv/bin/python preview.py` for the last step.

## Checks and deployment

```powershell
node --test catalog.test.mjs
.venv\Scripts\python.exe -m unittest test_catalog_v2
npm run build
```

1. For an authorized deployment, import the repository root into Vercel. Keep the [routing configuration](./vercel.json) so Next.js serves the interface and [the Python function](./api/index.py) handles API requests and Telegram updates.
2. Use [the environment template](./.env.example) to configure Neon PostgreSQL, Privy email login, Telegram, and access settings in Vercel. Keep secrets server-side and out of Git. Leave local preview disabled.
3. Check `/health`, then register the bot webhook at `/api/telegram/webhook` on the deployed HTTPS domain with the matching webhook secret. Test web login and launch the Mini App from Telegram.

## Reports and license

Report bugs with steps to reproduce in [GitHub Issues](https://github.com/Skyzee2704/belajar-ai-by-skyzee/issues). Send sensitive reports privately to [Skyzee](https://x.com/SkyzeeReal).

This source-available project is governed by the [PolyForm Strict License 1.0.0](./LICENSE). Linked projects retain their own licenses.
