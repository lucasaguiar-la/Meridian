import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  getLanguages,
  getSignalsPains,
  getSignalsRising,
  getSignalsTrending,
} from '../api/client'
import LanguageBadge from '../components/LanguageBadge'
import Spinner from '../components/Spinner'
import EmptyState from '../components/EmptyState'

const TABS = [
  { value: 'trending', label: 'Trending', hint: 'Temas corroborados por várias fontes' },
  { value: 'rising', label: 'Em ascensão', hint: 'Repositórios que mais ganham estrelas por dia' },
  { value: 'pains', label: 'Dores', hint: 'Feature requests abertas com mais reações' },
]

const WINDOW_OPTIONS = [
  { value: 7, label: '7 dias' },
  { value: 30, label: '30 dias' },
]

const PAIN_SORT_OPTIONS = [
  { value: 'thumbs_up', label: '👍 Votos' },
  { value: 'engagement', label: 'Engajamento' },
]

const PAGE_SIZE = 30

// ── helpers ──────────────────────────────────────────────────────────────────

function fmtNumber(n) {
  return n == null ? '—' : n.toLocaleString('pt-BR')
}

function fmtScore(score) {
  return score == null ? '—' : Math.round(score * 100)
}

function fmtVelocity(v) {
  if (v == null) return '—'
  const abs = Math.abs(v)
  const digits = abs >= 100 ? 0 : abs >= 10 ? 1 : 2
  const s = v.toLocaleString('pt-BR', { maximumFractionDigits: digits })
  return v > 0 ? `+${s}` : s
}

function timeAgo(isoString) {
  if (!isoString) return '—'
  const diff = (Date.now() - new Date(isoString).getTime()) / 1000
  if (diff < 60) return 'agora'
  if (diff < 3600) return `há ${Math.floor(diff / 60)} min`
  if (diff < 86400) return `há ${Math.floor(diff / 3600)} h`
  const days = Math.floor(diff / 86400)
  if (days < 30) return `há ${days} ${days === 1 ? 'dia' : 'dias'}`
  const months = Math.floor(days / 30)
  if (months < 12) return `há ${months} ${months === 1 ? 'mês' : 'meses'}`
  const years = Math.floor(days / 365)
  return `há ${years} ${years === 1 ? 'ano' : 'anos'}`
}

// ── shared controls ──────────────────────────────────────────────────────────

function Segmented({ options, value, onChange }) {
  return (
    <div className="flex gap-0.5 bg-raised border border-edge rounded-lg p-0.5">
      {options.map((opt) => (
        <button
          key={opt.value}
          onClick={() => onChange(opt.value)}
          className={`px-3 py-1 text-xs rounded transition-all ${
            value === opt.value ? 'bg-lava text-white' : 'text-soft hover:text-paper'
          }`}
        >
          {opt.label}
        </button>
      ))}
    </div>
  )
}

function LanguageSelect({ languages, value, onChange }) {
  return (
    <select
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className="bg-card border border-edge rounded-lg px-3 py-1 text-sm text-paper focus:border-lava focus:outline-none transition-colors"
    >
      <option value="">Todas linguagens</option>
      {languages.map((l) => (
        <option key={l.language} value={l.language.toLowerCase()}>
          {l.language}
        </option>
      ))}
    </select>
  )
}

function Toolbar({ children, note }) {
  return (
    <div className="flex flex-col sm:flex-row gap-3 sm:items-center">
      {note && <p className="text-xs text-soft">{note}</p>}
      <div className="flex flex-wrap gap-2 sm:ml-auto">{children}</div>
    </div>
  )
}

function Loading() {
  return (
    <div className="flex justify-center py-20">
      <Spinner size="lg" />
    </div>
  )
}

