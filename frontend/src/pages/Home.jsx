import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { getCollectorStatus, getLanguages, getSignalsTrending } from '../api/client'
import LanguageBadge from '../components/LanguageBadge'
import Spinner from '../components/Spinner'
import SourceStatusPanel, { failingSources } from '../components/SourceStatusPanel'

function StatCard({ label, value, valueClass = 'text-paper', href }) {
  const Tag = href ? 'a' : 'div'
  return (
    <Tag
      href={href}
      className={`block bg-card border border-edge rounded-xl px-5 py-4 ${
        href ? 'hover:border-lava/40 hover:bg-raised transition-all' : ''
      }`}
    >
      <p className="text-xs text-soft mb-2 uppercase tracking-wider">{label}</p>
      <p className={`text-2xl font-mono font-bold tabular leading-none ${valueClass}`}>
        {value ?? '—'}
      </p>
    </Tag>
  )
}

function timeAgo(isoString) {
  if (!isoString) return '—'
  const diff = (Date.now() - new Date(isoString).getTime()) / 1000
  if (diff < 60) return 'agora'
  if (diff < 3600) return `há ${Math.floor(diff / 60)} min`
  if (diff < 86400) return `há ${Math.floor(diff / 3600)} h`
  return `há ${Math.floor(diff / 86400)} dias`
}

