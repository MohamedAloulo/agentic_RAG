import { StrictMode, useEffect, useRef, useState, type ChangeEvent, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import {
  AlertCircle, ArrowRight, BarChart3, CheckCircle2, ChevronDown, Download, Droplets,
  FileText, Leaf, Plus, Trash2, Upload, Zap,
} from 'lucide-react'
import {
  initialSpec, lengths, newUseCase, providers, reasoningLevels, tasks,
  type Decision, type Report, type Spec, type UseCase,
} from './contracts'
import { apiUrl, downloadSpec, downloadYaml, evaluateSpec, importSpec, validateSpec } from './io'
import './styles.css'

const count = new Intl.NumberFormat('en', { maximumFractionDigits: 2 })
const formatNumber = (value: number | null | undefined) =>
  typeof value === 'number' && Number.isFinite(value) ? count.format(value) : '—'
const inputNumber = (event: ChangeEvent<HTMLInputElement>) => event.target.valueAsNumber
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'An unexpected error occurred.'
const outputTokens = { Short: 300, Medium: 1000, Long: 1500 }
const taskNames = { general: 'General', reasoning: 'Reasoning', coding: 'Coding', agentic: 'Agentic', instruction: 'Instruction following', long_context: 'Long context', factual: 'Factual' }

function UseCaseForm({ value, index, onChange, onRemove }: {
  value: UseCase; index: number; onChange: (value: UseCase) => void; onRemove?: () => void
}) {
  const updateBusiness = (fields: Partial<UseCase['business']>) => onChange({ ...value, business: { ...value.business, ...fields } })
  const updateDesign = (fields: Partial<UseCase['design']>) => onChange({ ...value, design: { ...value.design, ...fields } })
  const updateDev = (fields: Partial<UseCase['dev']>) => onChange({ ...value, dev: { ...value.dev, ...fields } })
  const selectedProviders = value.dev.allowed_providers
  const providerOptions = [...new Set<string>([...providers, ...selectedProviders])]

  function toggleProvider(provider: string) {
    updateDev({ allowed_providers: selectedProviders.includes(provider)
      ? selectedProviders.filter(name => name !== provider) : [...selectedProviders, provider] })
  }

  return (
    <article className="use-case">
      <div className="use-case-header">
        <h3>Use case {index + 1}</h3>
        {onRemove && <button type="button" className="icon-button" aria-label={'Remove use case ' + (index + 1)} onClick={onRemove}><Trash2 size={16} /></button>}
      </div>
      <label>Use case ID
        <input value={value.id} placeholder="support_summary" onChange={event => onChange({ ...value, id: event.target.value })} />
      </label>

      <fieldset className="role business">
        <legend>Business</legend>
        <div className="fields">
          <label>Requests per day
            <input type="number" min="1" step="1" value={value.business.requests_per_day || ''} placeholder="1,000" onChange={event => updateBusiness({ requests_per_day: inputNumber(event) })} />
          </label>
          <label>Quality floor
            <div className="with-unit">
              <input type="number" min="0" max="100" step="any" value={Number.isFinite(value.business.min_quality) ? Number((value.business.min_quality * 100).toFixed(6)) : ''} onChange={event => updateBusiness({ min_quality: inputNumber(event) / 100 })} />
              <span aria-hidden="true">%</span>
            </div>
          </label>
        </div>
        <p className="hint">Share of the best dataset benchmark score for this task and output length.</p>
      </fieldset>

      <fieldset className="role design">
        <legend>Design</legend>
        <div className="fields">
          <label>Output length
            <select value={value.design.answer_length} onChange={event => updateDesign({ answer_length: event.target.value as UseCase['design']['answer_length'] })}>
              {lengths.map(length => <option key={length}>{length}</option>)}
            </select>
          </label>
          <label>Maximum response time
            <div className="with-unit">
              <input type="number" min="0" step="any" value={Number.isFinite(value.design.max_response_s) ? value.design.max_response_s : ''} placeholder="Optional" onChange={event => updateDesign({ max_response_s: event.target.value === '' ? undefined : inputNumber(event) })} />
              <span aria-hidden="true">s</span>
            </div>
          </label>
        </div>
        <p className="hint">{formatNumber(outputTokens[value.design.answer_length])} generated tokens. The time limit applies to the full response.</p>
      </fieldset>

      <fieldset className="role engineering">
        <legend>Engineering</legend>
        <div className="fields">
          <label>Task
            <select value={value.dev.task} onChange={event => updateDev({ task: event.target.value as UseCase['dev']['task'] })}>
              {tasks.map(task => <option key={task} value={task}>{taskNames[task]}</option>)}
            </select>
          </label>
          <label>Reasoning level
            <select value={value.dev.reasoning_level} onChange={event => updateDev({ reasoning_level: event.target.value as UseCase['dev']['reasoning_level'] })}>
              {reasoningLevels.map(level => <option key={level} value={level}>{level[0].toUpperCase() + level.slice(1)}</option>)}
            </select>
          </label>
        </div>
        <details className="provider-picker">
          <summary>Allowed providers <span>{selectedProviders.length ? selectedProviders.length + ' selected' : 'All'}</span><ChevronDown size={14} aria-hidden="true" /></summary>
          <div className="provider-options">
            {providerOptions.map(provider => <label key={provider}><input type="checkbox" checked={selectedProviders.includes(provider)} onChange={() => toggleProvider(provider)} />{provider}</label>)}
          </div>
        </details>
      </fieldset>
    </article>
  )
}

const metrics = [
  { name: 'Energy', field: 'energy_kwh', savings: 'energy', unit: 'kWh', icon: Zap },
  { name: 'Carbon', field: 'carbon_kg', savings: 'carbon', unit: 'kg CO₂e', icon: Leaf },
  { name: 'Water', field: 'water_l', savings: 'water', unit: 'L', icon: Droplets },
] as const

function DecisionDetails({ decision }: { decision: Decision }) {
  return <dl className="decision-metrics">
    <div><dt>Score / floor</dt><dd>{formatNumber(decision.score)} / {formatNumber(decision.quality_floor)}</dd></div>
    <div><dt>Energy / request</dt><dd>{formatNumber(decision.energy_wh)}{decision.energy_wh_std == null ? '' : ' ± ' + formatNumber(decision.energy_wh_std)} Wh</dd></div>
    <div><dt>Response time</dt><dd>{formatNumber(decision.response_time_s)}{decision.response_time_s == null ? '' : ' s'}</dd></div>
  </dl>
}

const equivalentNames: Record<string, string> = {
  households: 'Household energy equivalents', universities: 'University energy equivalents',
  cars: 'Annual car emissions equivalents', flights: 'Atlantic flight emissions equivalents',
  pools: 'Olympic pools', people: 'Annual drinking water equivalents',
}

function ReportView({ report }: { report: Report }) {
  const incomplete = report.status === 'infeasible'
  const limit = report.budget.max_co2_kg_per_year
  const verdict = incomplete ? 'Some use cases have no model' :
    limit === null ? 'No carbon budget set' :
      report.budget.passed ? 'Within carbon budget' : 'Over carbon budget'
  return (
    <div className="report-content">
      <div className={'budget-result ' + (report.budget.passed ? 'pass' : 'fail')}>
        {report.budget.passed ? <CheckCircle2 size={20} aria-hidden="true" /> : <AlertCircle size={20} aria-hidden="true" />}
        <div><strong>{verdict}</strong>
          <span>{formatNumber(report.budget.actual_co2_kg_per_year)}{limit === null ? '' : ' of ' + formatNumber(limit)} kg CO₂e / year</span></div>
      </div>
      <section className="report-block" aria-labelledby="impact-heading">
        <h3 id="impact-heading">{incomplete ? 'Partial annual footprint' : 'Estimated annual footprint'}</h3>
        <p className="hint">Compared with {report.baseline_model} · snapshot {report.snapshot_date}</p>
        <dl className="impact-list">
          {metrics.map(({ name, field, savings, unit, icon: Icon }) => {
            const selected = report.totals.footprint_year[field]
            const baseline = report.totals.baseline_year[field]
            const delta = report.totals.savings_pct[savings]
            const scale = Math.max(selected, baseline)
            const selectedWidth = scale > 0 ? Math.max(0, Math.min(100, selected / scale * 100)) : 0
            const baselineWidth = scale > 0 ? Math.max(0, Math.min(100, baseline / scale * 100)) : 0
            return <div className="impact-row" key={field}>
              <dt><Icon size={16} aria-hidden="true" />{name}</dt>
              <dd>
                <div className="impact-values"><strong>{formatNumber(selected)} {unit}</strong><span>Baseline {formatNumber(baseline)} {unit}</span></div>
                <div className="impact-bars" aria-hidden="true"><i style={{ width: selectedWidth + '%' }} /><i style={{ width: baselineWidth + '%' }} /></div>
                {Number.isFinite(delta) && <span className={'impact-delta ' + (delta < 0 ? 'increase' : '')}>{formatNumber(Math.abs(delta))}% {delta < 0 ? 'higher' : delta === 0 ? 'change' : 'lower'}</span>}
              </dd>
            </div>
          })}
        </dl>
        {report.totals.equivalents && Object.keys(report.totals.equivalents).length > 0 &&
          <details className="equivalents"><summary>Everyday equivalents</summary><dl>{Object.entries(report.totals.equivalents).map(([key, value]) =>
            <div key={key}><dt>{equivalentNames[key] ?? key.replaceAll('_', ' ')}</dt><dd>{formatNumber(value)}</dd></div>
          )}</dl></details>}
      </section>

      <section className="report-block" aria-labelledby="decisions-heading">
        <h3 id="decisions-heading">Model decisions</h3>
        {report.use_cases.map(entry => 'error' in entry ? <article className="decision" key={entry.id}>
          <div className="decision-heading"><span>{entry.id}</span><strong>No eligible model</strong><small>{entry.error.message}</small></div>
        </article> : <article className="decision" key={entry.id}>
          <div className="decision-heading"><span>{entry.id}</span><strong>{entry.decision.model}</strong><small>{entry.decision.provider}{entry.decision.host ? ' · ' + entry.decision.host : ''}</small></div>
          <DecisionDetails decision={entry.decision} />
          {entry.alternatives.length > 0 && <details className="alternatives"><summary>{entry.alternatives.length} alternatives</summary>
            {entry.alternatives.map(item => <div className="alternative" key={item.model + ':' + item.api_id + ':' + item.host}>
              <strong>{item.model}</strong><DecisionDetails decision={item} />
            </div>)}
          </details>}
        </article>)}
      </section>
    </div>
  )
}

function App() {
  const [spec, setSpec] = useState(initialSpec)
  const [report, setReport] = useState<{ spec: string; value: Report }>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [running, setRunning] = useState(false)
  const upload = useRef<HTMLInputElement>(null)
  const request = useRef<AbortController | null>(null)
  const nextUseCaseKey = useRef(1)
  const [useCaseKeys, setUseCaseKeys] = useState([0])

  useEffect(() => () => request.current?.abort(), [])
  const stale = report !== undefined && report.spec !== JSON.stringify(spec)

  function updateSpec(next: Spec) {
    setSpec(next)
    setError('')
    setNotice('')
  }

  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.currentTarget.files?.[0]
    event.currentTarget.value = ''
    if (!file) return
    try {
      const imported = importSpec(await file.text())
      setUseCaseKeys(imported.use_cases.map(() => nextUseCaseKey.current++))
      updateSpec(imported)
      setNotice('Imported ' + file.name)
    } catch (problem) {
      setError(errorMessage(problem))
      setNotice('')
    }
  }

  function exportSpec() {
    try {
      downloadSpec(spec)
      setError('')
      setNotice('Exported spec.yaml')
    } catch (problem) {
      setError(errorMessage(problem))
      setNotice('')
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (request.current) return
    setError('')
    setNotice('')
    let cleaned: Spec
    try {
      cleaned = validateSpec(spec)
    } catch (problem) {
      setError(errorMessage(problem))
      return
    }

    const controller = new AbortController()
    request.current = controller
    setRunning(true)
    const fingerprint = JSON.stringify(spec)
    try {
      const result = await evaluateSpec(cleaned, controller.signal)
      setReport({ spec: fingerprint, value: result })
    } catch (problem) {
      if (!controller.signal.aborted) setError(errorMessage(problem))
    } finally {
      if (request.current === controller) {
        request.current = null
        setRunning(false)
      }
    }
  }

  return (
    <>
      <a className="skip-link" href="#main">Skip to content</a>
      <header className="topbar">
        <div className="frame topbar-content">
          <a className="brand" href="#main"><span className="brand-icon"><Leaf size={20} aria-hidden="true" /></span>GreenSpec</a>
          <span className="topbar-label">LLM model evaluation</span>
        </div>
      </header>
      <main id="main" className="frame">
        <section className="intro" aria-labelledby="page-title">
          <div><h1 id="page-title">Feature specification</h1><p>Set your quality, response time, and carbon requirements before choosing a model.</p></div>
          <div className="file-actions">
            <input ref={upload} type="file" accept=".yaml,.yml,application/yaml,text/yaml" hidden onChange={importFile} />
            <button className="button secondary" type="button" onClick={() => upload.current?.click()}><Upload size={16} aria-hidden="true" />Import YAML</button>
            <button className="button secondary" type="button" onClick={exportSpec}><Download size={16} aria-hidden="true" />Export YAML</button>
          </div>
        </section>

        <div className="workspace">
          <form className="panel spec-panel" onSubmit={submit} noValidate>
            <div className="panel-heading"><span className="heading-icon"><FileText size={19} aria-hidden="true" /></span><h2>Spec editor</h2></div>
            <div className="spec-content">
              <div className="project-fields">
                <label>Project name
                  <input value={spec.project} placeholder="Acme support app" onChange={event => updateSpec({ ...spec, project: event.target.value })} />
                </label>
                <div className="fields">
                  <label>Baseline model
                    <input value={spec.baseline_model} onChange={event => updateSpec({ ...spec, baseline_model: event.target.value })} />
                  </label>
                  <label>Annual carbon budget
                    <div className="with-unit">
                      <input type="number" min="0" step="any" value={spec.budget?.max_co2_kg_per_year ?? ''} placeholder="Optional" onChange={event => updateSpec({ ...spec, budget: event.target.value === '' ? undefined : { max_co2_kg_per_year: inputNumber(event) } })} />
                      <span aria-hidden="true">kg CO₂e</span>
                    </div>
                  </label>
                </div>
              </div>
              <div className="use-case-list">
                {spec.use_cases.map((item, index) => <UseCaseForm key={useCaseKeys[index]} value={item} index={index}
                  onChange={value => updateSpec({ ...spec, use_cases: spec.use_cases.map((entry, i) => i === index ? value : entry) })}
                  onRemove={spec.use_cases.length > 1 ? () => {
                    setUseCaseKeys(useCaseKeys.filter((_, i) => i !== index))
                    updateSpec({ ...spec, use_cases: spec.use_cases.filter((_, i) => i !== index) })
                  } : undefined} />)}
              </div>
              <button type="button" className="button add-button" onClick={() => {
                setUseCaseKeys([...useCaseKeys, nextUseCaseKey.current++])
                updateSpec({ ...spec, use_cases: [...spec.use_cases, newUseCase()] })
              }}><Plus size={17} aria-hidden="true" />Add use case</button>
            </div>
            <div className="form-footer">
              {error && <p className="form-error" role="alert"><AlertCircle size={17} aria-hidden="true" />{error}</p>}
              {notice && <p className="notice" role="status">{notice}</p>}
              <button type="submit" className="button primary" disabled={running}>{running ? 'Evaluating…' : 'Evaluate spec'}<ArrowRight size={17} aria-hidden="true" /></button>
            </div>
          </form>

          <section className="panel report-panel" aria-labelledby="report-heading" aria-busy={running}>
            <div className="panel-heading report-heading">
              <span className="heading-icon"><BarChart3 size={19} aria-hidden="true" /></span><h2 id="report-heading">Evaluation report</h2>
              {report && <button type="button" className="button secondary routing-button" disabled={running || stale || report.value.status === 'infeasible' || !report.value.routing_yaml.trim()}
                onClick={() => downloadYaml('routing.yaml', report.value.routing_yaml)}><Download size={15} aria-hidden="true" />Routing YAML</button>}
            </div>
            {stale && <p className="stale" role="status"><AlertCircle size={17} aria-hidden="true" />The spec has changed. Evaluate it again to refresh this report.</p>}
            {report ? <ReportView report={report.value} /> : <div className="empty-report">
              <span className="empty-icon"><BarChart3 size={29} aria-hidden="true" /></span>
              <h3>{running ? 'Evaluating your spec' : 'No evaluation yet'}</h3>
              <p>{running ? 'Waiting for the GreenSpec API.' : 'Evaluate a spec to see recommended models, baseline savings, and your carbon budget result.'}</p>
              <span className="endpoint">API <code>{apiUrl}</code></span>
            </div>}
          </section>
        </div>
      </main>
    </>
  )
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
