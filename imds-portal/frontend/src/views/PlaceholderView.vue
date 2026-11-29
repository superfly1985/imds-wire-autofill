<script setup lang="ts">
/** 占位页:按计划后置开发的页面统一占位。 */
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { NCard, NEmpty } from 'naive-ui'

const { t } = useI18n()
const route = useRoute()
const title = computed(() => t(String(route.meta.title ?? '')))
</script>

<template>
  <NCard size="small" :bordered="true">
    <div class="ph-title">{{ title }}</div>
    <NEmpty :description="t('placeholder.desc')" class="ph-body" />
  </NCard>
</template>

<style scoped>
.ph-title {
  font-size: 14px;
  font-weight: 600;
  color: #1f2225;
  margin-bottom: 30px;
}
.ph-body {
  margin: 40px 0 60px;
}
</style>