function ErrorState({ onRetry }) {
  return (
    <div className="space-y-4">
      <EmptyState message="Não foi possível carregar os sinais." hint="Verifique se a API está no ar." />
      <div className="flex justify-center">
        <button
          onClick={onRetry}
          className="px-4 py-2 border border-edge text-sm text-paper rounded-lg hover:border-lava/40 transition-colors"
        >
          Tentar de novo
        </button>
      </div>
    </div>
  )
}

function ExternalTitle({ href, children, className = '' }) {
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={`text-paper hover:text-lava transition-colors ${className}`}
    >
      {children}
    </a>
  )
}

// Fetch with loading/error state; `deps` re-run the fetch.
function useFetch(fetcher, deps) {
  const [state, setState] = useState({ data: null, loading: true, error: false })
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let alive = true
    setState((s) => ({ ...s, loading: true, error: false }))
    fetcher()
      .then((data) => alive && setState({ data, loading: false, error: false }))
      .catch(() => alive && setState({ data: null, loading: false, error: true }))
    return () => {
      alive = false
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt])

  return { ...state, retry: () => setAttempt((a) => a + 1) }
}

// ── Trending ─────────────────────────────────────────────────────────────────

function ScoreBar({ value }) {
  const pct = Math.max(0, Math.min(100, (value ?? 0) * 100))
  return (
    <div className="h-1 w-full bg-raised rounded-full overflow-hidden">
      <div className="h-full bg-lava rounded-full" style={{ width: `${pct}%` }} />
    </div>
  )
}

