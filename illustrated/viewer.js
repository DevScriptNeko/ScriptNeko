const dialog = document.querySelector('#screen-viewer')
const base = document.body.dataset.base
const stage = dialog.querySelector('.picture-stage')
const image = stage.querySelector('img')
const zoomButton = dialog.querySelector('[data-do="zoom"]')
const guide = dialog.querySelector('.picture-text a')
let current = 0
const chapters = dialog.querySelector('.picture-chapter')
const firstByPage = new Map()
shots.forEach((shot, index) => {
  if (firstByPage.has(shot.page)) return
  firstByPage.set(shot.page, index)
  chapters.add(new Option(shot.chapterTitle, String(index)))
})
chapters.addEventListener('change', () => show(Number(chapters.value)))

function zoom(active) {
  stage.classList.toggle('zoomed', active)
  zoomButton.setAttribute('aria-pressed', String(active))
  zoomButton.textContent = active ? 'Fit' : 'Zoom in'
  stage.scrollTo(0, 0)
}
function showMarkers(shot) {
  const frame = image.parentElement
  frame.querySelector('.walk-pins')?.remove()
  if (!shot.points?.length) return
  const svg = (name, attributes) => {
    const node = document.createElementNS('http://www.w3.org/2000/svg', name)
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value)
    return node
  }
  const layer = svg('svg', {class: 'walk-pins', 'aria-hidden': 'true', viewBox: `0 0 ${shot.w} ${shot.h}`})
  shot.points.forEach(([x, y], i) => {
    const marker = svg('g', {transform: `translate(${x} ${y})`})
    const label = svg('text', {y: 1, 'text-anchor': 'middle', 'dominant-baseline': 'central'})
    label.textContent = String(i + 1)
    marker.append(svg('circle', {r: 23}), label)
    layer.append(marker)
  })
  frame.append(layer)
}
function show(index) {
  current = (index + shots.length) % shots.length
  const shot = shots[current]
  chapters.value = String(firstByPage.get(shot.page))
  zoom(false)
  dialog.querySelector('.picture-position').textContent = (current + 1) + ' / ' + shots.length
  dialog.querySelector('#picture-title').textContent = shot.title
  dialog.querySelector('.picture-text p').textContent = shot.note
  guide.href = base + shot.page + '#screen-' + shot.id
  showMarkers(shot)
  image.alt = shot.title
  image.src = base + 'assets/screens/' + shot.id + '.png'
  if (!dialog.open) dialog.showModal()
}
if (typeof dialog.showModal === 'function') {
  document.querySelectorAll('a[data-shot]').forEach(link => {
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.shiftKey || event.metaKey || event.altKey) return
      const index = shots.findIndex(shot => shot.id === link.dataset.shot)
      if (index < 0) return
      event.preventDefault()
      show(index)
    })
  })
}
function toggleZoom() {
  zoom(!stage.classList.contains('zoomed'))
}
image.addEventListener('click', event => {
  const box = image.getBoundingClientRect()
  const shot = shots[current]
  const scale = Math.min(box.width / shot.w, box.height / shot.h)
  const x = .5 + (event.clientX - box.left - box.width / 2) / (shot.w * scale)
  const y = .5 + (event.clientY - box.top - box.height / 2) / (shot.h * scale)
  if (x < 0 || y < 0 || x > 1 || y > 1) return
  toggleZoom()
  if (stage.classList.contains('zoomed')) {
    stage.scrollTo(x * image.width - stage.clientWidth / 2, y * image.height - stage.clientHeight / 2)
  }
})
dialog.querySelector('[data-do="prev"]').onclick = () => show(current - 1)
dialog.querySelector('[data-do="next"]').onclick = () => show(current + 1)
zoomButton.onclick = toggleZoom
dialog.querySelector('[data-do="close"]').onclick = () => dialog.close()
dialog.onclick = event => {
  if (event.target === dialog) dialog.close()
}
guide.onclick = () => dialog.close()
dialog.addEventListener('keydown', event => {
  event.stopPropagation()
  if (event.target === chapters) return
  if (stage.classList.contains('zoomed') && event.target === stage) return
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    event.preventDefault()
    show(current + (event.key === 'ArrowLeft' ? -1 : 1))
  }
})
