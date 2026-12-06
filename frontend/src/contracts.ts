export const lengths = ['Short', 'Medium', 'Long'] as const
export const tasks = ['general', 'reasoning', 'coding', 'agentic', 'instruction', 'long_context', 'factual'] as const
export const reasoningLevels = ['any', 'default', 'minimal', 'low', 'medium', 'high'] as const
export const providers = ['OpenAI', 'Google', 'Anthropic', 'Meta', 'DeepSeek', 'xAI', 'Mistral AI', 'Moonshot'] as const

export type UseCase = {
  id: string
  description?: string
  business: { requests_per_day: number; min_quality: number }
  design: { answer_length: typeof lengths[number]; max_response_s?: number }
  dev: {
    task: typeof tasks[number]
    allowed_providers: string[]
    reasoning_level: typeof reasoningLevels[number]
  }
}

export type Spec = {
  project: string
  baseline_model: string
  budget?: { max_co2_kg_per_year: number }
  use_cases: UseCase[]
}

export type Decision = {
  model: string
  api_id: string
  provider: string
  host: string
  reasoning_level: string
  score: number
  quality_floor: number
  energy_wh: number
  energy_wh_std: number | null
  carbon_g: number
  water_ml: number
  response_time_s: number | null
}

export type Footprint = {
  energy_kwh: number
  carbon_kg: number
  water_l: number
  range_pct?: number
}
export type Savings = { energy: number; carbon: number; water: number }
export type Impact = { footprint_year: Footprint; baseline_year: Footprint; savings_pct: Savings }
type CaseDecision = Impact & { id: string; decision: Decision; alternatives: Decision[] }
type CaseError = { id: string; error: { constraint: string; message: string } }

export type Report = {
  status: 'ok' | 'over_budget' | 'infeasible'
  snapshot_date: string
  baseline_model: string
  use_cases: (CaseDecision | CaseError)[]
  totals: Impact & { equivalents?: Record<string, number> }
  budget: { max_co2_kg_per_year: number | null; actual_co2_kg_per_year: number; passed: boolean }
  routing_yaml: string
}

export function newUseCase(): UseCase {
  return {
    id: '',
    business: { requests_per_day: 0, min_quality: 0.85 },
    design: { answer_length: 'Short', max_response_s: 4 },
    dev: { task: 'general', allowed_providers: [], reasoning_level: 'any' },
  }
}

export const initialSpec: Spec = {
  project: '',
  baseline_model: 'GPT-5 (high)',
  use_cases: [newUseCase()],
}