export default function Home() {
  const [languages, setLanguages] = useState([])
  const [loading, setLoading] = useState(true)
  const [collector, setCollector] = useState(null)
  const [trending, setTrending] = useState([])

  useEffect(() => {
    getLanguages()
      .then((d) => setLanguages(d?.data ?? []))
      .finally(() => setLoading(false))
    getCollectorStatus().then(setCollector)
    getSignalsTrending(7, false, 5)
      .then((d) => setTrending(d?.data ?? []))
      .catch(() => {})
  }, [])

  const totalRepos = languages.reduce((sum, l) => sum + l.repository_count, 0)
  // Most recent finished run across every source (GitHub's last_run as fallback).
  const lastFinished =
    (collector?.sources ?? [])
      .map((s) => s.last_run?.finished_at)
      .filter(Boolean)
      .sort()
      .at(-1) ?? collector?.last_run?.finished_at
  const sources = collector?.sources ?? []
  const failing = failingSources(sources)
  const activeSources = sources.filter((s) => s.enabled).length

  return (
    <div className="space-y-14">
      {/* Hero */}
      <section className="pt-8 pb-4">
        <h1 className="mb-5">
          <img
            src="/logo/svg/horizontal/meridian-horizontal-reverse.svg"
            alt="Meridian"
            className="h-14 w-auto"
          />
        </h1>
        <p className="text-soft text-base max-w-xl leading-relaxed">
          Um radar de tendências e dores do ecossistema dev. Sinais do GitHub, Hacker News, dev.to e Stack Overflow cruzados com a demanda do mercado de trabalho, para mostrar o que está crescendo e o que as pessoas pedem e ninguém resolveu.
        </p>
        <div className="flex gap-3 mt-6">
          <Link
            to="/signals"
            className="px-4 py-2 bg-lava text-white text-sm rounded-lg font-medium hover:bg-lava-hover transition-colors"
          >
            Ver sinais
          </Link>
          <Link
            to="/search"
            className="px-4 py-2 bg-card border border-edge text-sm rounded-lg font-medium text-paper hover:border-lava/50 hover:text-lava transition-colors"
          >
            Buscar repositórios
          </Link>
        </div>
      </section>

      {/* Stats row */}
      <section>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <StatCard
            label="Repositórios monitorados"
            value={totalRepos > 0 ? totalRepos.toLocaleString() : '—'}
          />
          <StatCard
            label="Linguagens ativas"
            value={languages.length > 0 ? languages.length : '—'}
          />
          <StatCard
            label="Última coleta"
            value={timeAgo(lastFinished)}
          />
          <StatCard
            label="Fontes"
            href="#fontes"
            value={
              activeSources === 0
                ? '—'
                : failing.length === 0
                  ? `${activeSources} ok`
                  : `${failing.length} com falha`
            }
            valueClass={
              activeSources === 0 ? 'text-soft' : failing.length === 0 ? 'text-up' : 'text-lava'
            }
          />
        </div>
      </section>

      {/* Trending topics this week */}
      {trending.length > 0 && (
        <section>
          <div className="flex items-center justify-between mb-4">
            <p className="text-xs uppercase tracking-widest text-soft">
              Temas em alta esta semana
            </p>
            <Link
              to="/signals"
              className="text-xs text-soft hover:text-lava transition-colors"
            >
              Ver todos
            </Link>
          </div>
          <div className="space-y-2">
            {trending.map((topic, i) => {
              // Best-scoring source's top signal, as an example of what drives the topic.
              const lead = [...topic.sources].sort((a, b) => b.score - a.score)[0]
              const score = Math.round(topic.score * 100)
              return (
                <Link
                  key={topic.theme}
                  to="/signals?tab=trending"
                  className="flex items-center gap-4 bg-card border border-edge rounded-xl px-5 py-3.5 hover:border-lava/40 hover:bg-raised transition-all"
                >
                  <span className="text-xs font-mono text-soft w-4 shrink-0">
                    {i + 1}
                  </span>
                  <span className="px-2 py-0.5 rounded text-xs font-medium bg-raised text-paper border border-edge shrink-0">
                    {topic.theme}
                  </span>
                  <div className="flex-1 min-w-0">
                    <p className="text-xs text-soft truncate">
                      {lead ? (
                        <>
                          <span className="font-mono">{lead.source}</span>
                          {' · '}
                          {lead.top_signal.title}
                        </>
                      ) : (
                        '—'
                      )}
                    </p>
                  </div>
                  {topic.trending && (
                    <span className="hidden sm:inline px-2 py-0.5 rounded text-xs font-medium bg-lava-dim text-lava border border-lava/30 shrink-0">
                      trending
                    </span>
                  )}
                  <span className="hidden sm:inline text-xs text-soft shrink-0">
                    {topic.source_count} {topic.source_count === 1 ? 'fonte' : 'fontes'}
                  </span>
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="hidden sm:block h-1 w-16 bg-raised rounded-full overflow-hidden">
                      <div className="h-full bg-lava rounded-full" style={{ width: `${score}%` }} />
                    </div>
                    <span className="font-mono text-sm text-paper tabular w-7 text-right">
                      {score}
                    </span>
                  </div>
                </Link>
              )
            })}
          </div>
        </section>
      )}

      {/* Divider */}
      <div className="border-t border-edge" />

      {/* Languages grid */}
      <section>
        <p className="text-xs uppercase tracking-widest text-soft mb-6">
          Linguagens coletadas
        </p>

        {loading ? (
          <div className="flex justify-center py-20">
            <Spinner size="lg" />
          </div>
        ) : languages.length === 0 ? (
          <div className="text-center py-20 text-soft text-sm">
            Nenhuma linguagem coletada ainda.
            <br />
            <span className="text-xs text-edge mt-1 block">
              Aguarde o primeiro ciclo do collector ou configure a variável LANGUAGES.
            </span>
          </div>
        ) : (
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 gap-3">
            {languages.map(({ language, repository_count, demand_score }) => (
              <Link
                key={language}
                to={`/ranking/${language}`}
                className="group bg-card border border-edge rounded-xl p-5 hover:border-lava/40 hover:bg-raised transition-all"
              >
                <div className="mb-4">
                  <LanguageBadge language={language} />
                </div>
                <p className="font-mono text-2xl font-bold text-paper tabular leading-none">
                  {repository_count.toLocaleString()}
                </p>
                <p className="text-xs text-soft mt-1.5">repos</p>

                <div
                  className="mt-3 pt-3 border-t border-edge"
                  title="Demanda no mercado de trabalho (0-100): percentil da stack entre as fontes de vagas, comparável entre linguagens"
                >
                  <p className="font-mono text-sm font-semibold text-paper tabular leading-none">
                    {demand_score != null ? Math.round(demand_score * 100) : '—'}
                  </p>
                  <div className="h-1 w-full bg-raised rounded-full overflow-hidden mt-2">
                    <div
                      className="h-full bg-lava rounded-full"
                      style={{ width: `${Math.round((demand_score ?? 0) * 100)}%` }}
                    />
                  </div>
                  <p className="text-xs text-soft mt-1.5">demanda de mercado</p>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>

      {/* Per-source collector status */}
      {sources.length > 0 && (
        <section id="fontes" className="scroll-mt-20">
          <div className="flex items-baseline justify-between mb-6">
            <p className="text-xs uppercase tracking-widest text-soft">Status das fontes</p>
            <p className="text-xs text-soft">
              {failing.length === 0
                ? 'todas as fontes ativas em dia'
                : `${failing.length} de ${activeSources} fontes ativas precisam de atenção`}
            </p>
          </div>
          <SourceStatusPanel sources={sources} />
        </section>
      )}
    </div>
  )
}
