<script setup>
import { ref, watch } from 'vue'
import { api } from '../api'
const props = defineProps({ fileId: Number })
const url = ref(null)
watch(() => props.fileId, async (id) => { url.value = id ? await api.blobUrl('/files/' + id).catch(() => null) : null }, { immediate: true })
</script>
<template><img v-if="url" :src="url" class="sigbox" alt="Signature" /><div v-else class="sigbox">Aucune signature</div></template>
