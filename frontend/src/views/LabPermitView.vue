<template>
  <section class="page" data-module="lab-permit">
    <header class="page-head">
      <div>
        <h2>室内试验仪器准用办理</h2>
        <p class="page-desc">
          开始试验前核验仪器标定有效期与同机时段占用，签发随报告送审的准用凭证；
          同一仪器重叠时段只放行一笔，另一笔改约备用仪器并取得新凭证。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn ghost" type="button" @click="reload">刷新办理台</button>
      </div>
    </header>

    <p v-if="message" class="page-foot" :class="messageOk ? 'ok-text' : 'error-text'">{{ message }}</p>

    <table class="data-table">
      <thead>
        <tr>
          <th>试验编号</th>
          <th>试验项目</th>
          <th>预约仪器 / 备用</th>
          <th>预约时段</th>
          <th>交付要求</th>
          <th>截止日期证明</th>
          <th>当前状态</th>
          <th>实际仪器 / 冻结证号</th>
          <th>准用办理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in tests" :key="String(row.id)" :data-testid="`lab-${row.id}`" :data-status="String(row.status)">
          <td>{{ row['试验编号'] }}</td>
          <td>{{ row['试验项目'] }}</td>
          <td>{{ row['预约仪器编号'] }} / {{ row['备用仪器编号'] || '—' }}</td>
          <td>{{ row['预约开始'] }} ~ {{ row['预约结束'] }}</td>
          <td>{{ row['交付要求'] || '—' }}</td>
          <td>{{ row['截止日期证明'] || '—' }}</td>
          <td>{{ row.status }}</td>
          <td>
            <template v-if="row['报告标定证号']">
              {{ row['实际仪器编号'] }} · {{ row['报告标定证号'] }}
            </template>
            <template v-else>{{ row['实际仪器编号'] || '—' }}</template>
          </td>
          <td class="row-actions">
            <button
              v-if="row.status === '待试验' || row.status === '需重做'"
              class="link" type="button"
              :data-testid="`start-${row.id}`"
              @click="onStart(row)"
            >开始试验</button>
            <button
              v-if="(row.status === '待试验' || row.status === '需重做') && row['备用仪器编号']"
              class="link" type="button"
              :data-testid="`reschedule-${row.id}`"
              @click="onReschedule(row)"
            >改约{{ row['备用仪器编号'] }}</button>
            <button
              v-if="row.status === '试验中'"
              class="link" type="button"
              :data-testid="`submit-${row.id}`"
              @click="onSubmit(row)"
            >提交报告</button>
            <button class="link" type="button" :data-testid="`permits-${row.id}`" @click="onViewPermits(row)">
              回查凭证
            </button>
          </td>
        </tr>
        <tr v-if="!tests.length">
          <td colspan="9" class="empty-state">暂无室内试验记录</td>
        </tr>
      </tbody>
    </table>

    <div v-if="permitModal.length" class="modal-backdrop" data-testid="permit-modal" @click.self="permitModal = []">
      <div class="modal">
        <h3>{{ permitModalTitle }} 的准用凭证</h3>
        <table class="data-table">
          <thead>
            <tr>
              <th>凭证编号</th><th>仪器</th><th>标定证号</th><th>准用时段</th><th>来源</th><th>状态</th><th>作废原因</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="p in permitModal" :key="String(p.id)" :data-status="String(p.status)">
              <td>{{ p['凭证编号'] }}</td>
              <td>{{ p['仪器编号'] }}</td>
              <td>{{ p['标定证号'] }}</td>
              <td>{{ p['准用开始'] }} ~ {{ p['准用结束'] }}</td>
              <td>{{ p['来源'] }}</td>
              <td>{{ p.status }}</td>
              <td>{{ p['作废原因'] || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="permitModal = []">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>共 {{ tests.length }} 笔试验记录；已签发报告的标定证号冻结，后补标定不重新署证。</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  listEntries,
  loadTestPermits,
  rescheduleLabTest,
  startLabTest,
  submitLabReport,
} from '@/api/backend-service'
import type { ActionResult, EntryRow } from '@/data/types'

const tests = ref<EntryRow[]>([])
const message = ref('')
const messageOk = ref(false)
const permitModal = ref<Record<string, unknown>[]>([])
const permitModalTitle = ref('')

function notify(result: ActionResult) {
  messageOk.value = result.ok
  message.value = result.message
}

async function reload() {
  const payload = await listEntries('lab_test', {})
  tests.value = payload.items
}

async function onStart(row: EntryRow) {
  const result = await startLabTest(Number(row.id), String(row['试验人'] ?? ''))
  notify(result)
  await reload()
}

async function onReschedule(row: EntryRow) {
  const backup = String(row['备用仪器编号'] ?? '')
  if (!backup) return
  const result = await rescheduleLabTest(
    Number(row.id),
    backup,
    String(row['试验人'] ?? ''),
    '现场一次只能做一项，改约已标定备用仪器',
  )
  notify(result)
  await reload()
}

async function onSubmit(row: EntryRow) {
  const result = await submitLabReport(Number(row.id))
  notify(result)
  await reload()
}

async function onViewPermits(row: EntryRow) {
  const result = await loadTestPermits(Number(row.id))
  permitModalTitle.value = String(row['试验编号'])
  permitModal.value = (result.entry?.permits ?? []) as Record<string, unknown>[]
  message.value = result.message
  messageOk.value = true
}

onMounted(reload)
</script>
