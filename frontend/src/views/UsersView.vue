<script setup>
import { ref, reactive, onMounted } from 'vue'
import { api } from '../api'
import Badge from '../components/Badge.vue'
const users = ref([]); const error = ref(''); const u = reactive({ username: '', full_name: '', role: 'accountant_men', password: '' })
const ROLE = { admin: 'Administrateur principal', accountant_men: 'Comptable hommes', accountant_women: 'Comptable femmes' }
const load = async () => { users.value = await api.get('/users') }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function add() { try { await api.post('/users', u); Object.assign(u, { username: '', full_name: '', password: '' }); error.value = ''; load() } catch (e) { error.value = e.message } }
async function toggle(x) { try { await api.patch('/users/' + x.id, { is_active: !x.is_active }); load() } catch (e) { error.value = e.message } }
async function reset(x) { const p = prompt('Nouveau mot de passe (8 caractères minimum) :'); if (p) try { await api.patch('/users/' + x.id, { password: p }); alert('Mot de passe modifié.') } catch (e) { error.value = e.message } }
</script>
<template>
  <h1>Utilisateurs</h1><div v-if="error" class="error">{{ error }}</div>
  <div class="card"><h2 style="margin-top:0">Nouveau compte</h2>
    <div class="row"><div><label>Identifiant</label><input v-model="u.username" /></div><div><label>Nom complet</label><input v-model="u.full_name" /></div>
      <div><label>Rôle</label><select v-model="u.role"><option v-for="(l, k) in ROLE" :key="k" :value="k">{{ l }}</option></select></div><div><label>Mot de passe</label><input type="password" v-model="u.password" /></div><button class="btn" @click="add">Créer</button></div></div>
  <div class="table-wrap"><table><thead><tr><th>Identifiant</th><th>Nom</th><th>Rôle</th><th>Statut</th><th></th></tr></thead>
    <tbody><tr v-for="x in users" :key="x.id"><td>{{ x.username }}</td><td>{{ x.full_name }}</td><td>{{ ROLE[x.role] }}</td><td><Badge :status="x.is_active ? 'active' : 'inactive'" /></td>
      <td><button class="btn sm light" @click="toggle(x)">{{ x.is_active ? 'Désactiver' : 'Activer' }}</button> <button class="btn sm light" @click="reset(x)">Mot de passe</button></td></tr></tbody></table></div>
</template>
