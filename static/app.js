const $ = (id) => document.getElementById(id);
const refs = [];
let pollTimer = null;

function setError(message) { $('formError').textContent = message || ''; }
function updateStatus() {
  fetch('/api/status').then(r => r.json()).then(data => {
    const badge = $('modelBadge');
    badge.classList.toggle('ready', data.model_found);
    badge.classList.toggle('error', !data.model_found);
    badge.lastElementChild.textContent = data.model_found ? '本地模型已就绪' : '未找到本地模型';
    badge.title = data.model_path;
  }).catch(() => { $('modelBadge').lastElementChild.textContent = '服务连接中断'; });
}
function renderRefs() {
  $('refCount').textContent = `${refs.length} / 10`;
  const list = $('refList'); list.replaceChildren();
  refs.forEach((entry, index) => {
    const card = document.createElement('div'); card.className = 'ref-card';
    const thumb = document.createElement('div'); thumb.className = 'ref-thumb';
    const img = document.createElement('img'); img.src = entry.url; img.alt = entry.file.name;
    const num = document.createElement('span'); num.className = 'ref-num'; num.textContent = `图${index + 1}`;
    thumb.append(img, num);
    const controls = document.createElement('div'); controls.className = 'ref-controls';
    const left = document.createElement('button'); left.type = 'button'; left.textContent = '←'; left.title = '向前移动'; left.disabled = index === 0;
    left.onclick = () => { [refs[index-1], refs[index]] = [refs[index], refs[index-1]]; renderRefs(); };
    const name = document.createElement('small'); name.textContent = entry.file.name; name.title = entry.file.name;
    const right = document.createElement('button'); right.type = 'button'; right.textContent = '→'; right.title = '向后移动'; right.disabled = index === refs.length-1;
    right.onclick = () => { [refs[index+1], refs[index]] = [refs[index], refs[index+1]]; renderRefs(); };
    const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = '×'; remove.title = '移除';
    remove.onclick = () => { URL.revokeObjectURL(entry.url); refs.splice(index, 1); renderRefs(); };
    controls.append(left, name, right, remove); card.append(thumb, controls); list.append(card);
  });
}
function addFiles(files) {
  setError('');
  for (const file of files) {
    if (refs.length >= 10) { setError('最多上传 10 张参考图。'); break; }
    if (!file.type.startsWith('image/')) { setError(`${file.name} 不是图片文件。`); continue; }
    if (file.size > 20 * 1024 * 1024) { setError(`${file.name} 超过 20 MB。`); continue; }
    refs.push({file, url: URL.createObjectURL(file)});
  }
  $('fileInput').value = '';
  renderRefs();
}
function showWorking(job) {
  $('emptyState').classList.add('hidden'); $('resultImage').classList.add('hidden'); $('resultActions').classList.add('hidden');
  $('workingState').classList.remove('hidden'); $('resultBadge').textContent = job.status === 'loading' ? '加载模型' : '生成中';
  $('workingTitle').textContent = job.status === 'loading' ? '正在加载模型' : '正在绘制画面';
  $('workingMessage').textContent = job.message;
  $('progressBar').style.width = `${job.progress || 0}%`; $('progressText').textContent = `${job.progress || 0}%`;
}
function showResult(job) {
  $('workingState').classList.add('hidden'); $('resultImage').src = job.image_url;
  $('resultImage').classList.remove('hidden'); $('resultActions').classList.remove('hidden');
  $('resultBadge').textContent = '已完成'; $('resultMeta').textContent = `种子 ${job.seed} · PNG`;
  $('download').href = job.image_url; $('download').download = job.filename;
}
async function pollJob(id) {
  try {
    const response = await fetch(`/api/jobs/${id}`);
    if (!response.ok) throw new Error('无法获取生成状态');
    const job = await response.json();
    if (job.status === 'done') { showResult(job); $('generate').disabled = false; updateStatus(); return; }
    if (job.status === 'error') {
      $('workingState').classList.add('hidden'); $('emptyState').classList.remove('hidden');
      $('resultBadge').textContent = '生成失败'; setError(job.message); $('generate').disabled = false; updateStatus(); return;
    }
    showWorking(job); pollTimer = setTimeout(() => pollJob(id), 1000);
  } catch (error) { setError(error.message); pollTimer = setTimeout(() => pollJob(id), 2000); }
}
async function generate() {
  setError('');
  const prompt = $('prompt').value.trim();
  if (!prompt) { setError('请先输入提示词。'); $('prompt').focus(); return; }
  const form = new FormData();
  for (const id of ['prompt','negative','ratio','resolution','reference_resolution','steps','seed','cfg']) {
    form.append(id === 'negative' ? 'negative_prompt' : id, $(id).value);
  }
  form.set('transparent', $('transparent').checked ? 'true' : 'false');
  refs.forEach(entry => form.append('references', entry.file, entry.file.name));
  $('generate').disabled = true; $('resultBadge').textContent = '提交中';
  try {
    const response = await fetch('/api/generate', {method:'POST', body:form});
    const data = await response.json();
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '提交失败，请检查参数。');
    showWorking({status:'loading', message:'准备加载模型…', progress:0});
    clearTimeout(pollTimer); pollJob(data.job_id);
  } catch (error) { setError(error.message); $('generate').disabled = false; $('resultBadge').textContent = '等待创作'; }
}
$('prompt').addEventListener('input', () => $('promptCount').textContent = `${$('prompt').value.length} / 5000`);
$('steps').addEventListener('input', () => $('stepsValue').textContent = $('steps').value);
$('cfg').addEventListener('input', () => $('cfgValue').textContent = Number($('cfg').value).toFixed(1));
$('dropZone').onclick = () => $('fileInput').click();
$('fileInput').onchange = (event) => addFiles(event.target.files);
$('dropZone').ondragover = (event) => { event.preventDefault(); $('dropZone').classList.add('dragover'); };
$('dropZone').ondragleave = () => $('dropZone').classList.remove('dragover');
$('dropZone').ondrop = (event) => { event.preventDefault(); $('dropZone').classList.remove('dragover'); addFiles(event.dataTransfer.files); };
$('generate').onclick = generate;
updateStatus();

