const symbols = /*symbols*/
const names = Array.from(
  '氢氦' + '锂铍硼碳氮氧氟氖' + '钠镁铝硅磷硫氯氩' +
  '钾钙钪钛钒铬锰铁钴镍铜锌镓锗砷硒溴氪' +
  '铷锶钇锆铌钼锝钌铑钯银镉铟锡锑碲碘氙' +
  '铯钡镧铈镨钕钷钐铕钆铽镝钬铒铥镱镥铪钽钨铼锇铱铂金汞铊铅铋钋砹氡' +
  '钫镭锕钍镤铀镎钚镅锔锫锎锿镄钔锘铹𬬻𬭊𬭳𬭛𬭶鿏𫟼𬬭鿔鿭𫓧镆𫟷鿬鿫'
)
const periodic = byId('periodic'), grid = byId('grid'), lookup = byId('lookup')
let selected = 1
let mode = 'large'
function position(n) {
  const starts = [1,3,11,19,37,55,87]
  const period = starts.filter(start => n >= start).length
  const offset = n - starts[period - 1]
  const series = period >= 6 && offset >= 2 && offset <= 16
  let col = offset + 1
  if (period === 1 && n === 2) col = 18
  if ((period === 2 || period === 3) && offset >= 2) col += 10
  if (period >= 6 && offset > 16) col -= 14
  const family = series ? (period === 6 ? '镧系' : '锕系') : '第 ' + col + ' 族'
  return {period, family, col: series ? col + 1 : col, row: series ? period + 2 : period,
    block: series ? 'f' : col <= 2 || n === 2 ? 's' : col <= 12 ? 'd' : 'p'}
}
function selectAtom(n) {
  selected = n
  const symbol = symbols[n - 1]
  const {period, family} = position(n)
  const mass = masses[symbol]
  byId('detail').innerHTML = `<b>${n} · ${symbol} ${names[n - 1]}</b>第 ${period} 周期 · ${family}<br>` +
    (mass ? '原子量 ' + fixed(mass) : '超出计算范围')
  byId('insert').hidden = !mass
  byId('insert').textContent = '插入 ' + symbol
  for (const button of grid.querySelectorAll('button'))
    button.setAttribute('aria-current', Number(button.value) === n)
}
function renderTable() {
  const query = lookup.value.trim().toLowerCase()
  grid.replaceChildren()
  const compact = mode === 'zoom'
  const list = !!query || mode === 'large'
  grid.classList.toggle('filtered', list)
  grid.classList.toggle('compact', compact && !query)
  byId('views').hidden = !!query
  for (const button of byId('views').children)
    button.setAttribute('aria-pressed', button.id === mode)
  if (!list) {
    for (const [row, text] of [[6,'57–71'],[7,'89–103'],[8,'镧系'],[9,'锕系']]) {
      const label = document.createElement('i')
      label.style.gridArea = row + ' / 3'
      label.textContent = text
      grid.append(label)
    }
  }
  const matches = []
  symbols.forEach((symbol, index) => {
    const n = index + 1
    if (query && !symbol.toLowerCase().startsWith(query) && !names[index].includes(query) && String(n) !== query) return
    matches.push(n)
    const {row, col, block} = position(n)
    const button = document.createElement('button')
    button.value = n
    button.setAttribute('aria-label', n + ' ' + names[index] + ' ' + symbol)
    button.dataset.block = block
    if (!list) button.style.gridArea = row + ' / ' + col
    button.innerHTML = `<span>${n} ${names[index]}</span>${symbol}`
    button.onclick = () => {
      selectAtom(n)
      if (compact && !query) showView('large')
    }
    grid.append(button)
  })
  byId('info').hidden = !matches.length
  byId('hint').textContent = !query ? (list ? '' : compact ? '点选区域后，可在大按钮中精确选择' : '左右滑动，点击元素查看详情') :
    matches.length ? '找到 ' + matches.length + ' 种元素' : '未找到元素，请检查名称或序号'
  if (matches.length) selectAtom(query ? matches.find(n => symbols[n-1].toLowerCase() === query) || matches[0] : selected)
  grid.scrollTo(0,0)
}
lookup.oninput = renderTable
function showView(view) {
  mode = view
  renderTable()
  const active = grid.querySelector('[aria-current=true]')
  grid.scrollTop = active.offsetTop - grid.offsetTop - (grid.clientHeight - active.offsetHeight) / 2
  grid.scrollLeft = active.offsetLeft - grid.offsetLeft - (grid.clientWidth - active.offsetWidth) / 2
}
for (const button of byId('views').children) button.onclick = () => showView(button.id)
byId('openTable').onclick = () => {
  lookup.value = ''
  periodic.showModal()
  showView('large')
}
byId('closeTable').onclick = () => periodic.close()
byId('insert').onclick = () => {
  periodic.close()
  formula.setRangeText(symbols[selected - 1], formula.selectionStart, formula.selectionEnd, 'end')
  refresh()
  formula.focus()
}
