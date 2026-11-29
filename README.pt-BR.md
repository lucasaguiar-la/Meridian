🇺🇸 [Read in English](README.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-escuro.svg">
  <img alt="Meridian" src="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-claro.svg">
</picture>

# Meridian

Um radar de tendências e dores do ecossistema dev. O Meridian coleta dados do GitHub e de outras fontes públicas para achar repositórios que estão crescendo mas ainda não são famosos, e problemas que as pessoas pedem o tempo todo e ninguém resolveu. A ideia é transformar esses dados, junto com o seu currículo, em ideias de projeto de portfólio com evidência de verdade. Open source e self-hosted.

## Status

O que funciona hoje: um coletor do GitHub que guarda snapshots diários de métricas, rankings e trending por linguagem, relatórios semanais e mensais, um radar de mercado de trabalho, uma API REST e uma interface web.

O que está planejado: mais fontes (Hacker News, dev.to, Stack Exchange), filtros que ignoram repositórios já conhecidos, detecção de dores e ideias de projeto geradas a partir do seu currículo. Veja [Para onde vai](#para-onde-vai).

## Stack

| Camada | Tecnologia |
|---|---|
| Frontend | React 18, Vite, Tailwind CSS |
| API | FastAPI, Uvicorn |
| Banco de dados | PostgreSQL 16 |
| ORM e migrations | SQLAlchemy 2, Alembic |
| Collector | Python, APScheduler |
| Containers | Docker, Docker Compose |

## Funcionalidades

- Coleta os principais repositórios por linguagem pela API do GitHub (Python, JavaScript, TypeScript, Go, Rust, Java, C++, C#, Kotlin e Swift são suportadas; o conjunto padrão é configurável).
- Guarda um snapshot diário de estrelas, forks, issues abertas e um engagement score, para você ver como cada repositório muda ao longo do tempo.
- Ranking por linguagem, ordenado por estrelas, engajamento ou crescimento.
- Trending: os repositórios que mais ganharam estrelas nos últimos 7 ou 30 dias.
- Busca por nome ou descrição, com filtro de linguagem.
- Página do repositório com gráfico do histórico de estrelas.
- Relatórios semanais e mensais por linguagem, que também podem ser gerados sob demanda pela interface.
- Radar de mercado de trabalho por linguagem, com Adzuna e RemoteOK, para comparar o que é popular no GitHub com o que as empresas estão contratando.
- API REST com Swagger UI.
- Logs em JSON, health checks e registro de cada execução do collector.

## Para onde vai

O Meridian está saindo de "o que é popular" para "o que vale a pena construir". Os itens abaixo estão planejados e ainda não foram implementados:

- **Várias fontes, um formato.** Cada fonte ganha um adaptador que devolve sinais num formato comum (fonte, tipo, título, URL, tags, métrica bruta, data). GitHub, Hacker News, dev.to e Stack Exchange vêm primeiro, todos pelas APIs oficiais. Cada fonte pode ser ligada ou desligada. O Reddit é opcional e fica desligado por padrão, porque a API exige aprovação.
- **Sem scraping.** Plataformas sem API ficam fora do escopo, ou entram por um arquivo que você mesmo importa.
- **Tendências confiáveis.** As pontuações são normalizadas dentro de cada fonte e janela de tempo, já que pontos do Hacker News, reações do GitHub e votos do Stack Overflow não são comparáveis. Um tema só conta como em alta se aparecer em pelo menos duas fontes independentes, e sinais antigos perdem peso.
- **Em ascensão, não famosos.** Buscas no GitHub filtradas por data de criação e de push, faixa de estrelas configurável (por exemplo, de 50 a 1.000), sem forks nem repositórios arquivados, e sem awesome-lists, tutoriais ou templates. Os repositórios mais famosos de hoje viram uma blocklist, em vez de serem a vitrine.
- **Dores.** Issues abertas ordenadas por reações, pedidos de feature, perguntas sem resposta e frases como "existe alguma ferramenta para..." ou "alternativa a...".
- **Ideias a partir do currículo.** Você cola seu currículo, revisa o perfil extraído dele e recebe cinco ideias de projeto. Cada uma traz o problema, links para os sinais que a sustentam, um MVP, uma stack que parte do que você já sabe, o que ela mostra no portfólio, os riscos e os três primeiros passos. A saída é validada em código: o esquema precisa bater, os sinais citados precisam existir e uma checagem no GitHub precisa confirmar que há espaço para a ideia.
- **Seus dados ficam com você.** No self-hosted, seu perfil e seu histórico ficam no seu servidor, e você usa sua própria chave de API ou um modelo local.

## Subir tudo com Docker Compose

Esta é a forma recomendada. Um único comando sobe o banco, a API, o collector e o frontend.

### 1. Configurar as variáveis de ambiente

```bash
cp .env.example .env
```

Edite o `.env` e preencha:

```
POSTGRES_PASSWORD=sua_senha_aqui
GITHUB_TOKEN=ghp_seu_token_aqui
```

O `GITHUB_TOKEN` aumenta o rate limit do GitHub de 60 para 5.000 requisições por hora. Crie um em [github.com/settings/tokens](https://github.com/settings/tokens). O escopo `public_repo` é suficiente.

Opcional, para o radar de mercado de trabalho:

```
ADZUNA_APP_ID=seu_app_id
ADZUNA_APP_KEY=sua_app_key
```

Você consegue essas credenciais de graça em [developer.adzuna.com](https://developer.adzuna.com). Sem elas, o Adzuna é ignorado e só o RemoteOK (que não pede credenciais) é usado. A coleta não falha.

### 2. Subir os containers

```bash
docker compose up -d
```

Espere alguns segundos para o banco iniciar e as migrations rodarem. Depois:

| Serviço | URL |
|---|---|
| Frontend | http://localhost:3010 |
| API (Swagger UI) | http://localhost:8010/docs |
| API (health check) | http://localhost:8010/health |

### 3. Conferir se está tudo rodando

```bash
docker compose ps
docker compose logs api
docker compose logs collector
```

---

## Desenvolvimento local (sem Docker)

### Backend

Você precisa de um PostgreSQL rodando localmente.

```bash
# Criar e ativar um ambiente virtual
python -m venv venv
.\venv\Scripts\activate        # Windows
source venv/bin/activate       # Linux / macOS

# Instalar as dependências
pip install -r requirements.txt

# Copiar e editar o arquivo de variáveis
cp .env.example .env
# Defina DATABASE_URL e GITHUB_TOKEN

# Rodar as migrations
alembic upgrade head

# Iniciar a API com auto-reload
uvicorn api.main:app --reload --port 8000
```

Rodar uma única coleta manualmente:

```bash
python -c "from collector.pipeline import run_full_collection; run_full_collection()"
```

Rodar a coleta de mercado de trabalho manualmente (Adzuna e RemoteOK):

```bash
python -c "from collector.market_pipeline import run_full_market_collection; print(run_full_market_collection())"
```

Rodar os testes:

```bash
pip install -r requirements-dev.txt
pytest
```

### Frontend

Você precisa do Node.js 20 ou superior, e da API rodando em `localhost:8000`.

```bash
cd frontend

# Instalar as dependências
npm install

# Iniciar o servidor de desenvolvimento
npm run dev
```

Abre em `http://localhost:5173`. O Vite faz proxy de `/api` para `localhost:8000`, então não há problema de CORS.

```bash
# Build de produção
npm run build
npm run preview   # servir o build localmente
```

---

## Endpoints da API

| Método | Rota | Descrição |
|---|---|---|
| GET | `/health` | Status da API e conexão com o banco |
| GET | `/collector/status` | Última execução do collector |
| GET | `/languages` | Linguagens coletadas, com contagem de repositórios e de vagas abertas |
| GET | `/languages/{lang}/ranking` | Top repositórios de uma linguagem (`metric`: stars, engagement, growth) |
| GET | `/languages/{lang}/market` | Vagas abertas por linguagem (o Adzuna exige `ADZUNA_APP_ID` e `ADZUNA_APP_KEY`; o RemoteOK não exige nada) |
| GET | `/repositories/{id}` | Um repositório com o último snapshot de métricas |
| GET | `/repositories/{id}/history` | Histórico de snapshots (`days`: 1 a 365) |
| GET | `/repositories/search/` | Busca por nome ou descrição |
| GET | `/reports/trending` | Repositórios com maior crescimento de estrelas (`days`: 7 ou 30) |
| GET | `/reports/weekly` | Relatório semanal por linguagem |
| GET | `/reports/monthly` | Relatório mensal por linguagem |
| POST | `/reports/generate` | Gera um relatório sob demanda |

A documentação interativa completa fica em `http://localhost:8010/docs` (Docker) ou `http://localhost:8000/docs` (local).

---

## Estrutura do projeto

```
meridian/
├── api/                  # FastAPI: routers, schemas, dependências
├── collector/            # ETL: github_client, market_client, pipeline, market_pipeline, scheduler
├── core/                 # Lógica de domínio pura (transformer, metrics)
├── db/                   # Models SQLAlchemy, sessão, migrations Alembic
├── ai/                   # Placeholder da camada de IA
├── config/               # Settings (Pydantic BaseSettings), logger
├── frontend/             # React + Vite + Tailwind CSS
│   ├── src/
│   │   ├── api/          # client.js: funções fetch para a API
│   │   ├── components/   # Navbar, RepoCard, HistoryChart, badges...
│   │   └── pages/        # Home, Ranking, Trending, Reports, RepoDetail, Search
│   ├── Dockerfile
│   └── nginx.conf
├── brand/                # Identidade visual: guia, tokens, fontes, redes e logos para impressão
├── tests/                # Testes unitários (pytest)
├── Dockerfile
├── docker-compose.yml
├── alembic.ini
├── requirements.txt
└── .env.example
```

---

## Roadmap

- **Fase 1 (concluída):** coletor do GitHub, API REST, frontend React, Docker, migrations, logs, relatórios semanais e mensais, radar de mercado de trabalho.
- **Fase 2:** adaptadores de fonte e tabela `signals` com histórico. Hacker News, dev.to e Stack Exchange. Normalização de pontuação e a regra "em alta em pelo menos duas fontes". Filtros para repositórios do GitHub em ascensão e não famosos.
- **Fase 3:** detecção de dores. IA rotulando sinais em lote durante a coleta. Extração do perfil do currículo e geração de ideias com validação. Um provedor de LLM falso para testes e um conjunto de avaliação.
- **Fase 4:** salvar e acompanhar ideias, exportar esqueleto de README e de issues, mapa de demanda contra oferta por tema, e uma nova home construída em torno do radar da semana.

---

## Licença

MIT. Veja [LICENSE](./LICENSE).
