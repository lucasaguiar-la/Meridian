<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-escuro.svg">
  <img alt="Meridian" src="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-claro.svg">
</picture>

# Meridian

Plataforma de insights sobre repositórios do GitHub por linguagem. Coleta dados em tempo real via API do GitHub, armazena histórico de métricas e disponibiliza rankings, tendências e análises via API REST e interface web.

## Stack

| Camada | Tecnologia |
|---|---|
| Frontend | React 18 + Vite + Tailwind CSS |
| API | FastAPI + Uvicorn |
| Banco de dados | PostgreSQL 16 |
| ORM / Migrations | SQLAlchemy 2 + Alembic |
| Collector | Python + APScheduler |
| Containers | Docker + Docker Compose |

## Funcionalidades

- Coleta automatizada dos top repositórios por linguagem (Python, JavaScript, TypeScript, Go, Rust e mais)
- Histórico de métricas com snapshots diários (estrelas, forks, issues, engagement score)
- Rankings por linguagem com ordenação por estrelas, engajamento ou crescimento
- Trending: repositórios com maior crescimento de estrelas nos últimos 7 ou 30 dias
- Busca por nome ou descrição com filtro de linguagem
- Detalhe do repositório com gráfico histórico de estrelas
- Relatórios semanais e mensais por linguagem (top por estrelas, engajamento e crescimento), com geração sob demanda pela interface
- Radar de mercado de trabalho por linguagem (fontes: Adzuna e RemoteOK), comparando popularidade no GitHub com demanda de vagas
- API REST documentada com Swagger UI
- Logs estruturados (JSON), health checks e registro de cada execução do collector

---

## Subir tudo com Docker Compose

Esta é a forma recomendada. Sobe o banco, a API, o collector e o frontend com um único comando.

### 1. Configurar variáveis de ambiente

```bash
cp .env.example .env
```

Editar `.env` e preencher:

```
POSTGRES_PASSWORD=sua_senha_aqui
GITHUB_TOKEN=ghp_seu_token_aqui
```

O `GITHUB_TOKEN` aumenta o rate limit de 60 para 5.000 requests/hora.
Crie um em [github.com/settings/tokens](https://github.com/settings/tokens) (escopo `public_repo` é suficiente).

Opcional, para o radar de mercado de trabalho por linguagem:

```
ADZUNA_APP_ID=seu_app_id
ADZUNA_APP_KEY=sua_app_key
```

Crie uma conta gratuita em [developer.adzuna.com](https://developer.adzuna.com) para obter essas credenciais. Sem elas, a fonte Adzuna fica desativada (erro tratado, sem quebrar a coleta) e só a fonte RemoteOK (não exige credenciais) é usada.

### 2. Subir os containers

```bash
docker compose up -d
```

Aguarde alguns segundos para o banco inicializar e as migrations rodarem. Depois:

| Serviço | URL |
|---|---|
| Frontend | http://localhost:3010 |
| API (Swagger UI) | http://localhost:8010/docs |
| API (health check) | http://localhost:8010/health |

### 3. Verificar status

```bash
docker compose ps
docker compose logs api
docker compose logs collector
```

---

## Desenvolvimento local (sem Docker)

### Backend

Pré-requisito: PostgreSQL rodando localmente.

```bash
# Criar e ativar ambiente virtual
python -m venv venv
.\venv\Scripts\activate        # Windows
source venv/bin/activate       # Linux / macOS

# Instalar dependências
pip install -r requirements.txt

# Copiar e configurar variáveis
cp .env.example .env
# Editar .env: DATABASE_URL, GITHUB_TOKEN

# Rodar migrations
alembic upgrade head

# Iniciar a API (modo reload para desenvolvimento)
uvicorn api.main:app --reload --port 8000
```

Rodar o collector manualmente (uma única coleta):

```bash
python -c "from collector.pipeline import run_full_collection; run_full_collection()"
```

Rodar a coleta de mercado de trabalho manualmente (Adzuna + RemoteOK):

```bash
python -c "from collector.market_pipeline import run_full_market_collection; print(run_full_market_collection())"
```

### Frontend

Pré-requisito: Node.js 20+. A API deve estar rodando em `localhost:8000`.

```bash
cd frontend

# Instalar dependências
npm install

# Iniciar servidor de desenvolvimento
npm run dev
```

Abre em `http://localhost:5173`. O Vite faz proxy automático de `/api` para `localhost:8000`, sem CORS.

```bash
# Build de produção
npm run build
npm run preview   # visualizar o build localmente
```

---

## Endpoints da API

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Status da API e conexão com banco |
| GET | `/collector/status` | Última execução do collector |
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

Uma fonte ligada sem credenciais aparece como `skipped` na coleta. Para criar uma nova fonte: escreva o adaptador, registre-o em `collector/signals/registry.py` e adicione o flag `signals_<nome>_enabled` em `config/settings.py`. A coleta roda a cada `SIGNALS_COLLECT_INTERVAL_HOURS` horas no scheduler.

---

## Estrutura do projeto

```
meridian/
├── api/                  # FastAPI: routers, schemas, dependencias
├── collector/            # ETL: github_client, market_client, pipeline, market_pipeline, scheduler
│   └── signals/          # Adaptadores de fonte (github, stackoverflow, reddit), registro e pipeline
├── core/                 # Logica de dominio pura (transformer, metrics)
├── db/                   # Models SQLAlchemy, session, migrations Alembic
├── ai/                   # Integracao Gemini (Fase 2)
├── config/               # Settings (Pydantic BaseSettings), logger
├── frontend/             # React + Vite + Tailwind CSS
│   ├── src/
│   │   ├── api/          # client.js: funções fetch para a API
│   │   ├── components/   # Navbar, RepoCard, HistoryChart, badges...
│   │   └── pages/        # Home, Ranking, Trending, Reports, RepoDetail, Search
│   ├── Dockerfile
│   └── nginx.conf
├── brand/                # Identidade visual: guia, tokens, fontes, redes e logos para impressão
├── tests/
├── Dockerfile
├── docker-compose.yml
├── alembic.ini
├── requirements.txt
└── .env.example
```

---

## Roadmap

- **Fase 1 (atual):** MVP com coleta, API REST, frontend React, Docker, migrations, logs, relatórios semanais/mensais e radar de mercado de trabalho por linguagem (Adzuna + RemoteOK)
- **Fase 2:** Integração Gemini para resumos de IA, CI/CD com GitHub Actions
- **Fase 3:** Redis cache, Celery workers, alertas por webhook, relatórios em PDF
- **Fase 4:** Dashboard avançado, autenticação, Prometheus + Grafana, multiusuário

---

## Licença

MIT. Veja [LICENSE](./LICENSE).
