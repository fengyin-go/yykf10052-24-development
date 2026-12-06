<template>
  <section class="verify-panel" data-testid="verify-workflow">
    <header class="verify-head">
      <div>
        <h3>验证结论更正与审计签收</h3>
        <p class="page-desc">
          更正材料按原申请留痕；已签收的原结论不变，按原版或更正版分别办理。
        </p>
      </div>
    </header>

    <div class="verify-query">
      <label>
        <span>原申请编号</span>
        <input v-model="applicationNo" data-testid="verify-application" placeholder="例如 V4" />
      </label>
      <button class="btn" type="button" data-testid="verify-query" @click="query">按原申请查询</button>
      <button class="btn ghost" type="button" data-testid="verify-reset" @click="reset">清空</button>
    </div>
    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <div v-if="view" class="verify-summary" data-testid="verify-summary">
      <article class="verify-card" data-testid="verify-adopted">
        <span class="stat-label">实际采用</span>
        <strong>{{ view.所用结论 ? `${view.所用结论.采用结论}（${view.所用结论.采用轮次}轮 · ${view.所用结论.来源}）` : '尚未签收' }}</strong>
        <small>原结论：{{ view.原结论 }}</small>
      </article>
      <article class="verify-card" data-testid="verify-handoff">
        <span class="stat-label">新复核先办</span>
        <strong>{{ view.是否允许新复核先办 ? '允许' : '不允许' }}</strong>
        <small>待接手：{{ view.待接手去向 }}</small>
      </article>
      <article class="verify-card">
        <span class="stat-label">处理中的更正</span>
        <strong>{{ view.处理中的更正.length }} 份</strong>
        <small>{{ view.处理中的更正.map((row) => `${row.更正编号}（${row.材料状态}）`).join('、') || '无' }}</small>
      </article>
      <article class="verify-card">
        <span class="stat-label">独立补核范围</span>
        <strong>{{ view.已受理独立补核范围.length }} 笔</strong>
        <small>{{ view.已受理独立补核范围.map((row) => `${row.复核编号}/${row.更正编号}`).join('、') || '无' }}</small>
      </article>
    </div>

    <div v-if="view" class="verify-tables">
      <table class="data-table">
        <thead><tr><th>更正编号</th><th>轮次</th><th>材料状态</th><th>状态</th><th>补查说明</th></tr></thead>
        <tbody>
          <tr v-for="row in view.处理中的更正" :key="row.更正编号 + row.轮次">
            <td>{{ row.更正编号 }}</td><td>{{ row.轮次 }}</td><td>{{ row.材料状态 }}</td>
            <td>{{ row.状态 }}</td><td>{{ row.补查说明 || '—' }}</td>
          </tr>
          <tr v-if="!view.处理中的更正.length"><td colspan="5" class="empty-state">没有处理中的更正</td></tr>
        </tbody>
      </table>
      <table class="data-table">
        <thead><tr><th>回条编号</th><th>签收方</th><th>更正编号</th><th>采用轮次</th><th>采用结论</th><th>核对单</th></tr></thead>
        <tbody>
          <tr v-for="row in view.签收回条" :key="row.回条编号">
            <td>{{ row.回条编号 }}</td><td>{{ row.签收方 }}</td><td>{{ row.更正编号 || '原版' }}</td>
            <td>{{ row.采用轮次 }}</td><td>{{ row.采用结论 }}</td><td>{{ row.核对单 }}</td>
          </tr>
          <tr v-if="!view.签收回条.length"><td colspan="6" class="empty-state">尚无签收回条</td></tr>
        </tbody>
      </table>
      <table class="data-table">
        <thead><tr><th>待办编号</th><th>来源签收</th><th>复核范围</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="row in view.复核待办" :key="row.待办编号">
            <td>{{ row.待办编号 }}</td><td>{{ row.来源签收 }}</td><td>{{ row.复核范围 }}</td><td>{{ row.状态 }}</td>
          </tr>
          <tr v-if="!view.复核待办.length"><td colspan="4" class="empty-state">没有复核待办</td></tr>
        </tbody>
      </table>
    </div>

    <div class="verify-forms">
      <form class="verify-form" data-testid="correction-form" @submit.prevent="send('corrections')">
        <h4>提交更正 / 补查说明</h4>
        <label v-for="field in correctionFields" :key="field">
          <span>{{ field }}</span>
          <input v-model="correctionValues[field]" :data-testid="`correction-${field}`" />
        </label>
        <button class="btn primary" type="submit" data-testid="correction-submit">提交更正</button>
      </form>
      <form class="verify-form" data-testid="signoff-form" @submit.prevent="send('signoffs')">
        <h4>执行签收</h4>
        <label v-for="field in signoffFields" :key="field">
          <span>{{ field }}</span>
          <input v-model="signoffValues[field]" :data-testid="`signoff-${field}`" />
        </label>
        <button class="btn primary" type="submit" data-testid="signoff-submit">执行签收</button>
      </form>
      <form class="verify-form" data-testid="review-form" @submit.prevent="send('reviews')">
        <h4>受理独立复核</h4>
        <label v-for="field in reviewFields" :key="field">
          <span>{{ field }}</span>
          <input v-model="reviewValues[field]" :data-testid="`review-${field}`" />
        </label>
        <button class="btn primary" type="submit" data-testid="review-submit">受理复核</button>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  queryVerification,
  submitVerification,
  type VerificationQuery,
} from '@/api/backend-service'

