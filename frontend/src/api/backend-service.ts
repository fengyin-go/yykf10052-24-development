import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

export type VerificationQuery = {
  原申请编号: string
  原结论: string
  原申请状态: string
  所用结论: {
    采用结论: string
    采用轮次: string
    来源: string
    签收方: string
    回条编号: string
    核对单: string
  } | null
  处理中的更正: {
    更正编号: string
    轮次: string
    材料状态: string
    状态: string
    补查说明: string
  }[]
  已受理独立补核范围: {
    复核编号: string
    更正编号: string
    轮次: string
    复核范围: string
    受理状态: string
    旧申请办结: boolean
  }[]
  签收回条: {
    回条编号: string
    签收方: string
    更正编号: string
    采用轮次: string
    采用结论: string
    核对单: string
  }[]
  复核待办: {
    待办编号: string
    来源签收: string
    复核范围: string
    状态: string
  }[]
  是否允许新复核先办: boolean
  待接手去向: string
  可签收: boolean
  同轮更正已办结: string[]
}

export async function queryVerification(applicationNo: string): Promise<VerificationQuery> {
  const response = await request(`/api/verify/application/${encodeURIComponent(applicationNo)}`)
  if (!response.ok) throw new Error(`原申请 ${applicationNo} 不存在`)
  return await response.json()
}

export async function submitVerification(
  path: 'corrections' | 'signoffs' | 'reviews',
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/verify/${path}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}
