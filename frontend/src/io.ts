import { parse, stringify } from 'yaml'
import { lengths, reasoningLevels, tasks, type Report, type Spec } from './contracts'

function object(value: unknown, path: string): Record<string, unknown> {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) throw new Error(path + ' must be a mapping.')
  return value as Record<string, unknown>
}

function text(value: unknown, path: string): string {
  if (typeof value !== 'string' || !value.trim()) throw new Error(path + ' is required.')
  return value.trim()
}

function number(value: unknown, path: string, min: number, max = Infinity): number {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < min || value > max) {
    const range = Number.isFinite(max) ? 'between ' + min + ' and ' + max : 'at least ' + min
    throw new Error(path + ' must be a number ' + range + '.')
  }
  return value
}

function positive(value: unknown, path: string, max = Infinity): number {
  const parsed = number(value, path, 0, max)
  if (parsed === 0) throw new Error(path + ' must be greater than zero.')
  return parsed
}

function choice<T extends string>(value: unknown, options: readonly T[], path: string): T {
  const match = options.find(option => value === option)
  if (match === undefined) throw new Error(path + ' must be one of ' + options.join(', ') + '.')
  return match
}

export function validateSpec(value: unknown): Spec {
  const spec = object(value, 'Spec')
  const project = text(spec.project, 'Project name')
  const baseline = text(spec.baseline_model ?? 'GPT-5 (high)', 'Baseline model')
  const budget = spec.budget == null ? undefined : {
    max_co2_kg_per_year: positive(object(spec.budget, 'budget').max_co2_kg_per_year, 'Annual carbon budget'),
  }
  if (!Array.isArray(spec.use_cases) || spec.use_cases.length === 0) throw new Error('Add at least one use case.')

  const identifiers = new Set<string>()
  const useCases = spec.use_cases.map((entry, index) => {
    const path = 'Use case ' + (index + 1)
    const useCase = object(entry, path)
    const id = text(useCase.id, path + ' ID')
    if (!/^[a-z][a-z0-9_]*$/.test(id)) throw new Error(path + ' ID must use lowercase snake_case.')
    if (identifiers.has(id)) throw new Error('Use case IDs must be unique. Duplicate: ' + id + '.')
    identifiers.add(id)
    const business = object(useCase.business, path + ' business')
    const design = object(useCase.design, path + ' design')
    const dev = object(useCase.dev, path + ' dev')
    const requests = number(business.requests_per_day, path + ' requests per day', 1)
    if (!Number.isSafeInteger(requests)) throw new Error(path + ' requests per day must be a whole number.')
    const allowed = dev.allowed_providers ?? []
    if (!Array.isArray(allowed) || allowed.some(provider => typeof provider !== 'string' || !provider.trim())) {
      throw new Error(path + ' allowed providers must be a list of names.')
    }
    const response = design.max_response_s == null ? undefined : positive(design.max_response_s, path + ' maximum response time')
    const description = useCase.description == null ? undefined : text(useCase.description, path + ' description')
    return {
      id,
      ...(description === undefined ? {} : { description }),
      business: { requests_per_day: requests, min_quality: positive(business.min_quality, path + ' quality floor', 1) },
      design: { answer_length: choice(design.answer_length, lengths, path + ' answer length'), ...(response === undefined ? {} : { max_response_s: response }) },
      dev: {
        task: choice(dev.task, tasks, path + ' task'),
        reasoning_level: choice(dev.reasoning_level ?? 'any', reasoningLevels, path + ' reasoning level'),
        allowed_providers: [...new Set<string>(allowed.map(provider => provider.trim()))],
      },
    }
  })
  return { project, baseline_model: baseline, ...(budget === undefined ? {} : { budget }), use_cases: useCases }
}

export function importSpec(source: string): Spec {
  return validateSpec(parse(source, { maxAliasCount: 25 }))
}

export function downloadYaml(filename: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: 'application/yaml;charset=utf-8' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function downloadSpec(spec: Spec) {
  downloadYaml('spec.yaml', stringify(validateSpec(spec)))
}

export const apiUrl = (import.meta.env.VITE_API_URL?.trim() || 'http://localhost:8000').replace(/\/+$/, '')

function messageFromApi(body: unknown): string | undefined {
  if (typeof body !== 'object' || body === null || !('detail' in body)) return
  const detail = body.detail
  if (typeof detail === 'string') return detail
  if (typeof detail === 'object' && detail !== null && 'errors' in detail && Array.isArray(detail.errors)) {
    return detail.errors.filter((error): error is string => typeof error === 'string').join(' ')
  }
  if (Array.isArray(detail)) {
    const messages = detail.flatMap(issue => {
      if (typeof issue !== 'object' || issue === null || typeof issue.msg !== 'string') return []
      const path = Array.isArray(issue.loc) ? issue.loc.filter((part: string) => part !== 'body').join('.') : ''
      return [path ? path + ' — ' + issue.msg : issue.msg]
    })
    return messages.join(' ')
  }
}

export async function evaluateSpec(spec: Spec, signal: AbortSignal): Promise<Report> {
  let response: Response
  try {
    response = await fetch(apiUrl + '/evaluate', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(spec), signal,
    })
  } catch (error) {
    if (signal.aborted) throw error
    throw new Error('Could not reach the GreenSpec API at ' + apiUrl + '. Check that it is running and allows this frontend origin.')
  }

  const body: unknown = await response.json().catch(() => undefined)
  if (!response.ok) throw new Error(messageFromApi(body) || 'Evaluation failed (HTTP ' + response.status + ').')
  const report = object(body, 'Evaluation response')
  if (typeof report.routing_yaml !== 'string' || typeof report.snapshot_date !== 'string' ||
      typeof report.baseline_model !== 'string' || !Array.isArray(report.use_cases) ||
      !['ok', 'over_budget', 'infeasible'].includes(String(report.status)) ||
      report.use_cases.some(item => typeof item?.id !== 'string' ||
        (typeof item?.error?.message !== 'string' && (!item?.decision || !Array.isArray(item.alternatives)))) ||
      typeof (report.budget as Report['budget'] | undefined)?.passed !== 'boolean' ||
      !(report.totals as Report['totals'] | undefined)?.footprint_year ||
      !(report.totals as Report['totals'] | undefined)?.baseline_year ||
      !(report.totals as Report['totals'] | undefined)?.savings_pct) {
    throw new Error('The API response does not match the GreenSpec report format.')
  }
  return body as Report
}