const applicationNo = ref('')
const view = ref<VerificationQuery | null>(null)
const errorMessage = ref('')

const correctionFields = ['更正编号', '原申请编号', '轮次', '更正结论', '补查说明', '提交人']
const signoffFields = ['原申请编号', '签收方', '更正编号', '轮次', '采用结论', '核对单', '经办人']
const reviewFields = ['复核编号', '原申请编号', '更正编号', '轮次', '复核范围', '受理状态', '经办人']

const correctionValues = ref<Record<string, string>>({})
const signoffValues = ref<Record<string, string>>({})
const reviewValues = ref<Record<string, string>>({})

function reset() {
  applicationNo.value = ''
  view.value = null
  errorMessage.value = ''
}

async function query() {
  errorMessage.value = ''
  const no = applicationNo.value.trim()
  if (!no) {
    errorMessage.value = '请先填写原申请编号'
    return
  }
  try {
    view.value = await queryVerification(no)
  } catch (error) {
    view.value = null
    errorMessage.value = error instanceof Error ? error.message : '查询失败'
  }
}

async function send(kind: 'corrections' | 'signoffs' | 'reviews') {
  errorMessage.value = ''
  const values =
    kind === 'corrections' ? correctionValues.value
    : kind === 'signoffs' ? signoffValues.value
    : reviewValues.value
  const formValues: Record<string, string> = {}
  for (const [key, value] of Object.entries(values)) {
    if (String(value ?? '').trim()) formValues[key] = String(value)
  }
  try {
    const result = await submitVerification(kind, formValues)
    if (!result.ok) throw new Error(result.message)
    if (formValues['原申请编号']) applicationNo.value = formValues['原申请编号']
    await query()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '提交失败'
  }
}

onMounted(() => {
  const sample = new URLSearchParams(window.location.search).get('application')
  if (sample) {
    applicationNo.value = sample
    void query()
  }
})
</script>

<style scoped>
.verify-panel {
  margin-top: 2rem;
  border-top: 1px solid #dbe2ea;
  padding-top: 1rem;
}
.verify-query {
  display: flex;
  align-items: flex-end;
  gap: 0.75rem;
  flex-wrap: wrap;
}
.verify-query label,
.verify-form label {
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
  font-size: 0.85rem;
}
.verify-summary {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 0.75rem;
  margin: 1rem 0;
}
.verify-card {
  padding: 0.75rem;
  border: 1px solid #dbe2ea;
  border-radius: 6px;
  display: flex;
  flex-direction: column;
  gap: 0.25rem;
}
.verify-card small {
  color: #5b6b7c;
  word-break: break-all;
}
.verify-tables {
  display: flex;
  flex-direction: column;
  gap: 1rem;
  margin-bottom: 1rem;
}
.verify-forms {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 1rem;
}
.verify-form {
  display: flex;
  flex-direction: column;
  gap: 0.5rem;
  padding: 0.75rem;
  border: 1px solid #dbe2ea;
  border-radius: 6px;
}
.verify-form h4 {
  margin: 0;
}
</style>
