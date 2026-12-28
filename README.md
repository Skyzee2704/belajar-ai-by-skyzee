<div align="center">

<a href="https://www.belajar-ai.tech">
  <img src="./public/logo/BelajarAI.png" alt="Belajar AI by Skyzee" width="76" height="76" />
</a>

# Belajar AI by Skyzee

**A curated AI catalog for learning and creating.**<br />
Find tools, agent skills, practical tutorials, and copy-ready prompts on the **Web App**, **Telegram Mini App**, and **Telegram Bot**.

**English** · [Bahasa Indonesia](./README%28ID%29.md)

<p align="center">
  <a href="https://www.belajar-ai.tech"><strong>Web App</strong></a>
  &nbsp;·&nbsp;
  <a href="https://t.me/BelajarAI_SkyBOT"><strong>Telegram Bot</strong></a>
  &nbsp;·&nbsp;
  <a href="https://www.belajar-ai.tech/prompt-ai"><strong>Prompt AI</strong></a>
  &nbsp;·&nbsp;
  <a href="https://www.belajar-ai.tech/masukan"><strong>Feedback</strong></a>
</p>

<p align="center">
  <a href="https://www.belajar-ai.tech"><img src="https://img.shields.io/badge/Web_App-Live-ff7326?style=flat-square&logo=vercel&logoColor=white" alt="Web App Live" /></a>
  <a href="https://t.me/BelajarAI_SkyBOT"><img src="https://img.shields.io/badge/Telegram-@BelajarAI__SkyBOT-26A5E4?style=flat-square&logo=telegram&logoColor=white" alt="Telegram Bot" /></a>
  <img src="https://img.shields.io/badge/Next.js-16-000000?style=flat-square&logo=nextdotjs&logoColor=white" alt="Next.js 16" />
  <img src="https://img.shields.io/badge/Python-Serverless-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python Serverless" />
  <img src="https://img.shields.io/badge/Database-Neon_Postgres-00E599?style=flat-square&logo=postgresql&logoColor=0a0908" alt="Neon Postgres" />
  <a href="./LICENSE"><img src="https://img.shields.io/badge/License-PolyForm_Strict_1.0.0-d97706?style=flat-square" alt="PolyForm Strict 1.0.0" /></a>
</p>

</div>

<br />

<div align="center">
  <a href="https://www.belajar-ai.tech">
    <img src="./public/og-preview.png" alt="Belajar AI by Skyzee preview" width="100%" />
  </a>
</div>

<br />

## Overview

**Belajar AI by Skyzee** brings together **91 resources across 11 categories**, **41 prompt themes across 7 categories**, **3 tutorials**, and **8 marketplaces** in one catalog. The web and Mini App default to Indonesian and remember your choice when you switch to English.

> [!NOTE]
> The source is available for review under the [PolyForm Strict License 1.0.0](./LICENSE).

---

## Three Platforms, One Catalog

All three platforms share the same catalog data. The web uses email sign-in, and the Mini App and bot use your Telegram account.

