🇺🇸 [Read in English](README.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-escuro.svg">
  <img alt="Meridian" src="brand/meridian-identidade/redes-e-readme/readme-header-1600x400-claro.svg">
</picture>

# Meridian

Um radar de tendências e dores do ecossistema dev. O Meridian coleta dados do GitHub e de outras fontes públicas para achar repositórios que estão crescendo mas ainda não são famosos, e problemas que as pessoas pedem o tempo todo e ninguém resolveu. A ideia é transformar esses dados, junto com o seu currículo, em ideias de projeto de portfólio com evidência de verdade. Open source e self-hosted.

## Status

O que funciona hoje: um coletor do GitHub que guarda snapshots diários de métricas, rankings e trending por linguagem, relatórios semanais e mensais, um radar de mercado de trabalho com nota de demanda por stack, sinais de várias fontes (GitHub, Hacker News, dev.to, Stack Overflow e, opcionalmente, Reddit) com um ranking de temas em alta entre fontes, uma API REST e uma interface web.

O que está planejado: filtros que ignoram repositórios já conhecidos, detecção de dores e ideias de projeto geradas a partir do seu currículo. Veja [Para onde vai](#para-onde-vai).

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
- Sinais do GitHub, Hacker News, dev.to e Stack Overflow (e Reddit, desligado por padrão), num formato comum, cada fonte com liga/desliga e com histórico para medir o crescimento semanal.
- Temas em alta: as notas são percentis dentro de cada fonte e janela, sinais antigos perdem peso, e um tema só conta como em alta se pelo menos duas fontes independentes o corroboram.
- Nota de demanda por stack a partir das vagas, normalizada entre Adzuna e RemoteOK, mostrada como contexto ao lado dos temas em alta de uma linguagem (não entra em nenhuma nota).
- API REST com Swagger UI.
- Logs em JSON, health checks e registro de cada execução do collector.

## Para onde vai

O Meridian está saindo de "o que é popular" para "o que vale a pena construir". Os itens abaixo estão planejados e ainda não foram implementados:

- **Sem scraping.** Plataformas sem API ficam fora do escopo, ou entram por um arquivo que você mesmo importa.
- **Em ascensão, não famosos.** Pronto na fonte GitHub de sinais: a busca usa `created:>`, `pushed:>`, `stars:50..1000`, `fork:false`, `archived:false` e um filtro `topic:` opcional, descarta lixo (awesome-lists, cursos e tutoriais, dotfiles, espelhos, templates), exige licença e um README mínimo e usa como blocklist os principais repositórios por linguagem que o coletor já grava. Tudo configurável.
- **Dores.** Já coletamos issues abertas com pedido de feature, ordenadas por reações, filtramos repositórios que pedem ajuda e checamos o espaço livre de uma palavra-chave. Faltam perguntas sem resposta e frases como "existe alguma ferramenta para..." ou "alternativa a...".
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

# Faça um backup do banco antes se ele já tem dados (veja "Atualizando" abaixo)
# Rodar as migrations
alembic upgrade head

# Iniciar a API com auto-reload
uvicorn api.main:app --reload --port 8000
```

**Atualizando.** Faça um backup do banco antes do `alembic upgrade head` (o compose roda o comando toda vez que a API sobe). A migration **009 reescreve o `signals.themes` de todos os sinais já guardados do GitHub, dev.to e Stack Overflow** a partir das tags (sinônimos unidos, tags genéricas e linguagens extras descartadas), e os valores antigos não são mantidos: o downgrade dela não faz nada. Gere um dump antes e guarde até os novos rankings parecerem certos:

```bash
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > meridian-backup-$(date +%F).sql
# restaurar: docker compose exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < meridian-backup-<data>.sql
```

A coluna `tags` nunca é alterada, então os temas podem ser recalculados a partir dela depois de mudar o mapa de sinônimos ou a lista de genéricas (`collector/signals/themes.py`).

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
| GET | `/collector/status` | Estado do collector: `last_run` (última execução do GitHub) e `sources`, uma entrada por fonte com última execução, último sucesso, próxima execução estimada e `overdue` |
| GET | `/languages` | Linguagens coletadas, com contagem de repositórios, de vagas abertas (soma crua entre fontes) e `demand_score` |
| GET | `/languages/{lang}/ranking` | Top repositórios de uma linguagem (`metric`: stars, engagement, growth) |
| GET | `/languages/{lang}/market` | Vagas abertas por linguagem (o Adzuna exige `ADZUNA_APP_ID` e `ADZUNA_APP_KEY`; o RemoteOK não exige nada) |
| GET | `/market/demand` | Demanda de vagas por stack, normalizada para o Adzuna e o RemoteOK ficarem comparáveis |
| GET | `/repositories/{id}` | Um repositório com o último snapshot de métricas |
| GET | `/repositories/{id}/history` | Histórico de snapshots (`days`: 1 a 365) |
| GET | `/repositories/search/` | Busca por nome ou descrição |
| GET | `/reports/trending` | Repositórios com maior crescimento de estrelas (`days`: 7 ou 30) |
| GET | `/reports/weekly` | Relatório semanal por linguagem |
| GET | `/reports/monthly` | Relatório mensal por linguagem |
| POST | `/reports/generate` | Gera um relatório sob demanda |
| GET | `/signals` | Sinais coletados (`source`, `type`: trend/pain/question, `tag`, `theme`, `limit`, `offset`) |
| GET | `/signals/pains` | Dores: issues abertas com pedido de feature (`sort`: `thumbs_up` ou `engagement`, `language`, `min_reactions`, `limit`, `offset`) |
| GET | `/signals/sources` | Fontes de sinais com estado (`enabled`, `configured`) |
| GET | `/signals/growth` | Crescimento semanal de um tema (`topic`, `weeks`, `source`, `type`), uma série por fonte |
| GET | `/signals/rising` | Repositórios ordenados pela velocidade de crescimento, em estrelas por dia, medida nos nossos snapshots (`topic`, `window_days`, `limit`) |
| GET | `/signals/trending` | Temas ranqueados entre fontes (`window_days`, `limit`, `trending_only`, `type`, `language`, `category`), com `trending`, `languages` e detalhe por fonte, mais as `categories` que servem de filtro |
| GET | `/signals/free-space` | Histórico das checagens de espaço livre (`keyword`, `limit`) |
| POST | `/signals/free-space` | Checa uma palavra-chave: conta os repositórios que já a cobrem e acha o maior concorrente. Exige o cabeçalho `X-Admin-Token` |
| POST | `/signals/collect` | Roda agora as fontes ligadas e devolve o resultado por fonte |

A documentação interativa completa fica em `http://localhost:8010/docs` (Docker) ou `http://localhost:8000/docs` (local).

---

## Sinais (fontes)

Cada fonte é um adaptador (`collector/signals/sources/`) que devolve sinais no mesmo formato: fonte, tipo, título, URL, tags, métrica bruta e data. O contrato está em `collector/signals/base.py` (`SignalSource.fetch_topic`), e os temas de busca são as linguagens de `LANGUAGES`. Cada fonte tem o seu liga/desliga.

| Fonte | Tipo | O que coleta | Liga/desliga | Credenciais |
|---|---|---|---|---|
| `github` | tendência | repositórios em ascensão da linguagem: criados e com push dentro de uma janela configurável (padrão 365 e 30 dias) e com 50 a 1.000 estrelas, sem forks nem repositórios arquivados, opcionalmente restritos por `topic:`, sem lixo e sem os já famosos, os mais estrelados primeiro | `SIGNALS_GITHUB_ENABLED`, `SIGNALS_GITHUB_CREATED_WITHIN_DAYS`, `SIGNALS_GITHUB_PUSHED_WITHIN_DAYS` (0 desliga o filtro), `SIGNALS_GITHUB_MIN_STARS`, `SIGNALS_GITHUB_MAX_STARS` (0 = sem máximo), `SIGNALS_GITHUB_EXCLUDE_FORKS`, `SIGNALS_GITHUB_EXCLUDE_ARCHIVED`, `SIGNALS_GITHUB_TOPICS` (separados por vírgula, em AND: o repositório precisa ter todos), `SIGNALS_GITHUB_HELP_WANTED` (`off`, `help-wanted`, `good-first-issue` ou `both`), `SIGNALS_GITHUB_EXCLUDE_JUNK`, `SIGNALS_GITHUB_JUNK_WORDS`, `SIGNALS_GITHUB_REQUIRE_LICENSE`, `SIGNALS_GITHUB_MIN_README_BYTES` (0 = não checa), `SIGNALS_GITHUB_BLOCKLIST_TOP_N` (0 = sem blocklist) | `GITHUB_TOKEN` (opcional) |
| `github_issues` | dor | issues abertas de repositórios da linguagem com rótulo de pedido de feature, ordenadas por reações | `SIGNALS_GITHUB_ISSUES_ENABLED`, `SIGNALS_GITHUB_ISSUES_LABELS` (separados por vírgula, basta um), `SIGNALS_GITHUB_ISSUES_MIN_REACTIONS` (0 = sem piso), `SIGNALS_GITHUB_ISSUES_CREATED_WITHIN_DAYS` (0 = qualquer idade), `SIGNALS_GITHUB_ISSUES_MAX_PER_REPO` (0 = sem teto) | `GITHUB_TOKEN` (opcional, recomendado) |
| `hackernews` | tendência | histórias da semana sobre a linguagem, por pontos (API de busca do Algolia); temas achados no título | `SIGNALS_HACKERNEWS_ENABLED`, `SIGNALS_HACKERNEWS_VOCAB_MIN_SIGNALS`, `SIGNALS_THEME_AMBIGUOUS_TERMS` | nenhuma |
| `devto` | tendência | artigos da semana com a tag da linguagem, por reações (API v1) | `SIGNALS_DEVTO_ENABLED` | nenhuma |
| `stackoverflow` | pergunta | perguntas mais votadas da semana por tag (API do Stack Exchange) | `SIGNALS_STACKOVERFLOW_ENABLED` | `STACKEXCHANGE_KEY` (opcional) |
| `reddit` | dor | posts da semana que reclamam da linguagem (heurística por palavras-chave) | `SIGNALS_REDDIT_ENABLED` (desligado por padrão) | `REDDIT_CLIENT_ID` e `REDDIT_CLIENT_SECRET` (obrigatórias) |

A fonte GitHub só olha repositórios criados e com push dentro das janelas configuradas, e dentro da faixa de estrelas configurada (50 a 1.000 por padrão; acima disso é considerado famoso), ignora forks e repositórios arquivados, pode ser limitada a repositórios com certos topics, então traz projetos novos, ativos e ainda desconhecidos em vez dos mais estrelados de todos os tempos. O coletor principal (rankings, trending e relatórios por estrelas) não é afetado. **Os topics são combinados com AND:** `SIGNALS_GITHUB_TOPICS=cli,ai` só devolve repositórios que têm os dois topics, e muitos repositórios nem têm topics, então cada topic a mais pode reduzir bastante os resultados. Quando uma busca volta vazia, o coletor registra um aviso no log com a query exata e uma dica (menos topics, ou uma faixa de estrelas e janelas maiores). **Limpeza dos resultados.** Depois da busca, a fonte GitHub descarta lixo por heurísticas de nome e de topic: listas `awesome-*`, cursos e tutoriais, dotfiles, espelhos (inclusive o `mirror_url` do GitHub) e templates (inclusive a marca de template do GitHub), e exige licença e um README de pelo menos `SIGNALS_GITHUB_MIN_README_BYTES` bytes. Os nomes são divididos em palavras, então `machine-learning-kit` não é um curso, mas as regras são heurísticas e um projeto de verdade pode cair numa delas; some palavras suas com `SIGNALS_GITHUB_JUNK_WORDS`. A checagem do README custa uma chamada à API por candidato, roda por último, para assim que acha repositórios suficientes e fica em cache por 7 dias. **Blocklist.** Os `SIGNALS_GITHUB_BLOCKLIST_TOP_N` (100) principais repositórios por linguagem que o coletor principal já grava, por estrelas no último snapshot, ficam de fora, para a vitrine de hoje não ser repetida como descoberta. Os dois filtros se sobrepõem: com o máximo padrão de 1.000 estrelas, todo repositório dessa lista já está acima da faixa, então a blocklist só passa a importar quando você aumenta `SIGNALS_GITHUB_MAX_STARS` ou o define como 0. O dev.to não tem busca por palavra-chave, então o adaptador filtra por tag (`c++` vira `cpp`, `c#` vira `csharp`). A busca do Hacker News ignora pontuação, então os títulos são conferidos de novo localmente para `c++`, `c#` e `go` não casarem com histórias sem relação. O Stack Exchange permite 300 requisições por dia sem chave e 10.000 com uma chave gratuita; o adaptador respeita o `backoff` e avisa quando a cota está baixa.

**Repositórios que pedem ajuda.** `SIGNALS_GITHUB_HELP_WANTED` restringe a fonte `github` a repositórios com issues abertas rotuladas `help wanted` (`help-wanted-issues:>0`), `good first issue` (`good-first-issues:>0`) ou as duas (`both`, em AND). Vem desligado (`off`). O GitHub só conta rótulos com exatamente esses nomes; repositórios que usam outros (como `up-for-grabs`) ficam de fora, e os filtros somados podem esvaziar a busca (o aviso no log lembra disso).

**Espaço livre.** `POST /signals/free-space` com `{"keyword": "invoice generator"}` conta os repositórios que citam a palavra no nome, na descrição ou nos topics (sem forks) e guarda o maior concorrente por estrelas, duas vezes: entre todos e entre os **ativos** (não arquivados e com push nos últimos `FREE_SPACE_ACTIVE_DAYS`, 365 por padrão). Cada checagem gasta 2 buscas do GitHub, então um resultado com menos de `FREE_SPACE_CACHE_HOURS` (24) horas é devolvido como está (`cached: true`), salvo com `"refresh": true`. O resultado fica em `keyword_checks`, uma linha por palavra por dia, e `GET /signals/free-space` lista o histórico. A contagem é aproximada, porque o GitHub casa termos soltos: serve para comparar palavras-chave e ver a concorrência mudar, não como número absoluto. Para usar a checagem no código (o recomendador da Fase 3), chame `collector.free_space.check_free_space(db, keyword)` direto, sem passar pela API.

**Proteção.** Os endpoints que gastam cota do GitHub exigem o cabeçalho `X-Admin-Token`, comparado com `ADMIN_TOKEN` (mínimo de 24 caracteres; sem ele configurado, respondem 503). Há também um limite por IP (`ADMIN_RATE_LIMIT` requisições a cada `ADMIN_RATE_WINDOW_SECONDS`), que conta tentativas com token errado. O IP vem do último valor de `X-Forwarded-For`, que o nginx do frontend sobrescreve com o endereço que viu. Quem acessa a porta 8010 sem passar pelo nginx pode forjar esse cabeçalho e escapar do limite por IP; o token continua valendo. Se a API não precisa ser acessada pela rede, publique a porta só em loopback (`127.0.0.1:8010:8000` no compose). Hoje só `POST /signals/free-space` usa essa proteção; veja o roadmap.

**Dores (issues).** A fonte `github_issues` faz uma busca por linguagem: issues abertas, em repositórios não arquivados, com pelo menos um dos rótulos configurados, `SIGNALS_GITHUB_ISSUES_MIN_REACTIONS` (5) reações ou mais e criadas nos últimos `SIGNALS_GITHUB_ISSUES_CREATED_WITHIN_DAYS` (365) dias. A busca vem ordenada por 👍; a ordem por reações + comentários é calculada sobre esses até 100 resultados, e a seleção alterna entre as duas até `SIGNALS_PER_TOPIC`. No máximo `SIGNALS_GITHUB_ISSUES_MAX_PER_REPO` (3) issues de um mesmo repositório entram por linguagem, então uma linguagem dominada por poucos projetos pode trazer menos que o limite. A linguagem é a do repositório: são dores dos projetos escritos nela, não necessariamente sobre ela. `GET /signals/pains` lista as issues por 👍 (padrão) ou por reações + comentários. O piso de reações conta todas as reações, inclusive 👎. Issues fechadas deixam de voltar na busca e somem da lista depois de três intervalos de coleta (18 h no padrão). Essas issues aparecem em `/signals` e `/signals/pains`, mas não entram em `/signals/trending` nem em `/signals/growth`. A busca do GitHub tem cota própria (10 por minuto sem token, 30 com token); sem `GITHUB_TOKEN` a coleta espera a cota renovar.

**Execuções por fonte.** Cada fonte grava seu registro em `collector_runs` (coluna `source`: `github`, `adzuna`, `remoteok`, `signals:<nome>`). O GitHub grava uma linha por linguagem; as demais, uma por ciclo. Os status são `running`, `success`, `partial` (parte falhou), `error` e `skipped` (ligada, mas sem credenciais). Ao subir, o collector marca como `error` as execuções que ficaram presas em `running`. `GET /collector/status` devolve a situação de cada fonte; `next_run_estimate` é o início da última execução mais o intervalo, e `overdue` indica que ela deveria ter rodado de novo (a API e o collector são processos separados, então é uma estimativa).

**Linguagem e tema.** Um sinal fica em dois eixos. A linguagem é aquela em que ele foi buscado (o `topic` dos snapshots). Os temas (coluna `themes`, filtro `theme` em `GET /signals`) são o que o item diz sobre si mesmo: os topics de um repositório do GitHub, as tags de um artigo do dev.to, as tags de uma pergunta do Stack Overflow, sem os nomes de linguagem (incluindo grafias alternativas como `cpp`, `csharp` e `golang`). Histórias do Hacker News não têm tags, então os temas delas são achados no título (veja abaixo), e um subreddit ou um label de issue não é tema, então posts do Reddit e issues ficam sem temas. As tags são normalizadas antes de virarem temas (`collector/signals/themes.py`): espaços e underscores viram hífen; sinônimos viram um só tema (`llms` e `large-language-models` viram `llm`, `k8s` vira `kubernetes`, `mcp-server` e `model-context-protocol` viram `mcp`, `agents` e `ai-agent` viram `ai-agents`); tags genéricas, que servem para qualquer coisa, são descartadas (`webdev`, `beginners`, `showdev`, `opensource`...); e linguagens que o coletor não busca (`php`, `css`, `html`, `sql`...) são descartadas como as buscadas, porque pertencem ao eixo da linguagem, e o mesmo vale para versões de linguagem (`python-3.15`, `java-21`). O mapa de sinônimos (`SYNONYMS`), a lista de genéricas (`GENERIC_THEMES`) e as linguagens extras (`OTHER_LANGUAGES`) são constantes simples nesse arquivo. As migrations 008 e 009 preenchem os temas dos sinais já guardados.

**Histórico e crescimento.** A tabela `signals` guarda cada item uma vez; a cada coleta, `signal_snapshots` grava uma linha por (sinal, tema, dia) com a métrica do dia. `GET /signals/growth?topic=python&weeks=8` agrupa esses snapshots por semana ISO (segunda a domingo) e devolve, por fonte, a quantidade de sinais, a soma da métrica e a variação % contra a semana anterior. O cálculo é por fonte porque as métricas têm unidades diferentes, e a semana atual vem marcada como `partial`. Para ver variação é preciso pelo menos duas semanas de coleta.

**Temas do Hacker News.** Uma história não tem tags, então os temas dela são os temas que outras fontes já usam, achados no título (`collector/signals/theme_matching.py`). O vocabulário é lido do banco no início de cada coleta: um tema entra nele quando pelo menos `SIGNALS_HACKERNEWS_VOCAB_MIN_SIGNALS` (3) sinais do GitHub, dev.to ou Stack Overflow coletados nos últimos 30 dias o têm, e os temas das próprias histórias nunca o alimentam. O casamento é conservador: só palavra inteira (`ai` não está em "Gaia", `rag` não está em "Ragnarok"; `+` e `#` contam como parte da palavra); um plural também casa (`CLIs` é `cli`); um hífen também casa com espaço (`self-hosted` é "self hosted"), e os sinônimos do tema também (`Postgres` é `postgresql`, `K8s` é `kubernetes`, `Node.js` é `nodejs`); vence o termo mais longo ("Claude Code" dá `claude-code`, não também `claude`); temas que começam com uma linguagem (`python-3.15`) não são casados; palavras comuns que aparecem como tag (`api`, `bot`, `skills`, `agent`, `data`, `web`...) estão numa lista embutida de ignorados (`AMBIGUOUS_TERMS`), ampliada por `SIGNALS_THEME_AMBIGUOUS_TERMS`; e alguns nomes de produto que também são palavras só casam na própria capitalização (`React`, mas não o padrão `ReAct` nem o verbo, `Cursor`, `Windows`). Um título é só um palpite, então uma história sem nenhum tema conhecido fica sem tema. As histórias já guardadas recebem os temas na próxima vez que uma coleta as achar; não há migration. O Reddit continua fora do ranking de temas.

**A mesma história repostada.** O Hacker News recebe a mesma história enviada várias vezes com URLs diferentes, e cada cópia contaria como um sinal independente. Em `/signals/trending`, títulos de **uma mesma fonte** cujas palavras se sobrepõem o bastante contam como um sinal só (`core/title_dedup.py`). A comparação é por conjuntos de palavras: caixa, pontuação, ordem das palavras e um `Show HN:` no começo não importam, `+` e `#` fazem parte da palavra (`C++` não é `C`), e a semelhança é o total de palavras em comum sobre todas as palavras dos dois títulos, de pelo menos `SIGNALS_TITLE_DEDUP_SIMILARITY` (0,8; 0 desliga, 1 exige as mesmas palavras). Uma cadeia conta como um grupo (A é próximo de B e B de C). Fica a cópia com a maior métrica bruta, e ela também recebe os temas das repetidas, então duas perguntas com o mesmo título e tags diferentes não fazem um tema perder o sinal. Um título com palavras a mais é outra história ("Laravel Rust" e "Introducing Laravel Rust" continuam separados), e o mesmo título em duas fontes diferentes nunca é unido, porque a corroboração é feita justamente disso. Vale na leitura, então também limpa o que já está guardado; as linhas guardadas não são alteradas.

**Conjunto de regressão de temas.** `tests/fixtures/theme_signals.json` guarda 24 sinais reais (6 do GitHub, 7 do dev.to, 4 do Stack Overflow, 7 do Hacker News) com os temas que uma pessoa espera para cada um, e `tests/unit/test_theme_regression.py` confere a extração contra eles, então uma mudança nos sinônimos, na lista de genéricas, nas linguagens ou no casamento de títulos que mexa num tema aparece como um caso falhando. Os temas esperados são escritos à mão a partir do título e das tags, não copiados da saída do código, e o conjunto inclui os casos que devem sair vazios (só tags genéricas, um lançamento do Python). Os casos do Hacker News são casados contra o `vocabulary` guardado no mesmo arquivo, então o resultado não depende do banco. Quando um caso falha, decida quem está errado: o código ou o rótulo (edite o arquivo e diga o porquê em `note`). Para adicionar um caso, copie um sinal real e rotule antes de rodar o teste. A rotulagem por LLM da Fase 3 deve partir dos temas das heurísticas e refiná-los, e este arquivo é o conjunto de avaliação dela.

**Tema em alta.** `GET /signals/trending?window_days=7` ranqueia **temas** (não linguagens) combinando as fontes sem somar métricas cruas (estrelas, votos, pontos e upvotes têm escalas diferentes). Um sinal conta uma vez em cada um dos seus temas, seja qual for a linguagem em que foi achado, e `languages` lista onde o tema aparece. `?language=python` mantém só os sinais achados nessa linguagem, então o ranking (e os percentis) são os da linguagem. Fontes cujos sinais não têm tema (Reddit) não participam. Na resposta, o `theme` de cada item substitui o antigo `topic` (que era a linguagem), `languages` é novo, e o nível de cima tem `language` e `category` (os filtros aplicados) e `categories`.

**Categorias.** Alguns temas são tão largos que dominariam qualquer ranking (`ai`, `devops`, `security`, `testing`...). Os listados em `SIGNALS_THEME_CATEGORIES` (separados por vírgula, escritos como temas: `k8s` funciona) não são ranqueados: voltam em `categories`, com a contagem de sinais, para servir de filtro. `?category=ai` ranqueia os temas dos sinais que têm `ai` (`llm`, `mcp`, `ai-agents`...) e combina com `language`. As contagens seguem o filtro `language`. Mudar a lista não pede migration: ela é aplicada na leitura. O cálculo é feito na leitura, a partir de `signals` e `signal_snapshots`:

1. cada sinal vira um percentil dentro da própria fonte e janela (último snapshot da janela, todos os temas juntos, empates pela posição média). No GitHub o percentil ordena as **estrelas ganhas por dia**, não o total de estrelas (veja abaixo), e repositórios que ainda não têm dois snapshots aparecem em `awaiting_history`; uma fonte com menos de `SIGNALS_PERCENTILE_MIN_SAMPLE` sinais fica em `sources_skipped`;
2. o percentil é multiplicado por um decaimento pela idade do sinal, `0,5^(idade / SIGNALS_DECAY_HALF_LIFE_DAYS)`;
3. a nota do tema em cada fonte é a média dos `SIGNALS_TRENDING_TOP_N` melhores resultados (ausentes valem 0), então fica entre 0 e 1;
4. a nota de sinais é a média entre todas as fontes pontuadas, o que premia quem aparece em várias.

**A regra das 2 fontes vale para o tema, não para a linguagem.** Um tema só tem `trending: true` se pelo menos `SIGNALS_TRENDING_MIN_SOURCES` (2) fontes distintas o corroboram, seja qual for a linguagem dos sinais delas: `llm` num repositório Python do GitHub e num artigo Go do dev.to são duas fontes, enquanto duas fontes cheias de Python que falam de coisas diferentes não corroboram nada. Uma fonte achada em duas linguagens continua sendo uma fonte. Com `?language=`, as fontes precisam concordar dentro da linguagem. Corroborar é ter um sinal do tema no percentil `SIGNALS_TRENDING_MIN_PERCENTILE` (50) ou acima e com peso de decaimento de pelo menos 0,25. `source_count` é o número de fontes que corroboram. Os temas que não passam continuam no ranking com `trending: false` (use `trending_only=true` para filtrar). `sources_without_themes` lista as fontes deixadas de fora do ranking porque os sinais delas não têm temas (Reddit, quando ligado ou com dados), com o motivo e quantos sinais delas a janela tinha. Os padrões são heurísticas e podem ser ajustados por variável de ambiente. Para o decaimento do GitHub funcionar, `published_at` (a data do último push) é atualizada a cada coleta.

**Velocidade de crescimento.** A busca do GitHub não ordena por estrelas ganhas por dia, então a velocidade é medida no nosso próprio histórico: (estrelas no último snapshot da janela - estrelas no primeiro) ÷ dias entre eles (`SIGNALS_VELOCITY_MIN_DAYS`, 1 por padrão). Vale só para fontes cuja métrica apenas acumula (`cumulative_metric` no adaptador; hoje só o GitHub). O repositório precisa de snapshots em dois dias diferentes, então um recém-descoberto fica sem velocidade no primeiro dia ou dois: fica fora do ranking e entra na contagem de `awaiting_history`, e logo depois de um deploy a fonte GitHub pode sumir de `/signals/trending` (aparece em `sources_skipped`) até haver repositórios suficientes com dois snapshots. `GET /signals/rising` lista os repositórios por velocidade, com o total, o ganho, os dias observados e o primeiro e o último dia visto.

**Demanda de vagas.** Contagens de vagas não podem ser somadas entre fontes: o Adzuna conta todas as vagas (milhares por stack) e o RemoteOK só expõe cerca de 100. `GET /market/demand` transforma as contagens de cada fonte em um percentil entre as stacks dentro daquela fonte, então só a posição relativa importa, e depois faz uma média ponderada. Dois cuidados evitam que a amostra pequena do RemoteOK adicione ruído: ele pesa menos (`MARKET_WEIGHT_REMOTEOK=0.4` contra `MARKET_WEIGHT_ADZUNA=1.0`) e exige amostra mínima (`MARKET_MIN_STACKS`, `MARKET_MIN_TOTAL_POSTINGS` e `MARKET_MIN_STACK_POSTINGS` por stack). Uma stack sem nenhuma fonte utilizável recebe `demand_score: null`, nunca 0. A nota também aparece em `GET /languages`. `GET /signals/trending?language=python` devolve a nota da stack em `stack_demand`, só como contexto.

A demanda favorece stacks que já são populares, o que vai contra achar o que vale construir. Por isso ela não entra na nota dos temas: o trending ranqueia temas, que não têm nota de demanda, e misturar a nota da linguagem em todos os temas dela não reordenaria nada. Ela era misturada com `SIGNALS_DEMAND_WEIGHT`; essa configuração deixou de existir (um valor antigo no `.env` é ignorado). No fluxo de ideias planejado, o perfil do usuário deve pesar mais que o mercado.

Uma fonte ligada sem credenciais aparece como `skipped` na coleta. Para criar uma nova fonte: escreva o adaptador, registre-o em `collector/signals/registry.py` e adicione o flag `signals_<nome>_enabled` em `config/settings.py`. A coleta roda a cada `SIGNALS_COLLECT_INTERVAL_HOURS` horas no scheduler.

---

## Estrutura do projeto

```
meridian/
├── api/                  # FastAPI: routers, schemas, dependências
├── collector/            # ETL: github_client, market_client, pipeline, market_pipeline, scheduler
│   └── signals/          # Adaptadores de fonte (github, github_issues, hackernews, devto, stackoverflow, reddit), registro e pipeline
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
- **Fase 2 (concluída):** adaptadores de fonte, tabela `signals` com histórico, normalização de pontuação, a regra "em alta em pelo menos duas fontes" e a demanda de mercado por stack já estão prontos. Os filtros de repositórios em ascensão da fonte GitHub estão todos prontos (data, faixa de estrelas, fork, arquivado, topic, lixo, licença, README e blocklist).
- **Fase 3:** detecção de dores. IA rotulando sinais em lote durante a coleta, refinando os temas que as heurísticas já dão em vez de começar do zero, e medida contra o conjunto de regressão de temas (`tests/fixtures/theme_signals.json`). Extração do perfil do currículo e geração de ideias com validação. Um provedor de LLM falso para testes e um conjunto de avaliação.
- **Próximo passo (proteção dos POSTs):** aplicar `require_admin` (`api/security.py`) em `POST /signals/collect` e `POST /reports/generate`, uma linha por rota. O botão de gerar relatório do frontend chama `/reports/generate` sem token e quebraria, e o frontend público não pode carregar um token de admin: ou o botão some do site público, ou vira um modo admin à parte. Decidir isso antes de proteger a rota.
- **Fase 4:** salvar e acompanhar ideias, exportar esqueleto de README e de issues, mapa de demanda contra oferta por tema, e uma nova home construída em torno do radar da semana.

---

## Licença

MIT. Veja [LICENSE](./LICENSE).
