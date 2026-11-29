<script setup lang="ts">
defineProps<{ size?: number }>()
</script>

<template>
  <img :width="size ?? 26" :height="size ?? 26" src="/brand.svg" alt="IMDS Portal" class="brand-mark" />
</template>

<style scoped>
.brand-mark {
  display: block;
  border-radius: 22.5%;
  box-shadow: 0 1px 3px rgba(16, 42, 80, 0.35);
}
</style>
