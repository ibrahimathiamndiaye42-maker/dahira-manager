<script setup>
import { STATUS } from '../api'
defineProps({ status: String })
</script>
<template><span :class="['badge', 'b-' + status]">{{ STATUS[status] || status }}</span></template>
