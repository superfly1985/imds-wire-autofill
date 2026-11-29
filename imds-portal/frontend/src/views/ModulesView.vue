<script setup lang="ts">
/**
 * 模块管理:左侧列表(搜索+筛选) / 右侧详情(顶部双标签:详细信息/零件信息)。
 * 详细信息分层次:头部(模块号+中文名+状态+进度) → 基础/图纸分组 → IMDS 流水。
 */
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import {
  NButton,
  NCard,
  NDescriptions,
  NDescriptionsItem,
  NEmpty,
  NInput,
  NProgress,
  NSelect,
  NTabs,
  NTabPane,
  NTag,
  NTable,
  useMessage,
} from 'naive-ui'
import {
  fetchModuleDetail,
  fetchModuleParts,
  fetchModules,
  fetchProjects,
  type ModuleDetail,
  type ModuleRow,
  type PartRow,
  type ProjectInfo,
} from '@/api/modules'
import {
  progressLabelKey,
  progressTagType,
  STATUS_STDS,
  statusLabelKey,
  statusTagType,
} from '@/utils/status'
import ImportButton from '@/components/ImportButton.vue'

const { t } = useI18n()
const message = useMessage()

// ---- 左侧列表 ----
const q = ref('')
const projectFilter = ref('')
const statusFilter = ref('')
const rows = ref<ModuleRow[]>([])
const total = ref(0)
const listLoading = ref(false)
const selected = ref<ModuleRow | null>(null)

const projects = ref<ProjectInfo[]>([])
const projectOptions = computed(() => [
  { label: t('common.all'), value: '' },
  ...projects.value.map((p) => ({ label: p.code, value: p.code })),
])
const statusOptions = computed(() => [
  { label: t('common.all'), value: '' },
  ...STATUS_STDS.map((s) => ({ label: t(statusLabelKey(s)), value: s })),
])

let searchTimer: number | undefined

async function loadList(): Promise<void> {
  listLoading.value = true
  try {
    const data = await fetchModules({
      q: q.value,
      project: projectFilter.value,
      status: statusFilter.value,
      page_size: 200,
    })
    rows.value = data.items
    total.value = data.total
    // 当前选中项若不在结果里,清掉右侧详情
    if (selected.value && !data.items.some((r) => r.module_no === selected.value?.module_no)) {
      selected.value = null
      detail.value = null
    }
  } finally {
    listLoading.value = false
  }
}

watch([q, projectFilter, statusFilter], () => {
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(loadList, 250)
})

function pick(row: ModuleRow): void {
  selected.value = row
  void loadDetail(row.module_no)
}

// ---- 右侧详情 ----
const detail = ref<ModuleDetail | null>(null)
const detailLoading = ref(false)
const parts = ref<PartRow[]>([])

async function loadDetail(moduleNo: string): Promise<void> {
  detailLoading.value = true
  try {
    const [d, p] = await Promise.all([fetchModuleDetail(moduleNo), fetchModuleParts(moduleNo)])
    detail.value = d
    parts.value = p.items
  } finally {
    detailLoading.value = false
  }
}

const detailProgressPct = computed(() => {
  if (!detail.value || !detail.value.parts_total) return 0
  return Math.round((detail.value.parts_added / detail.value.parts_total) * 100)
})

function imdsText(main: string, _version: string | null): string {
  // 版本已拆分为独立展示(verText),主号单独显示,不再拼 `主号/版本` 原始形态
  void _version
  return main || '—'
}

function verText(version: string | null): string {
  return version ? `v${version}` : ''
}

/** 用量单位:416-2 表惯例——导线/胶带按长度(米),其余原样(多为件数,原始数据无单位标注)。 */
const LENGTH_PART_TYPES = ['导线', '胶带']

function qtyUnit(p: { part_type: string | null }): string {
  return p.part_type && LENGTH_PART_TYPES.includes(p.part_type) ? ' m' : ''
}

function fmtDate(d: string | null): string {
  return d ?? '—'
}

function fmtWeight(w: number | null, raw: string): string {
  if (w != null) return `${w} g`
  return raw || '—'
}

