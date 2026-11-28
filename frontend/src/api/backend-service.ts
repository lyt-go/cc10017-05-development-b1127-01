import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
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

// ---------- 室内试验仪器准用凭证 ----------

export type PermitActionResult = ActionResult

async function postLabAction(
  testId: number,
  path: string,
  body: Record<string, string> = {},
): Promise<PermitActionResult> {
  const response = await request(`/api/lab-tests/${testId}/${path}`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export function applyPermit(
  testId: number,
  equipmentNo: string,
  operator = '',
): Promise<PermitActionResult> {
  return postLabAction(testId, 'permits', { equipment_no: equipmentNo, operator })
}

export function startLabTest(
  testId: number,
  operator = '',
  equipmentNo = '',
): Promise<PermitActionResult> {
  return postLabAction(testId, 'start', { operator, equipment_no: equipmentNo })
}

export function rescheduleLabTest(
  testId: number,
  newEquipmentNo: string,
  operator = '',
  reason = '',
): Promise<PermitActionResult> {
  return postLabAction(testId, 'reschedule', {
    new_equipment_no: newEquipmentNo,
    operator,
    reason,
  })
}

export function submitLabReport(testId: number): Promise<PermitActionResult> {
  return postLabAction(testId, 'submit-report')
}

export async function loadTestPermits(testId: number): Promise<PermitActionResult> {
  const response = await request(`/api/lab-tests/${testId}/permits`)
  if (!response.ok) throw new Error('准用凭证回查失败')
  return await response.json()
}