| Platform | Access | Main experience |
| :--- | :--- | :--- |
| **Web App** | [www.belajar-ai.tech](https://www.belajar-ai.tech) | Bilingual catalog, search, favorites, and email sign-in. |
| **Telegram Mini App** | [@BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | Visual catalog inside Telegram. Launch it from the bot menu. |
| **Telegram Bot** | [@BelajarAI_SkyBOT](https://t.me/BelajarAI_SkyBOT) | Catalog search and navigation in chat. Start with `/start`. |

---

## Key Features

- **Curated catalog** — Search, filter, and save favorite resources. Links open the original sources.
- **Copy-ready prompts** — Use prompts for video, visuals, research, and presentations. UGC and Short Films support adjustable duration and aspect ratio.
- **Tutorials and marketplaces** — Read in-app guides and compare platforms for selling digital AI work.
- **Catalog access** — Answer a short quiz to unlock free access. The app shows your access status and remaining time.
- **Admin panel** — View users, read feedback, review per-theme click statistics, and prepare Telegram broadcasts.

---

## Catalog, Prompts & Tutorials

| Catalog category | Resources |
| :--- | :--- |
| Cybersecurity & Bug Bounty | 9 |
| Video, Animation & Audio | 28 |
| Graphic Design & UI/UX | 13 |
| Documents & Office | 5 |
| Marketing & SEO | 5 |
| Coding & Testing | 8 |
| AI Agents & MCP | 6 |
| Trend Research & Data | 4 |
| Tools & Automation | 3 |
| Games & 3D Graphics | 8 |
| make.fun Projects | 2 |

The active catalog lives in [`app/lib/data.json`](./app/lib/data.json). The [catalog archive](./ORIGINAL-REPOS-CATALOG.md) documents the previous layout.

| AI Prompt category | Themes |
| :--- | :--- |
| UGC Affiliate Videos | 8 |
| Product Photography | 3 |
| Sales Copy | 2 |
| Image to Video | 3 |
| AI Short Films | 7 |
| Research & Document Analysis | 9 |
| Presentations & Infographics | 9 |

<details>
<summary><strong>View the in-app tutorials</strong></summary>

1. How to Create a Muse Account
2. How to Claim 3B Free Muse Tokens
3. Chrome DevTools Protocol Without MCP

</details>

---

## System Architecture

```mermaid
flowchart LR
    WEB["Web App"] --> NEXT["Next.js 16 · React 19"]
    MINI["Telegram Mini App"] --> NEXT
    TG["Telegram Bot"] -->|Webhook| API["Python · Vercel Functions"]
    NEXT --> API
    WEB -.-> PRIVY["Privy"]
    API --> DB[("Neon PostgreSQL")]
    API --> TGAPI["Telegram Bot API"]
```

### Technology Stack

| Layer | Technology |
| :--- | :--- |
| Web / Mini App | Next.js 16, React 19, Privy |
| Backend / bot | Python, python-telegram-bot, Vercel Functions |
| Database | Neon PostgreSQL, asyncpg |

<details>
<summary><strong>View repository structure</strong></summary>

| Path | Description |
| :--- | :--- |
| `app/` | Next.js interface and shared catalog data. |
| `api/index.py` | Web, Mini App, admin, and Telegram webhook endpoints. |
| `bot.py`, `catalog_bot.py` | Bot logic, catalog navigation, and database operations. |
| `public/`, `vercel.json` | Public assets and production routing configuration. |
| `test_*.py`, `catalog.test.mjs` | Catalog, statistics, feedback quota, PostgreSQL, and webhook tests. |

</details>

---

## Local Preview & Testing

Use Node.js 22, npm, and Python 3.11 or 3.12. Run these commands from the repository root in PowerShell.

```powershell
npm ci
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
npm run preview:local
```

Open <http://127.0.0.1:3010>. The preview can run without production credentials. On macOS or Linux, use `.venv/bin/python` for pip and to run `preview.py`.

```powershell
node --test catalog.test.mjs
.venv\Scripts\python.exe -m unittest test_catalog_v2 test_public_stats test_weekly
npm run build
```

Run PostgreSQL and webhook tests that write data only against an isolated local database. `test_feedback.py` uses `FEEDBACK_TEST_PORT` for local PostgreSQL.

### Deployment

1. For an authorized deployment, import the repository into Vercel using the routes in [`vercel.json`](./vercel.json).
2. Configure PostgreSQL, Privy, and Telegram using the [example configuration](./.env.example). Keep credentials in the server environment settings.
3. Check `/health`, then point the Telegram webhook to `/api/telegram/webhook` on the deployment's HTTPS domain.

---

## Security & Privacy

| Area | Implementation |
| :--- | :--- |
| Web sign-in | Email sign-in through Privy and session cookies on HTTPS deployments. |
| Telegram | The backend validates Mini App authentication data and the bot webhook secret. |
| Admin | Admin pages and APIs require an authorized email account. |
| Analytics and feedback | Admins see aggregate click statistics. Feedback stores the message and sender account identity, with a limit of two submissions per rolling seven days. |

---

## Feedback & Reporting

- For general feedback or broken links, open [Feedback](https://www.belajar-ai.tech/masukan) in the app.
- For code bugs, open [GitHub Issues](https://github.com/Skyzee2704/belajar-ai-by-skyzee/issues) and describe the expected and actual behavior.
- Report security issues privately to Skyzee through [X](https://x.com/SkyzeeReal) or [Threads](https://www.threads.net/@rizianazubistra).

---

## License

The source is available under the [PolyForm Strict License 1.0.0](./LICENSE). Third-party projects linked from the catalog retain their own licenses.

---

<div align="center">
  Built by <strong>Skyzee</strong><br />
  <a href="https://www.belajar-ai.tech">Web App</a> ·
  <a href="https://t.me/BelajarAI_SkyBOT">Telegram Bot</a> ·
  <a href="https://x.com/SkyzeeReal">X</a> ·
  <a href="https://www.threads.net/@rizianazubistra">Threads</a>
</div>
