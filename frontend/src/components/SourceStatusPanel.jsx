// Status por fonte do collector (dados de GET /collector/status → sources).

const GROUPS = [
  { title: 'Repositórios', match: (s) => s === 'github' },
  { title: 'Sinais', match: (s) => s.startsWith('signals:') },
  { title: 'Mercado de trabalho', match: (s) => s === 'adzuna' || s === 'remoteok' },
]

const LABELS = {
  github: 'GitHub',
  adzuna: 'Adzuna',
  remoteok: 'RemoteOK',
  'signals:github': 'GitHub',
  'signals:github_issues': 'GitHub Issues',
  'signals:stackoverflow': 'Stack Overflow',
  'signals:hackernews': 'Hacker News',
  'signals:devto': 'dev.to',
  'signals:reddit': 'Reddit',
}

const STATUS = {
  success: { label: 'ok', dot: 'bg-up', text: 'text-up' },
  partial: { label: 'parcial', dot: 'bg-amber-400', text: 'text-amber-400' },
  error: { label: 'erro', dot: 'bg-down', text: 'text-down' },
  running: { label: 'rodando', dot: 'bg-amber-400 animate-pulse', text: 'text-amber-400' },
  skipped: { label: 'pulada', dot: 'bg-soft', text: 'text-soft' },
  never_run: { label: 'nunca rodou', dot: 'bg-edge', text: 'text-soft' },
  disabled: { label: 'desativada', dot: 'bg-edge', text: 'text-soft' },
}

const FAILING = new Set(['error', 'partial'])

// Fontes ativas que precisam de atenção (falharam ou estão atrasadas).
export function failingSources(sources = []) {
  return sources.filter((s) => s.enabled && (FAILING.has(s.status) || s.overdue))
}

function relative(isoString) {
  if (!isoString) return '—'
  const diff = (new Date(isoString).getTime() - Date.now()) / 1000
  const abs = Math.abs(diff)
  let text
  if (abs < 60) return diff < 0 ? 'agora' : 'em instantes'
  if (abs < 3600) text = `${Math.floor(abs / 60)} min`
  else if (abs < 86400) text = `${Math.floor(abs / 3600)} h`
  else {
    const days = Math.floor(abs / 86400)
    text = `${days} ${days === 1 ? 'dia' : 'dias'}`
  }
  return diff < 0 ? `há ${text}` : `em ${text}`
}

function StatusPill({ status }) {
  const s = STATUS[status] ?? STATUS.never_run
  return (
    <span className={`inline-flex items-center gap-1.5 text-xs ${s.text}`}>
      <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />
      {s.label}
    </span>
  )
}

function Row({ label, children }) {
  return (
    <div className="flex justify-between gap-3">
      <dt className="text-soft">{label}</dt>
      <dd className="text-paper font-mono tabular text-right">{children}</dd>
    </div>
  )
}

function LanguageRuns({ runs }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {runs.map((r) => {
        const s = STATUS[r.status] ?? STATUS.never_run
        const tip = [
          `${r.language}: ${s.label}`,
          `iniciada ${relative(r.started_at)}`,
          r.items_collected != null ? `${r.items_collected} itens` : null,
          r.error_message,
        ]
          .filter(Boolean)
          .join('\n')
        return (
          <span
            key={r.language}
            title={tip}
            className="inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded bg-raised border border-edge text-xs text-paper"
          >
            <span className={`w-1.5 h-1.5 rounded-full ${s.dot}`} />
            {r.language}
          </span>
        )
      })}
    </div>
  )
}

function SourceCard({ source }) {
  const status = source.enabled ? source.status : 'disabled'
  const run = source.last_run
  const errors = (source.languages ?? []).filter((r) => r.error_message)
  // GitHub: the per-language errors; other sources: the last run's error.
  const errorMessage = errors.length
    ? `${errors.map((r) => r.language).join(', ')}: ${errors[0].error_message}`
    : FAILING.has(source.status)
      ? run?.error_message
      : null

  const border = !source.enabled
    ? 'border-edge'
    : source.status === 'error' || source.overdue
      ? 'border-down/40'
      : source.status === 'partial'
        ? 'border-amber-400/40'
        : 'border-edge'

  return (
    <div
      className={`bg-card border rounded-xl p-4 space-y-3 ${border} ${
        source.enabled ? '' : 'opacity-50'
      }`}
    >
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm font-medium text-paper truncate">
          {LABELS[source.source] ?? source.source}
        </p>
        <div className="flex items-center gap-2 shrink-0">
          {source.enabled && source.overdue && (
            <span className="text-xs text-down border border-down/40 rounded px-1.5">atrasada</span>
          )}
          <StatusPill status={status} />
        </div>
      </div>

      {source.enabled && (
        <dl className="space-y-1 text-xs">
          <Row label="Última execução">
            {run ? relative(run.finished_at ?? run.started_at) : '—'}
            {run?.items_collected != null && (
              <span className="text-soft"> · {run.items_collected.toLocaleString('pt-BR')} itens</span>
            )}
          </Row>
          <Row label="Último sucesso">{relative(source.last_success_at)}</Row>
          <Row label="Próxima (estimativa)">
            {source.next_run_estimate ? relative(source.next_run_estimate) : '—'}
          </Row>
          <Row label="Intervalo">a cada {source.interval_hours} h</Row>
        </dl>
      )}

      {source.languages?.length > 0 && <LanguageRuns runs={source.languages} />}

      {errorMessage && (
        <div
          className="bg-down/5 border border-down/20 rounded px-2 py-1.5"
          title={errorMessage}
        >
          <p className="text-xs font-mono text-down/90 line-clamp-2 break-all">{errorMessage}</p>
        </div>
      )}
    </div>
  )
}

export default function SourceStatusPanel({ sources }) {
  if (!sources?.length) return null
  return (
    <div className="space-y-6">
      {GROUPS.map((group) => {
        const items = sources.filter((s) => group.match(s.source))
        if (items.length === 0) return null
        return (
          <div key={group.title} className="space-y-2">
            <p className="text-xs text-soft">{group.title}</p>
            <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {items.map((s) => (
                <SourceCard key={s.source} source={s} />
              ))}
            </div>
          </div>
        )
      })}
    </div>
  )
}
