🇧🇷 [Leia em Português](README.pt-BR.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-escuro.svg">
  <img alt="Meridian" src="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-claro.svg">
</picture>

# Meridian

A radar for developer trends and unmet needs. Meridian collects data from GitHub and other public sources to find repositories that are growing but not yet famous, and problems people keep asking about but nobody has solved. The goal is to turn that data, plus your CV, into portfolio project ideas backed by real evidence. Open source and self-hosted.

## Status

What works today: a GitHub collector that stores daily metric snapshots, rankings and trending lists per language, weekly and monthly reports, a job market radar, a REST API and a web interface.

What is planned: more sources (Hacker News, dev.to, Stack Exchange), filters that skip well-known repositories, pain-point detection, and project ideas generated from your CV. See [Where it's going](#where-its-going).

## Stack

| Layer | Technology |
|---|---|
| Frontend | React 18, Vite, Tailwind CSS |
| API | FastAPI, Uvicorn |
| Database | PostgreSQL 16 |
| ORM and migrations | SQLAlchemy 2, Alembic |
| Collector | Python, APScheduler |
| Containers | Docker, Docker Compose |

## Features

- Collects the top repositories per language from the GitHub API (Python, JavaScript, TypeScript, Go, Rust, Java, C++, C#, Kotlin and Swift are supported; the default set is configurable).
- Keeps a daily snapshot of stars, forks, open issues and an engagement score, so you can see how a repository changes over time.
- Ranks repositories per language by stars, engagement or growth.
- Trending: the repositories that gained the most stars in the last 7 or 30 days.
- Search by name or description, with a language filter.
- Repository page with a star history chart.
- Weekly and monthly reports per language, which you can also generate on demand from the interface.
- Job market radar per language, using Adzuna and RemoteOK, to compare what is popular on GitHub with what companies are hiring for.
- REST API with Swagger UI.
- JSON logs, health checks, and a record of every collector run.

## Where it's going

Meridian is moving from "what is popular" to "what is worth building". These items are planned and not implemented yet:

- **Several sources, one format.** Each source gets an adapter that returns signals in a common shape (source, type, title, URL, tags, raw metric, date). GitHub, Hacker News, dev.to and Stack Exchange come first, all through their official APIs. Each source can be turned on or off. Reddit is optional and off by default, because its API requires approval.
- **No scraping.** Platforms without an API are out of scope, or can be added through a file you import yourself.
- **Trends that hold up.** Scores are normalized inside each source and time window, since Hacker News points, GitHub reactions and Stack Overflow votes are not comparable. A topic only counts as rising if it shows up in at least two independent sources, and old signals lose weight.
- **Rising, not famous.** GitHub searches filtered by creation and push date, a configurable star range (for example 50 to 1,000), no forks or archived repos, and no awesome-lists, tutorials or templates. Today's top repositories become a blocklist instead of the front page.
- **Pain points.** Open issues ranked by reactions, feature requests, unanswered questions, and phrases like "is there a tool for..." or "alternative to...".
- **Ideas from your CV.** You paste your CV, review the profile extracted from it, and get five project ideas. Each one lists the problem, links to the signals behind it, an MVP, a stack that builds on what you already know, what it shows in a portfolio, the risks, and the first three steps. Output is validated in code: the schema must match, the cited signals must exist, and a GitHub check must confirm there is room for the idea.
- **Your data stays with you.** In a self-hosted setup, your profile and history live on your server, and you bring your own API key or local model.

## Run with Docker Compose

This is the recommended way. One command starts the database, the API, the collector and the frontend.

### 1. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and set:

```
POSTGRES_PASSWORD=your_password_here
GITHUB_TOKEN=ghp_your_token_here
```

A `GITHUB_TOKEN` raises the GitHub rate limit from 60 to 5,000 requests per hour. Create one at [github.com/settings/tokens](https://github.com/settings/tokens). The `public_repo` scope is enough.

Optional, for the job market radar:

```
ADZUNA_APP_ID=your_app_id
ADZUNA_APP_KEY=your_app_key
```

You can get these for free at [developer.adzuna.com](https://developer.adzuna.com). Without them, Adzuna is skipped and only RemoteOK (no credentials needed) is used. The collection does not fail.

### 2. Start the containers

```bash
docker compose up -d
```

Wait a few seconds for the database to start and the migrations to run. Then:

| Service | URL |
|---|---|
| Frontend | http://localhost:3010 |
| API (Swagger UI) | http://localhost:8010/docs |
| API (health check) | http://localhost:8010/health |

### 3. Check that everything is running

```bash
docker compose ps
docker compose logs api
docker compose logs collector
```

---

## Local development (without Docker)

### Backend

You need PostgreSQL running locally.

```bash
# Create and activate a virtual environment
python -m venv venv
.\venv\Scripts\activate        # Windows
source venv/bin/activate       # Linux / macOS

# Install dependencies
pip install -r requirements.txt

# Copy and edit the environment file
cp .env.example .env
# Set DATABASE_URL and GITHUB_TOKEN

# Run migrations
alembic upgrade head

# Start the API with auto-reload
uvicorn api.main:app --reload --port 8000
```

Run a single collection by hand:

```bash
python -c "from collector.pipeline import run_full_collection; run_full_collection()"
```

Run the job market collection by hand (Adzuna and RemoteOK):

```bash
python -c "from collector.market_pipeline import run_full_market_collection; print(run_full_market_collection())"
```

Run the tests:

```bash
pip install -r requirements-dev.txt
pytest
```

### Frontend

You need Node.js 20 or newer, and the API running on `localhost:8000`.

```bash
cd frontend

# Install dependencies
npm install

# Start the dev server
npm run dev
```

It opens at `http://localhost:5173`. Vite proxies `/api` to `localhost:8000`, so there are no CORS issues.

```bash
# Production build
npm run build
npm run preview   # serve the build locally
```

---

## API endpoints

| Method | Route | Description |
|---|---|---|
<<<<<<< HEAD
| GET | `/health` | Status da API e conexão com banco |
| GET | `/collector/status` | Estado do collector: `last_run` (última execução do GitHub) e `sources`, uma entrada por fonte com última execução, último sucesso, próxima execução estimada e `overdue` |
| GET | `/languages` | Lista de linguagens coletadas com contagem de repositórios e de vagas abertas |
| GET | `/languages/{lang}/ranking` | Top repos por linguagem (`metric`: stars, engagement, growth) |
| GET | `/languages/{lang}/market` | Vagas de emprego abertas por linguagem (fontes: Adzuna, requer `ADZUNA_APP_ID`/`ADZUNA_APP_KEY`; e RemoteOK, sem credenciais) |
| GET | `/repositories/{id}` | Repositório com último snapshot de métricas |
| GET | `/repositories/{id}/history` | Série temporal de snapshots (`days`: 1-365) |
| GET | `/repositories/search/` | Busca por nome ou descrição |
| GET | `/reports/trending` | Repos com maior crescimento (`days`: 7 ou 30) |
| GET | `/reports/weekly` | Relatório semanal por linguagem |
| GET | `/reports/monthly` | Relatório mensal por linguagem |
| GET | `/signals` | Sinais coletados (`source`, `type`: trend/pain/question, `tag`, `limit`, `offset`) |
| GET | `/signals/sources` | Fontes de sinais com estado (`enabled`, `configured`) |
| GET | `/signals/growth` | Crescimento semanal de um tema (`topic`, `weeks`, `source`, `type`), uma série por fonte |
| GET | `/signals/trending` | Temas ranqueados entre fontes (`window_days`, `limit`, `trending_only`, `type`), com `trending` e detalhe por fonte |
| POST | `/signals/collect` | Roda agora as fontes ligadas e devolve o resultado por fonte |

Documentação interativa completa em `http://localhost:8010/docs`.

---

## Sinais (fontes)

Cada fonte é um adaptador (`collector/signals/sources/`) que devolve sinais no mesmo formato: fonte, tipo, título, URL, tags, métrica bruta e data. O contrato está em `collector/signals/base.py` (`SignalSource.fetch_topic`), e os temas de busca são as linguagens de `LANGUAGES`.

| Fonte | Tipo | O que coleta | Liga/desliga | Credenciais |
|---|---|---|---|---|
| `github` | tendência | repositórios mais estrelados da linguagem | `SIGNALS_GITHUB_ENABLED` | `GITHUB_TOKEN` (opcional) |
| `stackoverflow` | pergunta | perguntas mais votadas da semana por tag | `SIGNALS_STACKOVERFLOW_ENABLED` | `STACKEXCHANGE_KEY` (opcional) |
| `reddit` | dor | posts da semana que reclamam da linguagem (heurística por palavras-chave) | `SIGNALS_REDDIT_ENABLED` | `REDDIT_CLIENT_ID` e `REDDIT_CLIENT_SECRET` (obrigatórias) |

**Execuções por fonte.** Cada fonte grava seu registro em `collector_runs` (coluna `source`: `github`, `adzuna`, `remoteok`, `signals:github`, `signals:stackoverflow`, `signals:reddit`). O GitHub grava uma linha por linguagem; as demais, uma por ciclo. Os status são `running`, `success`, `partial` (parte falhou), `error` e `skipped` (ligada, mas sem credenciais). Ao subir, o collector marca como `error` as execuções que ficaram presas em `running`. `GET /collector/status` devolve a situação de cada fonte; `next_run_estimate` é o início da última execução mais o intervalo, e `overdue` indica que ela deveria ter rodado de novo (a API e o collector são processos separados, então é uma estimativa).

**Histórico e crescimento.** A tabela `signals` guarda cada item uma vez; a cada coleta, `signal_snapshots` grava uma linha por (sinal, tema, dia) com a métrica do dia. `GET /signals/growth?topic=python&weeks=8` agrupa esses snapshots por semana ISO (segunda a domingo) e devolve, por fonte, a quantidade de sinais, a soma da métrica e a variação % contra a semana anterior. O cálculo é feito por fonte porque as métricas têm unidades diferentes (estrelas, votos, upvotes), e a semana atual vem marcada como `partial`. Como cada fonte devolve no máximo `SIGNALS_PER_TOPIC` itens por tema, a soma da métrica é o melhor indicador; a contagem tende a ficar no limite. Para ver variação é preciso pelo menos duas semanas de coleta.

**Tema em alta.** `GET /signals/trending?window_days=7` ranqueia os temas combinando as fontes sem somar métricas cruas (estrelas, votos e upvotes têm escalas diferentes). O cálculo é feito na leitura, a partir de `signals` e `signal_snapshots`: (1) cada sinal vira um percentil dentro da própria fonte e janela (último snapshot da janela, todos os temas juntos, empates pela posição média); uma fonte com menos de `SIGNALS_PERCENTILE_MIN_SAMPLE` sinais fica em `sources_skipped`; (2) o percentil é multiplicado por um decaimento pela idade do sinal, `0,5^(idade / SIGNALS_DECAY_HALF_LIFE_DAYS)`; (3) a nota do tema em cada fonte é a média dos `SIGNALS_TRENDING_TOP_N` melhores resultados (ausentes valem 0), então fica entre 0 e 1; (4) a nota do tema é a média entre todas as fontes pontuadas, o que premia quem aparece em várias. Um tema só tem `trending: true` se pelo menos `SIGNALS_TRENDING_MIN_SOURCES` (2) fontes distintas o corroboram, isto é, têm um sinal do tema no percentil `SIGNALS_TRENDING_MIN_PERCENTILE` (50) ou acima e com peso de decaimento de pelo menos 0,25. `source_count` é o número de fontes que corroboram. Os temas que não passam continuam no ranking com `trending: false` (use `trending_only=true` para filtrar). Os padrões são heurísticas e podem ser ajustados por variável de ambiente. Para o decaimento do GitHub funcionar, `published_at` (a data do último push) é atualizada a cada coleta.

Uma fonte ligada sem credenciais aparece como `skipped` na coleta. Para criar uma nova fonte: escreva o adaptador, registre-o em `collector/signals/registry.py` e adicione o flag `signals_<nome>_enabled` em `config/settings.py`. A coleta roda a cada `SIGNALS_COLLECT_INTERVAL_HOURS` horas no scheduler.
=======
| GET | `/health` | API status and database connection |
| GET | `/collector/status` | Last collector run |
| GET | `/languages` | Collected languages, with repository and open job counts |
| GET | `/languages/{lang}/ranking` | Top repositories for a language (`metric`: stars, engagement, growth) |
| GET | `/languages/{lang}/market` | Open jobs for a language (Adzuna needs `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`; RemoteOK needs nothing) |
| GET | `/repositories/{id}` | A repository with its latest metrics snapshot |
| GET | `/repositories/{id}/history` | Snapshot history (`days`: 1 to 365) |
| GET | `/repositories/search/` | Search by name or description |
| GET | `/reports/trending` | Repositories with the most star growth (`days`: 7 or 30) |
| GET | `/reports/weekly` | Weekly report per language |
| GET | `/reports/monthly` | Monthly report per language |
| POST | `/reports/generate` | Generate a report on demand |

Full interactive docs are at `http://localhost:8010/docs` (Docker) or `http://localhost:8000/docs` (local).
>>>>>>> e706d77f1098f84e6b8bd7a2192c9e6f33d7c235

---

## Project structure

```
meridian/
├── api/                  # FastAPI: routers, schemas, dependencies
├── collector/            # ETL: github_client, market_client, pipeline, market_pipeline, scheduler
<<<<<<< HEAD
│   └── signals/          # Adaptadores de fonte (github, stackoverflow, reddit), registro e pipeline
├── core/                 # Logica de dominio pura (transformer, metrics)
├── db/                   # Models SQLAlchemy, session, migrations Alembic
├── ai/                   # Integracao Gemini (Fase 2)
=======
├── core/                 # Pure domain logic (transformer, metrics)
├── db/                   # SQLAlchemy models, session, Alembic migrations
├── ai/                   # Placeholder for the AI layer
>>>>>>> e706d77f1098f84e6b8bd7a2192c9e6f33d7c235
├── config/               # Settings (Pydantic BaseSettings), logger
├── frontend/             # React + Vite + Tailwind CSS
│   ├── src/
│   │   ├── api/          # client.js: fetch helpers for the API
│   │   ├── components/   # Navbar, RepoCard, HistoryChart, badges...
│   │   └── pages/        # Home, Ranking, Trending, Reports, RepoDetail, Search
│   ├── Dockerfile
│   └── nginx.conf
├── brand/                # Visual identity: guide, tokens, fonts, social assets, print logos
├── tests/                # Unit tests (pytest)
├── Dockerfile
├── docker-compose.yml
├── alembic.ini
├── requirements.txt
└── .env.example
```

---

## Roadmap

- **Phase 1 (done):** GitHub collector, REST API, React frontend, Docker, migrations, logs, weekly and monthly reports, job market radar.
- **Phase 2:** Source adapters and a `signals` table with history. Hacker News, dev.to and Stack Exchange. Score normalization and the "rising in at least two sources" rule. Filters for rising, non-famous GitHub repositories.
- **Phase 3:** Pain-point detection. AI labels signals in batches during collection. CV profile extraction and idea generation with validation. A fake LLM provider for tests, plus an evaluation set.
- **Phase 4:** Saving and tracking ideas, export to README and issue skeletons, demand versus supply map by topic, a new home page built around the weekly radar.

---

## License

MIT. See [LICENSE](./LICENSE).
