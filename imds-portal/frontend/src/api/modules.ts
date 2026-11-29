/** 模块/零件查询 API 封装。 */
import { api } from './http'

export interface ModuleRow {
  module_no: string
  module_no_raw: string
  project: string
  name_cn: string
  name_de: string
  drawing_no: string
  imds_main: string
  imds_version: string | null
  date_submitted: string | null
  date_approved: string | null
  status_std: string
  status_raw: string
  flow_source: string
  progress_state: string
  parts_total: number
  parts_done: number
}

export interface FlowRow {
  imds_main: string
  imds_version: string | null
  imds_raw: string
  project_phase: string
  weight_submitted_g: number | null
  weight_approved_g: number | null
  date_submitted: string | null
  date_approved: string | null
  status_std: string
  status_raw: string
  submit_code: string
  submit_org_name: string
  duns: string
  remark: string
  is_latest: boolean
  source: string
}

export interface ModuleDetail extends ModuleRow {
  weight_g: number | null
  vehicle_type: string
  slice_vehicle_code: string
  tooling_report_no: string
  aem_frozen: string
  drawing_date: string | null
  drawing_date_raw: string
  weight_raw: string
  remark: string
  parts_count: number
  parts_added: number
  flows: FlowRow[]
}

export interface PartRow {
  id: number
  module_no?: string
  project?: string
  ident: number
  part_no: string
  part_type: string
  ref_type: string
  qty: number | null
  wire_gauge: number | null
  ckd_lc: string
  supplier: string
  bmg: string
  imds_main: string
  imds_version: string | null
  elv_no?: string
  report_date?: string | null
  main_material?: string
  test_org?: string
  added_flag: boolean
  added_version: string | null
}

export interface Paged<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}

export interface ProjectInfo {
  id: number
  code: string
  name: string
  is_active: boolean
}

export function fetchModules(params: Record<string, string | number>): Promise<Paged<ModuleRow>> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== '' && v != null) qs.set(k, String(v))
  }
  return api(`/api/modules?${qs.toString()}`)
}

export function fetchModuleDetail(moduleNo: string): Promise<ModuleDetail> {
  return api(`/api/modules/${encodeURIComponent(moduleNo)}`)
}

export function fetchModuleParts(moduleNo: string): Promise<{ total: number; items: PartRow[] }> {
  return api(`/api/modules/${encodeURIComponent(moduleNo)}/parts`)
}

export function fetchParts(params: Record<string, string | number>): Promise<Paged<PartRow>> {
  const qs = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== '' && v != null) qs.set(k, String(v))
  }
  return api(`/api/parts?${qs.toString()}`)
}

export function fetchProjects(): Promise<{ items: ProjectInfo[] }> {
  return api('/api/projects')
}

export interface ModuleNoInfo {
  module_no: string
  name_cn: string
  parts_count: number
}

export function fetchModuleNos(): Promise<{ items: ModuleNoInfo[] }> {
  return api('/api/module-nos')
}
