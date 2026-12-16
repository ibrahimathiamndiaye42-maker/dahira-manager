<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api, can, money, FREQ, MODE } from '../api'
const funds = ref([]); const sectors = ref([]); const error = ref(''); const show = ref(false)
const today = new Date().toISOString().slice(0, 10)
const f = reactive({ name: '', description: '', objective: '', scope: 'members', frequency: 'monthly', mode: 'scheduled', start_date: today, end_date: '', gender_scope: 'mixed', amountMode: 'per', amount: '', custom: '',
  all: true, sex: '', sector_ids: [], autoEnroll: true })
async function load() { funds.value = await api.get('/funds'); sectors.value = await api.get('/sectors') }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function create() {
  error.value = ''
  try {
    const body = { name: f.name, mode: f.mode, scope: f.scope, description: f.description, objective: f.objective, frequency: f.frequency, start_date: f.start_date, end_date: f.end_date || null, gender_scope: f.gender_scope,
      selection: f.scope === 'sectors' ? { all: !f.sector_ids.length, sector_ids: f.sector_ids } : { all: f.all && !f.sex && !f.sector_ids.length, sex: f.sex || undefined, sector_ids: f.sector_ids } }
    if (f.amount) { if (f.amountMode === 'per') body.installment_amount = f.amount; else body.total_per_member = f.amount }
    if (f.frequency === 'custom') body.custom_schedule = JSON.parse(f.custom || '[]')
    if (f.all === false && !f.sex && !f.sector_ids.length) body.selection = {}
    if (f.scope === 'members') body.auto_enroll = f.autoEnroll
    const r = await api.post('/funds', body)
    show.value = false; await load(); alert(`Caisse créée : ${r.members} membre(s), ${r.installments} échéance(s).`)
  } catch (e) { error.value = e.message }
}
</script>
<template>
  <div class="head"><h1>Caisses</h1><button v-if="can('funds.write')" class="btn" @click="show = true">+ Nouvelle caisse</button></div>
  <div v-if="error && !show" class="error">{{ error }}</div>
  <div class="table-wrap"><table>
    <thead><tr><th>Caisse</th><th>Fréquence</th><th class="num">Membres / secteurs</th><th class="num">Attendu</th><th class="num">Encaissé</th><th>Réalisation</th></tr></thead>
    <tbody><tr v-for="c in funds" :key="c.id" class="clickable" @click="$router.push('/caisses/' + c.id)">
      <td><b>{{ c.name }}</b><br /><small class="muted">{{ { mixed: 'Mixte', men: 'Hommes', women: 'Femmes' }[c.gender_scope] }}</small></td><td>{{ FREQ[c.frequency] }}<br /><small class="muted">{{ c.scope === 'sectors' ? 'Par secteur' : MODE[c.mode] }}</small></td>
      <td class="num">{{ c.stats.members_total }}</td><td class="num">{{ money(c.stats.expected) }}</td><td class="num">{{ money(c.stats.collected) }}</td><td>{{ c.stats.rate }} %</td></tr>
      <tr v-if="!funds.length"><td colspan="6" class="muted">Aucune caisse.</td></tr></tbody>
  </table></div>
  <div v-if="show" class="modal-bg" @click.self="show = false"><div class="modal">
    <h2>Nouvelle caisse</h2><div v-if="error" class="error">{{ error }}</div>
    <div class="form-grid">
      <div class="field"><label>Nom *</label><input v-model="f.name" /></div>
      <div class="field"><label>Catégorie de la caisse</label><select v-model="f.gender_scope"><option value="mixed">Commune (hommes et femmes)</option><option value="men">Hommes</option><option value="women">Femmes</option></select></div>
      <div class="field" style="grid-column:1/-1"><label>Qui verse dans cette caisse ?</label>
        <select v-model="f.scope"><option value="members">Les membres, individuellement</option><option value="sectors">Les secteurs : chaque secteur verse sa contribution (par semaine, par mois…)</option></select></div>
      <div class="field" style="grid-column:1/-1" v-if="f.scope === 'members'"><label>Mode de cotisation</label>
        <select v-model="f.mode"><option value="scheduled">À échéances fixes — chaque échéance doit être payée</option>
          <option value="flexible">Au rythme du membre — total attendu, versements libres (pas obligé de payer chaque période)</option></select></div>
      <div class="field"><label>{{ f.mode === 'flexible' ? 'Période de référence' : 'Fréquence' }}</label><select v-model="f.frequency"><option v-for="(l, k) in FREQ" :key="k" :value="k">{{ l }}</option></select></div>
      <div class="field"><label>Date de début *</label><input type="date" v-model="f.start_date" /></div>
      <div class="field" v-if="!['once', 'custom'].includes(f.frequency)"><label>Date de fin *</label><input type="date" v-model="f.end_date" /></div>
      <div class="field"><label>{{ f.scope === 'sectors' ? 'Montant attendu (facultatif)' : 'Montant' }}</label><select v-model="f.amountMode"><option value="per">{{ f.mode === 'flexible' ? 'Par période (total = montant × nombre de périodes)' : 'Par échéance' }}</option><option value="total">Total par membre (réparti)</option></select></div>
      <div class="field"><label>Montant (FCFA)</label><input type="number" min="0" v-model="f.amount" /></div>
    </div>
    <div class="field" v-if="f.frequency === 'custom'"><label>Calendrier (JSON) : [{"date":"2027-05-01","amount":2000,"label":"Acompte"}]</label><textarea v-model="f.custom" rows="3"></textarea></div>
    <div class="field"><label>Description / objectif</label><textarea v-model="f.description" rows="2"></textarea></div>
    <h2>{{ f.scope === 'sectors' ? 'Secteurs concernés' : 'Membres concernés' }}</h2>
    <p v-if="f.scope === 'sectors'" class="muted">Pour chaque secteur : montant attendu = montant par période × nombre de périodes (ou total fixé). Laissez le montant vide pour des contributions libres. Une caisse « par secteur » commune (hommes et femmes) est gérée par l'administrateur.</p>
    <div class="form-grid">
      <div class="field" v-if="f.scope === 'members'"><label>Catégorie</label><select v-model="f.sex"><option value="">Tous les membres</option><option value="H">Hommes uniquement</option><option value="F">Femmes uniquement</option></select></div>
      <div class="field"><label>Secteurs (aucun = tous)</label><select multiple v-model="f.sector_ids"><option v-for="s in sectors" :key="s.id" :value="s.id">{{ s.name }}</option></select></div>
    </div>
    <p v-if="f.scope === 'members' && f.mode === 'flexible'" class="muted">Chaque membre a un <b>total attendu</b> (montant × nombre de périodes, ou total fixé). Il verse quand il peut, sans obligation chaque période ; le calendrier sert seulement de repère. Vous pourrez ajuster le total d'un membre ensuite.</p>
    <label v-if="f.scope === 'members'" style="display:flex;gap:.5rem;align-items:flex-start;margin:.6rem 0"><input type="checkbox" v-model="f.autoEnroll" style="width:auto;margin-top:.25rem" />
      <span><b>Ajouter automatiquement les futurs membres concernés</b><br /><small class="muted">Tout nouveau membre qui répond à ces critères (catégorie et secteurs) est ajouté à la caisse dès son enregistrement, avec les mêmes cotisations que les autres, tant que la date de fin n'est pas dépassée.</small></span></label>
    <p class="muted">Les échéances sont générées automatiquement pour les membres sélectionnés. D'autres membres pourront être ajoutés ensuite.</p>
    <button class="btn" @click="create">Créer la caisse</button> <button class="btn light" @click="show = false">Annuler</button>
  </div></div>
</template>
