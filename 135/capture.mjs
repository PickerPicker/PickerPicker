import { chromium } from 'playwright'
import { createHmac, createHash } from 'node:crypto'

const API = 'http://localhost:8000'
const check = (ok, what) => {
  console.log(`${ok ? 'PASS' : 'FAIL'} ${what}`)
  if (!ok) process.exitCode = 1
}
async function api(method, path, body = '') {
  const u = new URL(API + path)
  const ts = String(Date.now())
  const hash = createHash('sha256').update(body).digest('hex')
  const msg = [ts, method, decodeURIComponent(u.pathname), u.search.slice(1), hash].join('\n')
  const sig = createHmac('sha256', 'ci-evidence-only').update(msg).digest('hex')
  const r = await fetch(u, { method, body: body || undefined,
    headers: { 'Content-Type': 'application/json', 'X-Timestamp': ts, 'X-Signature': sig } })
  return { status: r.status, data: await r.json().catch(() => null) }
}
const ranking = async () => (await api('GET', '/ranking')).data.map((r) => r.nickname)
const login = (pin) => api('POST', '/auth/login', JSON.stringify({ nickname: '김피커', pin }))

const browser = await chromium.launch()
const page = await browser.newPage({ viewport: { width: 1200, height: 760 } })
page.setDefaultTimeout(15000)
page.on('dialog', (d) => { console.log('확인창:', d.message()); d.accept() })
const shot = (n) => page.waitForTimeout(400).then(() => page.screenshot({ path: `${n}.png`, fullPage: true }))
const open = (name) => page.getByRole('row', { name }).getByRole('button', { name: '관리' }).click()

try {
await page.goto('http://localhost:4173/admin')
await page.getByPlaceholder('username').fill('ci-admin')
await page.getByPlaceholder('password').fill('ci-evidence-only-1')
await page.getByRole('button', { name: '로그인' }).click()
await page.getByRole('button', { name: '플레이어 관리' }).click()
await page.getByRole('cell', { name: '치트의심' }).waitFor()
await shot('1-list')
console.log('랭킹(전):', await ranking())

await page.getByLabel('닉네임 검색').fill('박자')
await page.getByRole('button', { name: '검색' }).click()
await page.getByText('총 1명').waitFor()
check((await page.locator('tbody tr').count()) === 1, '한글 닉네임 검색')
await page.getByLabel('닉네임 검색').fill('')
await page.getByRole('button', { name: '검색' }).click()
await page.getByText('총 4명').waitFor()

await open('치트의심')
await page.getByLabel('최고 점수').fill('0')
await page.getByRole('button', { name: '저장' }).click()
await page.getByText('게임에서 나올 수 없는 값').waitFor()
check(true, '콤보가 한도를 넘은 채 저장하면 거절')
await page.getByLabel('최고 콤보').fill('0')
await page.getByRole('button', { name: '저장' }).click()
await page.getByText('게임에서 나올 수 없는 값').waitFor({ state: 'detached' })
await page.getByRole('button', { name: '비활성화', exact: true }).click()
await page.getByRole('button', { name: '다시 활성화' }).waitFor()
await shot('2-deactivated')
const after = await ranking()
console.log('랭킹(비활성화 후):', after)
check(!after.includes('치트의심'), '비활성 플레이어가 랭킹에서 빠짐')
check((await api('GET', '/players/' + encodeURIComponent('치트의심'))).status === 404, '비활성 플레이어 공개 조회 404')
await page.getByRole('button', { name: '다시 활성화' }).click()
await page.getByRole('button', { name: '비활성화', exact: true }).waitFor()
check((await ranking()).includes('치트의심'), '다시 활성화하면 랭킹에 돌아옴')

await page.getByRole('button', { name: '목록으로' }).click()
await open('김피커')
await page.getByRole('button', { name: 'PIN 초기화' }).click()
const pin = await page.locator('.alert-info b').innerText()
await shot('3-temporary-pin')
check((await login(pin)).status === 200, '임시 PIN으로 로그인')
check((await login(pin === '0000' ? '1111' : '0000')).status === 401, '다른 PIN은 거절')

await page.getByRole('button', { name: '목록으로' }).click()
await open('치트의심')
const del = page.getByRole('button', { name: '영구 삭제' })
check(await del.isDisabled(), '닉네임을 입력하기 전에는 삭제 버튼이 꺼져 있음')
await page.getByLabel('삭제할 닉네임 확인').fill('치트의심')
await shot('4-delete-confirm')
await del.click()
await page.getByText('총 3명').waitFor()
await page.getByRole('cell', { name: '치트의심' }).waitFor({ state: 'detached' })
await shot('5-list-after-delete')
check(!(await ranking()).includes('치트의심'), '삭제 후 랭킹에 없음')

await page.setViewportSize({ width: 390, height: 844 })
await shot('6-mobile')
} catch (e) { await shot('error'); throw e } finally { await browser.close() }
