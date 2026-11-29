<script setup lang="ts">
/** 零件管理:跨模块纯列表 + 完善筛选/模糊搜索 + 分页。 */
import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { NButton, NCard, NInput, NPagination, NSelect, NTable, NTag } from 'naive-ui'
import {
  fetchModuleNos,
  fetchParts,
  fetchProjects,
  type ModuleNoInfo,
  type PartRow,
  type ProjectInfo,
} from '@/api/modules'
import ImportButton from '@/components/ImportButton.vue'

const { t } = useI18n()

const q = ref('')
const projectFilter = ref('')
const moduleNoFilter = ref('')
const partTypeFilter = ref('')
const refTypeFilter = ref('')
const addedFilter = ref('')

const rows = ref<PartRow[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 50
const loading = ref(false)

const projects = ref<ProjectInfo[]>([])
const moduleNos = ref<ModuleNoInfo[]>([])
const partTypes = ['连接器', '端子', '导线', '胶带', '卡钉', '扎带', '护套', '密封圈', '螺栓', '继电器', '保险丝']

const projectOptions = computed(() => [
  { label: t('common.all'), value: '' },
  ...projects.value.map((p) => ({ label: p.code, value: p.code })),
])
const moduleNoOptions = computed(() => [
  { label: t('common.all'), value: '' },
  ...moduleNos.value.map((m) => {
    const base = m.name_cn ? `${m.module_no} · ${m.name_cn}` : m.module_no
    return { label: m.parts_count > 0 ? `${base} (${m.parts_count})` : base, value: m.module_no }
  }),
])
const partTypeOptions = computed(() => [
  { label: t('common.all'), value: '' },
  ...partTypes.map((s) => ({ label: s, value: s })),
])
const refTypeOptions = computed(() => [
  { label: t('common.all'), value: '' },
  { label: t('modules.refQuantity'), value: 'quantity' },
  { label: t('modules.refLength'), value: 'weight' },
])
const addedOptions = computed(() => [
  { label: t('common.all'), value: '' },
  { label: t('parts.addedYes'), value: 'yes' },
  { label: t('parts.addedNo'), value: 'no' },
])

let searchTimer: number | undefined

async function load(): Promise<void> {
  loading.value = true
  try {
    const data = await fetchParts({
      q: q.value,
      project: projectFilter.value,
      module_no: moduleNoFilter.value,
      part_type: partTypeFilter.value,
      ref_type: refTypeFilter.value,
      added: addedFilter.value,
      page: page.value,
      page_size: pageSize,
    })
    rows.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

watch([q, projectFilter, moduleNoFilter, partTypeFilter, refTypeFilter, addedFilter], () => {
  page.value = 1
  window.clearTimeout(searchTimer)
  searchTimer = window.setTimeout(load, 250)
})
watch(page, load)

function resetFilters(): void {
  q.value = ''
  projectFilter.value = ''
  moduleNoFilter.value = ''
  partTypeFilter.value = ''
  refTypeFilter.value = ''
  addedFilter.value = ''
  page.value = 1
}

function imdsText(p: PartRow): string {
  return p.imds_main || '—'
}

onMounted(async () => {
  projects.value = (await fetchProjects()).items
  moduleNos.value = (await fetchModuleNos()).items
  await load()
})
</script>

<template>
  <NCard size="small" class="parts-card" :bordered="true">
    <div class="toolbar">
      <div class="tb-item tb-q">
        <span class="tb-label">{{ t('common.search') }}</span>
        <NInput v-model:value="q" size="small" clearable :placeholder="t('parts.phSearch')" />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('parts.tbModule') }}</span>
        <NSelect
          v-model:value="moduleNoFilter"
          size="small"
          class="sel"
          :options="moduleNoOptions"
          filterable
          :consistent-menu-width="false"
        />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('modules.tbProject') }}</span>
        <NSelect v-model:value="projectFilter" size="small" class="sel" :options="projectOptions" />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('parts.labelPartType') }}</span>
        <NSelect v-model:value="partTypeFilter" size="small" class="sel" :options="partTypeOptions" />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('parts.labelRefType') }}</span>
        <NSelect v-model:value="refTypeFilter" size="small" class="sel" :options="refTypeOptions" />
      </div>
      <div class="tb-item">
        <span class="tb-label">{{ t('parts.labelAdded') }}</span>
        <NSelect v-model:value="addedFilter" size="small" class="sel" :options="addedOptions" />
      </div>
      <div class="tb-item">
        <span class="tb-label tb-label-ghost">&nbsp;</span>
        <NButton size="small" quaternary @click="resetFilters">{{ t('common.reset') }}</NButton>
      </div>
      <div class="spacer" />
      <div class="tb-item">
        <span class="tb-label tb-label-ghost">&nbsp;</span>
        <ImportButton @imported="load" />
      </div>
    </div>

    <div class="count-line" :class="{ loading }">{{ t('common.total', { n: total }) }}</div>

    <NTable size="small" :bordered="true" striped>
      <thead>
        <tr>
          <th>{{ t('parts.colModuleNo') }}</th>
          <th>{{ t('parts.colProject') }}</th>
          <th>{{ t('parts.colIdent') }}</th>
          <th>{{ t('parts.colPartNo') }}</th>
          <th>{{ t('parts.colPartType') }}</th>
          <th class="num">{{ t('parts.colQty') }}</th>
          <th>{{ t('parts.colRefType') }}</th>
          <th class="num">{{ t('parts.colWireGauge') }}</th>
          <th>{{ t('parts.colCkd') }}</th>
          <th>{{ t('parts.colSupplier') }}</th>
          <th>{{ t('parts.colBmg') }}</th>
          <th>{{ t('parts.colImds') }}</th>
          <th>{{ t('parts.colVersion') }}</th>
          <th>{{ t('parts.colAdded') }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in rows" :key="p.id">
          <td class="mono link">{{ p.module_no }}</td>
          <td>{{ p.project }}</td>
          <td>{{ p.ident }}</td>
          <td class="mono">{{ p.part_no }}</td>
          <td>{{ p.part_type }}</td>
          <td class="num">{{ p.qty ?? '—' }}</td>
          <td>
            <NTag size="tiny" :type="p.ref_type === 'weight' ? 'warning' : 'info'" :bordered="false">
              {{ p.ref_type === 'weight' ? t('modules.refLength') : t('modules.refQuantity') }}
            </NTag>
          </td>
          <td class="num">{{ p.wire_gauge ?? '—' }}</td>
          <td>{{ p.ckd_lc || '—' }}</td>
          <td>{{ p.supplier || '—' }}</td>
          <td class="mono">{{ p.bmg || '—' }}</td>
          <td class="mono">{{ imdsText(p) }}</td>
          <td>
            <NTag v-if="p.imds_version" size="tiny" :bordered="false" type="info">v{{ p.imds_version }}</NTag>
            <span v-else>—</span>
          </td>
          <td>
            <NTag v-if="p.added_flag" size="tiny" type="success" :bordered="false">
              {{ t('parts.addedYes') }}{{ p.added_version ? ` ${p.added_version}` : '' }}
            </NTag>
            <NTag v-else size="tiny" type="default" :bordered="false">{{ t('parts.addedNo') }}</NTag>
          </td>
        </tr>
        <tr v-if="rows.length === 0 && !loading">
          <td colspan="13" class="empty-row">{{ t('common.empty') }}</td>
        </tr>
      </tbody>
    </NTable>

    <div class="pager">
      <NPagination v-model:page="page" :page-size="pageSize" :item-count="total" size="small" />
    </div>
  </NCard>
</template>

<style scoped>
.parts-card {
  height: 100%;
}
.toolbar {
  display: flex;
  gap: 12px;
  align-items: flex-end;
  flex-wrap: wrap;
  padding: 10px 12px 8px;
  margin: -4px -4px 0;
  background: #f7f9fb;
  border: 1px solid #e2e8f0;
  border-radius: 4px;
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
  width: 280px;
  min-width: 180px;
  flex: 1 1 200px;
  max-width: 400px;
}
.toolbar .sel {
  width: 130px;
}
.toolbar .spacer {
  flex: 1;
}
.count-line {
  margin: 8px 0;
  font-size: 12px;
  color: #8a94a0;
}
.count-line.loading {
  opacity: 0.5;
}
.mono {
  font-family: ui-monospace, monospace;
}
.mono.link {
  color: #2080f0;
  cursor: pointer;
}
.num {
  text-align: right;
}
.empty-row {
  text-align: center;
  color: #9aa1a9;
  padding: 24px 0;
}
.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 10px;
}
</style>
