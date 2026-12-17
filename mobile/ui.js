const byId = id => document.getElementById(id)
const formula = byId('formula'), grams = byId('grams'), element = byId('element')
let inverse = false
let report = ''
const fixed = n => n && n < 1e-8 ? n.toExponential(8) : n.toFixed(8)
function refresh() {
  byId('result').hidden = true
  byId('fallback').hidden = true
  byId('copy').textContent = '复制结果'
  byId('error').textContent = ''
  let counts
  try {
    counts = parseFormula(formula.value)
    const previous = element.value
    element.replaceChildren(...Array.from(counts.keys(), key => new Option(key, key)))
    if (counts.has(previous)) element.value = previous
    const value = grams.value.trim().replace(',', '.')
    if (!/^[+]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$/.test(value)) throw Error('请输入非负质量')
    const known = inverse ? element.value : null
    const { molar, total, rows } = calculate(counts, Number(value), known)
    byId('molar').textContent = fixed(molar)
    byId('total').textContent = (inverse ? '推算总质量 ' : '总质量 ') + fixed(total) + ' g'
    const lines = [formula.value.trim(), '摩尔质量 ' + fixed(molar) + ' g/mol']
    if (known) lines.push('已知 ' + known + ' ' + value + ' g')
    lines.push(byId('total').textContent, '元素\t数量\t原子量\t质量贡献(g/mol)\t质量占比\t所需质量(g)')
    byId('rows').replaceChildren(...rows.map(row => {
      const {symbol, count, atomic, relative, fraction, needed} = row
      const amount = Number(fixed(count))
      const share = fixed(fraction * 100) + '%'
      lines.push([symbol, amount, fixed(atomic), fixed(relative), share, fixed(needed)].join('\t'))
      const card = document.createElement('article')
      // Only table symbols and computed numeric values enter this template.
      card.innerHTML = `<div class="summary"><b class="symbol">${symbol}</b>
        <div>${share}<strong>${fixed(needed)} g</strong></div></div>
        <div class="track"><div style="width:${fraction * 100}%"></div></div>
        <small>数量 ${amount} · 原子量 ${fixed(atomic)}</small>
        <small>质量贡献 ${fixed(relative)} g/mol</small>`
      return card
    }))
    report = lines.join('\n')
    byId('result').hidden = false
  } catch (error) {
    if (!counts) element.replaceChildren()
    byId('error').textContent = error.message
  }
}

function setMode(reverse) {
  inverse = reverse
  byId('direct').setAttribute('aria-pressed', !inverse)
  byId('inverse').setAttribute('aria-pressed', inverse)
  byId('choice').hidden = !inverse
  byId('caption').textContent = inverse ? '元素质量' : '总质量'
  refresh()
}
byId('direct').onclick = () => setMode(false)
byId('inverse').onclick = () => setMode(true)
formula.oninput = grams.oninput = element.onchange = refresh
for (const button of document.querySelectorAll('#examples button')) {
  button.onclick = () => {
    formula.value = button.textContent
    if (!grams.value) grams.value = '1'
    refresh()
  }
}
byId('clear').onclick = () => {
  grams.value = formula.value = ''
  refresh()
  byId('error').textContent = ''
  formula.focus()
}
byId('copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText(report)
    byId('copy').textContent = '已复制'
  } catch {
    const box = byId('fallback')
    box.hidden = false
    box.value = report
    box.select()
    byId('copy').textContent = '请长按复制'
  }
}
refresh()
if ('serviceWorker' in navigator && location.protocol !== 'file:') {
  navigator.serviceWorker.register('./sw.js')
    .then(() => navigator.serviceWorker.ready)
    .then(() => { byId('status').textContent += ' · 可离线使用' })
    .catch(() => { byId('status').textContent += ' · 离线缓存未启用' })
}
