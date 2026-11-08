<script setup>
import { ref, onMounted } from 'vue'
import { api, money } from '../api'
const d = ref(null); const error = ref('')
onMounted(async () => { try { d.value = await api.get('/dashboard') } catch (e) { error.value = e.message } })
</script>
<template>
  <h1>Tableau de bord</h1>
  <div v-if="error" class="error">{{ error }}</div>
  <template v-if="d">
    <div class="stats">
      <div class="stat"><small>Membres actifs</small><b>{{ d.members }}</b></div>
      <div class="stat"><small>Hommes / Femmes</small><b>{{ d.men }} / {{ d.women }}</b></div>
      <div class="stat"><small>Secteurs</small><b>{{ d.sectors }}</b></div>
      <div class="stat"><small>Caisses actives</small><b>{{ d.funds_active }}</b></div>
    </div>
    <div class="stats">
      <div class="stat"><small>Total encaissé</small><b>{{ money(d.totals.collected) }}</b></div>
      <div class="stat"><small>Dépenses définitives</small><b>{{ money(d.totals.expenses_definitive) }}</b></div>
      <div class="stat"><small>Retraits / transferts</small><b>{{ money(d.totals.transfers) }}</b></div>
      <div class="stat"><small>Fonds confiés non justifiés</small><b>{{ money(d.totals.unjustified) }}</b></div>
      <div class="stat"><small>Soldes disponibles</small><b>{{ money(d.totals.available) }}</b></div>
    </div>
    <p v-if="d.note" class="muted">{{ d.note }}</p>
    <h2>Caisses</h2>
    <div class="table-wrap"><table>
      <thead><tr><th>Caisse</th><th class="num">Attendu</th><th class="num">Encaissé</th><th class="num">Reste</th><th class="num">Dépenses</th><th class="num">Transferts</th><th class="num">Non justifié</th><th class="num">Solde</th><th>Réalisation</th></tr></thead>
      <tbody>
        <tr v-for="f in d.funds" :key="f.fund_id" class="clickable" @click="$router.push('/caisses/' + f.fund_id)">
          <td><b>{{ f.name }}</b></td><td class="num">{{ money(f.expected) }}</td><td class="num">{{ money(f.collected) }}</td><td class="num">{{ money(f.remaining) }}</td>
          <td class="num">{{ f.flows_hidden ? '—' : money(f.expenses_definitive) }}</td><td class="num">{{ f.flows_hidden ? '—' : money(f.transfers) }}</td>
          <td class="num">{{ f.flows_hidden ? '—' : money(f.unjustified) }}</td><td class="num">{{ f.flows_hidden ? '—' : money(f.available) }}</td>
          <td><div class="bar"><i :style="{ width: Math.min(f.rate, 100) + '%' }"></i></div><small>{{ f.rate }} %</small></td>
        </tr>
        <tr v-if="!d.funds.length"><td colspan="9" class="muted">Aucune caisse.</td></tr>
      </tbody>
    </table></div>
  </template>
</template>