async function copyText(text: string): Promise<void> {
  await navigator.clipboard.writeText(text)
  message.success(t('common.copied'))
}

onMounted(async () => {
  projects.value = (await fetchProjects()).items
  await loadList()
})
</script>

<template>
  <div class="modules-page">
    <!-- 全宽头部条:搜索 + 筛选 + 导入(每个控件带顶部标签) -->
    <div class="toolbar">
      <div class="tb-item tb-q">
        <span class="tb-label">{{ t('common.search') }}</span>
        <NInput
          v-model:value="q"
          size="small"
          clearable
          :placeholder="t('modules.phSearch')"
        />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('modules.tbProject') }}</span>
        <NSelect
          v-model:value="projectFilter"
          size="small"
          class="tb-sel"
          :options="projectOptions"
        />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('modules.tbStatus') }}</span>
        <NSelect
          v-model:value="statusFilter"
          size="small"
          class="tb-sel"
          :options="statusOptions"
        />
      </div>
      <div class="tb-item">
        <span class="tb-label tb-label-ghost">&nbsp;</span>
        <span class="count-line">{{ t('common.total', { n: total }) }}</span>
      </div>
      <div class="tb-spacer" />
      <div class="tb-item">
        <span class="tb-label tb-label-ghost">&nbsp;</span>
        <ImportButton
          @imported="() => { void loadList(); if (selected) void loadDetail(selected.module_no) }"
        />
      </div>
    </div>

    <div class="content">
      <!-- 左:列表 -->
      <aside class="list-panel">
      <div class="list-body" :class="{ loading: listLoading }">
        <button
          v-for="r in rows"
          :key="r.module_no"
          class="module-item"
          :class="{ active: selected?.module_no === r.module_no }"
          @click="pick(r)"
        >
          <div class="mi-line1">
            <span class="mi-no">{{ r.module_no }}</span>
            <NTag size="tiny" :type="statusTagType(r.status_std)" :bordered="false">
              {{ t(statusLabelKey(r.status_std)) }}
            </NTag>
          </div>
          <div class="mi-line2">
            <span class="mi-name">{{ r.name_cn || r.name_de || '—' }}</span>
            <span class="mi-project">{{ r.project }}</span>
          </div>
          <div class="mi-line3">
            <span class="mi-imds">
              {{ imdsText(r.imds_main || '—', r.imds_version) }}
              <span v-if="r.imds_version" class="mi-ver">{{ verText(r.imds_version) }}</span>
            </span>
            <span class="mi-dates">{{ fmtDate(r.date_submitted) }} → {{ fmtDate(r.date_approved) }}</span>
          </div>
        </button>
        <NEmpty v-if="!listLoading && rows.length === 0" class="list-empty" :description="t('common.empty')" />
      </div>
      </aside>

      <!-- 右:详情 -->
      <section class="detail-panel">
      <NEmpty
        v-if="!selected && !detailLoading"
        class="detail-empty"
        :description="t('modules.notSelected')"
      />
      <template v-else-if="detail">
        <NCard size="small" :bordered="true" class="detail-card">
          <!-- 头部:模块号+中文名+状态+进度(突出) -->
          <div class="head">
            <div class="head-left">
              <div class="head-no-row">
                <span class="head-no">{{ detail.module_no }}</span>
                <NButton size="tiny" quaternary @click="copyText(detail.module_no)">{{ t('common.copy') }}</NButton>
              </div>
              <div class="head-name">
                {{ detail.name_cn || detail.name_de || '—' }}
                <span v-if="detail.name_cn && detail.name_de" class="head-name-de">{{ detail.name_de }}</span>
              </div>
            </div>
            <div class="head-right">
              <div class="head-status">
                <span class="label">{{ t('modules.colStatus') }}</span>
                <NTag size="medium" :type="statusTagType(detail.status_std)" :bordered="false">
                  {{ t(statusLabelKey(detail.status_std)) }}
                </NTag>
              </div>
              <div class="head-progress">
                <span class="label">{{ t('progress.state') }}</span>
                <div class="progress-line">
                  <NTag size="small" :type="progressTagType(detail.progress_state)" :bordered="false">
                    {{ t(progressLabelKey(detail.progress_state)) }}
                  </NTag>
                  <NProgress
                    type="line"
                    :percentage="detailProgressPct"
                    :height="8"
                    :show-indicator="false"
                    class="progress-bar"
                  />
                  <span class="progress-num">
                    {{ t('progress.partsDone', { done: detail.parts_added, total: detail.parts_total }) }}
                  </span>
                </div>
              </div>
            </div>
          </div>

          <!-- 双标签:详细信息 / 零件信息 -->
          <NTabs type="line" size="medium" class="detail-tabs" animated>
            <NTabPane name="detail" :tab="t('modules.tabDetail')">
              <NDescriptions :column="3" size="small" label-placement="left" bordered class="desc">
                <NDescriptionsItem :label="t('modules.colProject')">{{ detail.project || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.rawModuleNo')">{{ detail.module_no_raw || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.nameDe')">{{ detail.name_de || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.drawingNo')">{{ detail.drawing_no || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.drawingDate')">{{ detail.drawing_date || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.vehicleType')">{{ detail.vehicle_type || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.weight')">{{ fmtWeight(detail.weight_g, detail.weight_raw) }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.sliceCode')">{{ detail.slice_vehicle_code || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.toolingReport')">{{ detail.tooling_report_no || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.aem')">{{ detail.aem_frozen || '—' }}</NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.partsCount')">
                  {{ detail.parts_added }} / {{ detail.parts_count }} ({{ t('modules.added') }})
                </NDescriptionsItem>
                <NDescriptionsItem :label="t('modules.remark')">{{ detail.remark || '—' }}</NDescriptionsItem>
              </NDescriptions>

              <!-- IMDS 流水:最新高亮 + 历史 -->
              <div class="flow-section" v-if="detail.flows.length">
                <div class="section-title">{{ t('modules.flowGroup') }} · {{ t('modules.latestFlow') }}</div>
                <div
                  v-for="f in detail.flows"
                  :key="`${f.imds_main}/${f.imds_version}`"
                  class="flow-card"
                  :class="{ latest: f.is_latest }"
                >
                  <div class="flow-line1">
                    <span class="flow-imds">{{ imdsText(f.imds_main, f.imds_version) }}
                      <span v-if="f.imds_version" class="flow-ver">{{ verText(f.imds_version) }}</span>
                    </span>
                    <NTag v-if="f.is_latest" size="tiny" type="primary" :bordered="false">latest</NTag>
                    <NTag size="tiny" :type="statusTagType(f.status_std)" :bordered="false">
                      {{ t(statusLabelKey(f.status_std)) }}
                    </NTag>
                    <NTag
                      size="tiny"
                      :type="f.source === 'website' ? 'success' : 'default'"
                      :bordered="false"
                      class="flow-source"
                    >
                      {{ f.source === 'website' ? t('modules.sourceWebsite') : t('modules.sourceImport') }}
                    </NTag>
                  </div>
                  <div class="flow-line2">
                    <span>{{ t('modules.colSubmitted') }}: {{ fmtDate(f.date_submitted) }}</span>
                    <span>{{ t('modules.colApproved') }}: {{ fmtDate(f.date_approved) }}</span>
                    <span v-if="f.submit_org_name">{{ t('modules.submitOrg') }}: {{ f.submit_code }}({{ f.submit_org_name }})</span>
                    <span v-if="f.duns">DUNS: {{ f.duns }}</span>
                    <span v-if="f.weight_submitted_g != null">{{ t('modules.weight') }}: {{ f.weight_submitted_g }}g</span>
                  </div>
                  <div v-if="f.remark" class="flow-remark">{{ f.remark }}</div>
                </div>
              </div>
            </NTabPane>

            <NTabPane name="parts" :tab="`${t('modules.tabParts')} (${detail.parts_count})`">
              <NTable size="small" :bordered="true" striped class="parts-table">
                <thead>
                  <tr>
                    <th>{{ t('modules.colIdent') }}</th>
                    <th>{{ t('modules.colPartNo') }}</th>
                    <th>{{ t('modules.colPartType') }}</th>
                    <th class="num">{{ t('modules.colQty') }}</th>
                    <th>{{ t('modules.colRefType') }}</th>
                    <th class="num">{{ t('modules.colWireGauge') }}</th>
                    <th>{{ t('parts.colCkd') }}</th>
                    <th>{{ t('modules.colSupplier') }}</th>
                    <th>{{ t('modules.colImds') }}</th>
                    <th>{{ t('parts.colVersion') }}</th>
                    <th>{{ t('modules.colAdded') }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="p in parts" :key="p.id">
                    <td>{{ p.ident }}</td>
                    <td class="mono">{{ p.part_no }}</td>
                    <td>{{ p.part_type }}</td>
                    <td class="num">{{ p.qty != null ? `${p.qty}${qtyUnit(p)}` : '—' }}</td>
                    <td>
                      <NTag size="tiny" :type="p.ref_type === 'weight' ? 'warning' : 'info'" :bordered="false">
                        {{ p.ref_type === 'weight' ? t('modules.refLength') : t('modules.refQuantity') }}
                      </NTag>
                    </td>
                    <td class="num">{{ p.wire_gauge ?? '—' }}</td>
                    <td>{{ p.ckd_lc || '—' }}</td>
                    <td>{{ p.supplier || '—' }}</td>
                    <td class="mono">{{ p.imds_main ? imdsText(p.imds_main, p.imds_version) : '—' }}</td>
                    <td>
                      <NTag v-if="p.imds_version" size="tiny" :bordered="false" type="info">{{ verText(p.imds_version) }}</NTag>
                      <span v-else>—</span>
                    </td>
                    <td>
                      <NTag v-if="p.added_flag" size="tiny" type="success" :bordered="false">
                        {{ t('modules.added') }}{{ p.added_version ? ` ${p.added_version}` : '' }}
                      </NTag>
                    </td>
                  </tr>
                </tbody>
              </NTable>
            </NTabPane>
          </NTabs>
        </NCard>
      </template>
      <div v-else class="detail-empty-spin">{{ t('common.loading') }}</div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.modules-page {
  display: flex;
  flex-direction: column;
  gap: 12px;
  height: 100%;
  min-height: 0;
}

/* ---- 全宽头部条 ---- */
.toolbar {
  flex: none;
  display: flex;
  align-items: flex-end;
  gap: 12px;
  padding: 10px 12px 8px;
  background: #f7f9fb;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  flex-wrap: wrap;
}
.tb-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}
.tb-label {
  font-size: 11px;
  color: #6c7683;
  line-height: 1;
  padding-left: 2px;
}
.tb-label-ghost {
  user-select: none;
}
.tb-q {
  width: 300px;
  min-width: 180px;
  flex: 1 1 220px;
  max-width: 420px;
}
.tb-q :deep(.n-input) {
  width: 100%;
}
.tb-sel {
  width: 140px;
  flex: none;
}
.tb-spacer {
  flex: 1;
}
.count-line {
  font-size: 12px;
  color: #6c7683;
  white-space: nowrap;
  padding: 0 4px 6px;
}

/* ---- 内容区:左列表 + 右详情 ---- */
.content {
  flex: 1;
  min-height: 0;
  display: flex;
  gap: 12px;
}

/* ---- 左列表 ---- */
.list-panel {
  width: 340px;
  flex: none;
  display: flex;
  flex-direction: column;
  background: #fbfcfd;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  overflow: hidden;
}
.list-body {
  flex: 1;
  overflow-y: auto;
  padding: 6px;
}
.list-body.loading {
  opacity: 0.55;
  pointer-events: none;
}
.module-item {
  display: block;
  width: 100%;
  text-align: left;
  border: 1px solid transparent;
  border-radius: 4px;
  background: transparent;
  padding: 7px 9px;
  cursor: pointer;
}
.module-item:hover {
  background: #eef3f8;
}
.module-item.active {
  background: #e6f0fd;
  border-color: rgba(32, 128, 240, 0.45);
}
.mi-line1 {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.mi-no {
  font-weight: 600;
  font-size: 12.5px;
  color: #1f2225;
  font-family: ui-monospace, monospace;
}
.mi-line2 {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  margin-top: 2px;
}
.mi-name {
  font-size: 12px;
  color: #3a3f45;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.mi-project {
  font-size: 11px;
  color: #8a94a0;
  flex: none;
}
.mi-line3 {
  display: flex;
  justify-content: space-between;
  gap: 6px;
  margin-top: 2px;
  font-size: 11px;
  color: #6c7683;
  font-family: ui-monospace, monospace;
}
.mi-dates {
  font-size: 10.5px;
  color: #9aa1a9;
}
.mi-ver {
  margin-left: 4px;
  font-size: 10px;
  font-weight: 600;
  color: #2080f0;
  background: rgba(32, 128, 240, 0.12);
  border-radius: 3px;
  padding: 0 4px;
}
.list-empty {
  margin-top: 40px;
}

/* ---- 右详情 ---- */
.detail-panel {
  flex: 1;
  min-width: 0;
  overflow-y: auto;
}
.detail-empty {
  margin-top: 80px;
}
.detail-empty-spin {
  margin-top: 60px;
  text-align: center;
  color: #8a94a0;
  font-size: 13px;
}
.detail-card {
  min-height: 100%;
}

/* 头部 */
.head {
  display: flex;
  justify-content: space-between;
  gap: 18px;
  padding: 4px 2px 14px;
  border-bottom: 1px solid #e9edf2;
  flex-wrap: wrap;
}
.head-left {
  min-width: 0;
}
.head-no-row {
  display: flex;
  align-items: center;
  gap: 6px;
}
.head-no {
  font-size: 22px;
  font-weight: 700;
  color: #1c2534;
  font-family: ui-monospace, monospace;
  letter-spacing: 0.5px;
}
.head-name {
  margin-top: 4px;
  font-size: 14px;
  color: #3a3f45;
}
.head-name-de {
  margin-left: 8px;
  font-size: 12px;
  color: #8a94a0;
}
.head-right {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: flex-end;
}
.head-status,
.head-progress {
  display: flex;
  align-items: center;
  gap: 8px;
}
.head-right .label {
  font-size: 12px;
  color: #8a94a0;
}
.head-status :deep(.n-tag) {
  font-size: 13px;
  padding: 0 12px;
}
.progress-line {
  display: flex;
  align-items: center;
  gap: 8px;
}
.progress-bar {
  width: 160px;
}
.progress-num {
  font-size: 12px;
  font-weight: 600;
  color: #2080f0;
  font-family: ui-monospace, monospace;
}

/* 描述列表 */
.desc {
  margin-top: 14px;
}
.detail-tabs {
  margin-top: 6px;
}

/* 流水 */
.flow-section {
  margin-top: 16px;
}
.section-title {
  font-size: 12px;
  font-weight: 600;
  color: #4a5561;
  margin-bottom: 8px;
}
.flow-card {
  border: 1px solid #e2e8f0;
  border-radius: 4px;
  background: #fff;
  padding: 8px 12px;
  margin-bottom: 8px;
}
.flow-card.latest {
  border-color: rgba(32, 128, 240, 0.5);
  background: #f4f9ff;
}
.flow-line1 {
  display: flex;
  align-items: center;
  gap: 8px;
}
.flow-imds {
  font-weight: 600;
  font-size: 13px;
  font-family: ui-monospace, monospace;
  color: #1c2534;
}
.flow-ver {
  margin-left: 2px;
  font-size: 11px;
  font-weight: 600;
  color: #2080f0;
  background: rgba(32, 128, 240, 0.12);
  border-radius: 3px;
  padding: 0 5px;
}
.flow-source {
  margin-left: auto;
}
.flow-line2 {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-top: 5px;
  font-size: 12px;
  color: #55595e;
}
.flow-remark {
  margin-top: 4px;
  font-size: 11.5px;
  color: #8a94a0;
}

/* 零件表 */
.parts-table {
  margin-top: 12px;
}
.parts-table .num {
  text-align: right;
}
.parts-table .mono {
  font-family: ui-monospace, monospace;
}
</style>