function TopicCard({ topic, rank }) {
  const sources = [...topic.sources].sort((a, b) => b.score - a.score)
  return (
    <div className="bg-card border border-edge rounded-lg p-4 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2 flex-wrap min-w-0">
          <span className="text-lava font-mono text-xs shrink-0">#{rank}</span>
          <span className="px-2 py-0.5 rounded text-xs font-medium bg-raised text-paper border border-edge">
            {topic.theme}
          </span>
          {topic.trending && (
            <span className="px-2 py-0.5 rounded text-xs font-medium bg-lava-dim text-lava border border-lava/30">
              trending
            </span>
          )}
          <span className="text-xs text-soft">
            {topic.source_count} {topic.source_count === 1 ? 'fonte corrobora' : 'fontes corroboram'}
          </span>
        </div>
        <div className="text-right shrink-0">
          <p className="font-mono text-lg text-paper tabular leading-none">{fmtScore(topic.score)}</p>
          <p className="text-[10px] text-soft uppercase tracking-wider mt-1">score</p>
        </div>
      </div>

      <ScoreBar value={topic.score} />

      {topic.languages.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-soft">
          <span>em</span>
          {topic.languages.slice(0, 6).map((l) => (
            <LanguageBadge key={l} language={l} />
          ))}
        </div>
      )}

      {sources.length > 0 && (
        <ul className="divide-y divide-edge border-t border-edge">
          {sources.map((s) => (
            <li key={s.source} className="pt-2 mt-2 first:mt-0 flex items-start gap-3 text-xs">
              <span
                className={`font-mono w-28 shrink-0 truncate ${
                  s.corroborates ? 'text-paper' : 'text-soft'
                }`}
                title={s.corroborates ? 'corrobora o tema' : 'abaixo do limiar'}
              >
                {s.corroborates ? '●' : '○'} {s.source}
              </span>
              <span className="flex-1 min-w-0">
                <ExternalTitle href={s.top_signal.url} className="line-clamp-1">
                  {s.top_signal.title}
                </ExternalTitle>
                <span className="text-soft">
                  {s.basis === 'velocity' && s.top_signal.velocity_per_day != null
                    ? `${fmtVelocity(s.top_signal.velocity_per_day)} ${s.top_signal.metric_label}/dia`
                    : `${fmtNumber(s.top_signal.metric)} ${s.top_signal.metric_label}`}
                  {' · '}p{Math.round(s.top_signal.percentile)}
                  {' · '}
                  {s.signal_count} {s.signal_count === 1 ? 'sinal' : 'sinais'}
                </span>
              </span>
              <span className="font-mono text-paper tabular shrink-0">{fmtScore(s.score)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function TrendingTab({ languages }) {
  const [windowDays, setWindowDays] = useState(7)
  const [onlyTrending, setOnlyTrending] = useState(false)
  const [language, setLanguage] = useState('')
  const [category, setCategory] = useState('')
  const { data, loading, error, retry } = useFetch(
    () => getSignalsTrending(windowDays, onlyTrending, 30, language || undefined, category || undefined),
    [windowDays, onlyTrending, language, category],
  )

  const topics = data?.data ?? []
  const categories = data?.categories ?? []
  const withoutThemes = (data?.sources_without_themes ?? []).filter((s) => s.signal_count > 0)
  const stackDemand = data?.stack_demand
  const skipped = data?.sources_skipped ?? []
  const awaiting = data?.awaiting_history ?? []

  return (
    <div className="space-y-4">
      <Toolbar
        note={
          data?.sources_scored?.length
            ? `Fontes pontuadas: ${data.sources_scored.join(', ')}`
            : null
        }
      >
        <Segmented options={WINDOW_OPTIONS} value={windowDays} onChange={setWindowDays} />
        <LanguageSelect languages={languages} value={language} onChange={setLanguage} />
        <label className="flex items-center gap-2 text-xs text-soft bg-raised border border-edge rounded-lg px-3 py-1 cursor-pointer select-none">
          <input
            type="checkbox"
            checked={onlyTrending}
            onChange={(e) => setOnlyTrending(e.target.checked)}
            className="accent-lava"
          />
          Só trending
        </label>
      </Toolbar>

      {stackDemand && (
        <p className="text-xs text-soft">
          Demanda de vagas para <span className="text-paper">{stackDemand.language}</span>:{' '}
          <span className="font-mono text-paper tabular">{fmtScore(stackDemand.demand_score)}</span>
          {' '}(contexto, não entra no score)
        </p>
      )}

      {(categories.length > 0 || category) && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          <span className="text-soft mr-1">Categoria</span>
          <button
            onClick={() => setCategory('')}
            className={`px-2 py-0.5 rounded border transition-all ${
              !category ? 'bg-lava text-white border-lava' : 'bg-raised border-edge text-soft hover:text-paper'
            }`}
          >
            todas
          </button>
          {categories.map((c) => (
            <button
              key={c.theme}
              onClick={() => setCategory(c.theme === category ? '' : c.theme)}
              className={`px-2 py-0.5 rounded border transition-all ${
                c.theme === category
                  ? 'bg-lava text-white border-lava'
                  : 'bg-raised border-edge text-soft hover:text-paper'
              }`}
              title={`${c.signal_count} sinais`}
            >
              {c.theme} <span className="font-mono opacity-70">{c.signal_count}</span>
            </button>
          ))}
        </div>
      )}

      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorState onRetry={retry} />
      ) : topics.length === 0 ? (
        <EmptyState
          message="Nenhum tema pontuado nesta janela."
          hint="Os temas aparecem quando as fontes de sinais têm amostra suficiente. Aguarde os próximos ciclos de coleta."
        />
      ) : (
        <div className="grid gap-3">
          {topics.map((t, i) => (
            <TopicCard key={t.theme} topic={t} rank={i + 1} />
          ))}
        </div>
      )}

      {!loading && !error && (skipped.length > 0 || awaiting.length > 0 || withoutThemes.length > 0) && (
        <div className="text-xs text-soft space-y-1 border-t border-edge pt-3">
          {skipped.map((s) => (
            <p key={s.source}>
              <span className="font-mono">{s.source}</span>: fora da pontuação ({s.signal_count} de{' '}
              {s.min_sample} sinais mínimos)
            </p>
          ))}
          {withoutThemes.map((s) => (
            <p key={s.source}>
              <span className="font-mono">{s.source}</span>: fora do ranking de temas (
              {fmtNumber(s.signal_count)} sinais; {s.reason})
            </p>
          ))}
          {awaiting.map((a) => (
            <p key={a.source}>
              <span className="font-mono">{a.source}</span>: {fmtNumber(a.signals)} sinais aguardando
              histórico para medir velocidade
            </p>
          ))}
        </div>
      )}
    </div>
  )
}

// ── Rising ───────────────────────────────────────────────────────────────────

function RisingRow({ item, rank }) {
  const positive = item.velocity_per_day >= 0
  // GitHub titles come as "owner/repo — description".
  const [name, ...rest] = item.title.split(' — ')
  const description = rest.join(' — ')
  return (
    <div className="bg-card border border-edge rounded-lg p-4 hover:border-lava/40 hover:bg-raised transition-all">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0 space-y-1">
          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-lava font-mono text-xs shrink-0">#{rank}</span>
            <ExternalTitle href={item.url} className="font-medium text-sm truncate">
              {name}
            </ExternalTitle>
            <LanguageBadge language={item.topic} />
          </div>
          {description && (
            <p className="text-soft text-xs line-clamp-2 leading-relaxed">{description}</p>
          )}
          <p className="text-xs text-soft">
            {fmtNumber(item.metric)} {item.metric_label} no total · observado por{' '}
            {item.days_observed} {item.days_observed === 1 ? 'dia' : 'dias'}
          </p>
        </div>
        <div className="flex flex-col items-end gap-1 shrink-0">
          <span className={`font-mono text-sm tabular ${positive ? 'text-up' : 'text-down'}`}>
            {fmtVelocity(item.velocity_per_day)}/dia
          </span>
          <span className="text-xs font-mono text-soft tabular">
            {item.change >= 0 ? '+' : ''}
            {fmtNumber(item.change)} na janela
          </span>
        </div>
      </div>
    </div>
  )
}

function RisingTab({ languages }) {
  const [windowDays, setWindowDays] = useState(7)
  const [topic, setTopic] = useState('')
  const { data, loading, error, retry } = useFetch(
    () => getSignalsRising(topic || undefined, windowDays, 30),
    [windowDays, topic],
  )

  const items = data?.data ?? []

  return (
    <div className="space-y-4">
      <Toolbar
        note={
          data?.awaiting_history
            ? `${fmtNumber(data.awaiting_history)} repositórios ainda sem histórico suficiente`
            : null
        }
      >
        <Segmented options={WINDOW_OPTIONS} value={windowDays} onChange={setWindowDays} />
        <LanguageSelect languages={languages} value={topic} onChange={setTopic} />
      </Toolbar>

      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorState onRetry={retry} />
      ) : items.length === 0 ? (
        <EmptyState
          message="Nenhum repositório com velocidade medida."
          hint="A velocidade exige dois snapshots em dias diferentes dentro da janela. Aguarde o próximo ciclo de coleta."
        />
      ) : (
        <div className="grid gap-3">
          {items.map((item, i) => (
            <RisingRow key={item.url} item={item} rank={i + 1} />
          ))}
        </div>
      )}
    </div>
  )
}

// ── Pains ────────────────────────────────────────────────────────────────────

function PainRow({ pain }) {
  return (
    <div className="bg-card border border-edge rounded-lg p-4 hover:border-lava/40 hover:bg-raised transition-all">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0 space-y-1">
          <p className="text-xs font-mono text-soft truncate">{pain.repository}</p>
          <ExternalTitle href={pain.url} className="block text-sm font-medium line-clamp-2">
            {pain.title}
          </ExternalTitle>
          <div className="flex items-center gap-2 flex-wrap text-xs text-soft">
            <span>aberta {timeAgo(pain.published_at)}</span>
            {pain.tags.slice(0, 4).map((t) => (
              <span key={t} className="px-1.5 py-0.5 rounded bg-raised border border-edge">
                {t}
              </span>
            ))}
          </div>
        </div>
        <div className="flex flex-col items-end gap-1 shrink-0 font-mono tabular">
          <span className="text-sm text-paper">👍 {fmtNumber(pain.thumbs_up)}</span>
          <span className="text-xs text-soft">{fmtNumber(pain.reactions_total)} reações</span>
          <span className="text-xs text-soft">{fmtNumber(pain.comments_count)} comentários</span>
        </div>
      </div>
    </div>
  )
}

function PainsTab({ languages }) {
  const [sort, setSort] = useState('thumbs_up')
  const [language, setLanguage] = useState('')
  const [extra, setExtra] = useState([])
  const [loadingMore, setLoadingMore] = useState(false)
  const { data, loading, error, retry } = useFetch(() => {
    setExtra([])
    return getSignalsPains(sort, language || undefined, PAGE_SIZE, 0)
  }, [sort, language])

  const pains = [...(data?.data ?? []), ...extra]
  const total = data?.meta?.total ?? 0

  function loadMore() {
    setLoadingMore(true)
    getSignalsPains(sort, language || undefined, PAGE_SIZE, pains.length)
      .then((r) => setExtra((prev) => [...prev, ...(r?.data ?? [])]))
      .catch(() => {})
      .finally(() => setLoadingMore(false))
  }

  return (
    <div className="space-y-4">
      <Toolbar
        note={
          data
            ? `${fmtNumber(total)} dores abertas · coletado ${timeAgo(data.meta?.last_collected_at)}`
            : null
        }
      >
        <Segmented options={PAIN_SORT_OPTIONS} value={sort} onChange={setSort} />
        <LanguageSelect languages={languages} value={language} onChange={setLanguage} />
      </Toolbar>

      {loading ? (
        <Loading />
      ) : error ? (
        <ErrorState onRetry={retry} />
      ) : pains.length === 0 ? (
        <EmptyState
          message="Nenhuma dor encontrada."
          hint="As dores vêm de issues abertas no GitHub com muitas reações. Verifique se a fonte github_issues está habilitada."
        />
      ) : (
        <>
          <div className="grid gap-3">
            {pains.map((p) => (
              <PainRow key={p.url} pain={p} />
            ))}
          </div>
          {pains.length < total && (
            <div className="flex justify-center">
              <button
                onClick={loadMore}
                disabled={loadingMore}
                className="px-4 py-2 border border-edge text-sm text-paper rounded-lg hover:border-lava/40 transition-colors disabled:opacity-50 flex items-center gap-2"
              >
                {loadingMore && <Spinner size="sm" />}
                Carregar mais
              </button>
            </div>
          )}
        </>
      )}
    </div>
  )
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function Signals() {
  const [params, setParams] = useSearchParams()
  const tab = TABS.some((t) => t.value === params.get('tab')) ? params.get('tab') : 'trending'
  const current = TABS.find((t) => t.value === tab)
  const [languages, setLanguages] = useState([])

  useEffect(() => {
    getLanguages()
      .then((r) => setLanguages(r?.data ?? []))
      .catch(() => {})
  }, [])

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row gap-4 sm:items-end">
        <div>
          <h1 className="text-lg font-semibold text-paper">Sinais</h1>
          <p className="text-xs text-soft mt-0.5">{current.hint}</p>
        </div>
      </div>

      <div className="flex gap-6 border-b border-edge" role="tablist">
        {TABS.map((t) => (
          <button
            key={t.value}
            role="tab"
            aria-selected={tab === t.value}
            onClick={() => setParams({ tab: t.value }, { replace: true })}
            className={`pb-2 -mb-px text-sm border-b-2 transition-colors ${
              tab === t.value
                ? 'border-lava text-paper'
                : 'border-transparent text-soft hover:text-paper'
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === 'trending' && <TrendingTab languages={languages} />}
      {tab === 'rising' && <RisingTab languages={languages} />}
      {tab === 'pains' && <PainsTab languages={languages} />}
    </div>
  )
}
