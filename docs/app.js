(function(){
  'use strict';
  var MAX_BYTES = 300 * 1024 * 1024;
  var $ = function(id){ return document.getElementById(id); };
  var state = {
    profile: null,
    templates: {},
    file: null,
    busy: false,
    result: null,
    tab: 'sop',
    docx: null
  };

  var els = {
    fileInput: $('fileInput'), dropzone: $('dropzone'), fileMeta: $('fileMeta'),
    fileName: $('fileName'), fileSize: $('fileSize'), fileClear: $('fileClear'),
    opName: $('opName'), templateSel: $('templateSel'), intervalSel: $('intervalSel'),
    dateInput: $('dateInput'), startBtn: $('startBtn'), resetBtn: $('resetBtn'),
    progressBox: $('progressBox'), progressText: $('progressText'), progressPercent: $('progressPercent'),
    progressBar: $('progressBar'), progressStage: $('progressStage'), errorBox: $('errorBox'),
    resultSub: $('resultSub'), resultActions: $('resultActions'), emptyState: $('emptyState'),
    resultBox: $('resultBox'), metrics: $('metrics'), warnBox: $('warnBox'), preview: $('preview'),
    tabs: Array.prototype.slice.call(document.querySelectorAll('.tab')),
    copyBtn: $('copyBtn'), dlMdBtn: $('dlMdBtn'), dlDocxBtn: $('dlDocxBtn'),
    dlDocxFallback: $('dlDocxFallback'), docxNote: $('docxNote')
  };

  function esc(s){
    return String(s === null || s === undefined ? '' : s)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }
  function inlineMd(text){
    var e = esc(text);
    e = e.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
    return e;
  }
  function splitRow(line){
    var s = line.trim();
    if (s.charAt(0) === '|') s = s.slice(1);
    if (s.charAt(s.length - 1) === '|') s = s.slice(0, -1);
    return s.split('|').map(function(c){ return c.trim(); });
  }
  function isTableSep(line){
    return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
  }
  function renderMarkdown(md){
    var lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
    var out = [], i = 0;
    while (i < lines.length){
      var line = lines[i];
      if (/^\s*\|/.test(line)){
        var tbl = [line], j = i + 1;
        while (j < lines.length && /^\s*\|/.test(lines[j])){ tbl.push(lines[j]); j++; }
        var rows = [];
        for (var k = 0; k < tbl.length; k++){ if (!isTableSep(tbl[k])) rows.push(splitRow(tbl[k])); }
        if (rows.length){
          var html = '<table><thead><tr>' + rows[0].map(function(c){ return '<th>' + inlineMd(c) + '</th>'; }).join('') + '</tr></thead><tbody>';
          for (var ri = 1; ri < rows.length; ri++){
            html += '<tr>' + rows[ri].map(function(c){ return '<td>' + inlineMd(c) + '</td>'; }).join('') + '</tr>';
          }
          html += '</tbody></table>';
          out.push(html);
        }
        i = j;
        continue;
      }
      var m;
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))){
        var lv = m[1].length;
        out.push('<h' + lv + '>' + inlineMd(m[2]) + '</h' + lv + '>');
      } else if (/^\s*---+\s*$/.test(line) || /^\s*\*\*\*+\s*$/.test(line)){
        out.push('<hr>');
      } else if ((m = line.match(/^\s*>\s?(.*)$/))){
        var q = [m[1]];
        while (i + 1 < lines.length && /^\s*>\s?(.*)$/.test(lines[i + 1])){ i++; q.push(lines[i].replace(/^\s*>\s?/, '')); }
        out.push('<blockquote><p>' + q.map(inlineMd).join('<br>') + '</p></blockquote>');
      } else if (/^\s*[-*+]\s+/.test(line)){
        var ul = [];
        while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])){ ul.push('<li>' + inlineMd(lines[i].replace(/^\s*[-*+]\s+/, '')) + '</li>'); i++; }
        out.push('<ul>' + ul.join('') + '</ul>');
        continue;
      } else if (/^\s*\d+[.)]\s+/.test(line)){
        var ol = [];
        while (i < lines.length && /^\s*\d+[.)]\s+/.test(lines[i])){ ol.push('<li>' + inlineMd(lines[i].replace(/^\s*\d+[.)]\s+/, '')) + '</li>'); i++; }
        out.push('<ol>' + ol.join('') + '</ol>');
        continue;
      } else if (/^\s*$/.test(line)){
        i++; continue;
      } else {
        var p = [line];
        while (i + 1 < lines.length && !/^\s*$/.test(lines[i + 1]) && !/^#{1,6}\s/.test(lines[i + 1]) && !/^\s*[-*+]\s+/.test(lines[i + 1]) && !/^\s*\|/.test(lines[i + 1]) && !/^>\s?/.test(lines[i + 1])){
          i++; p.push(lines[i]);
        }
        out.push('<p>' + p.map(function(x){ return inlineMd(x.replace(/\s+$/, '')); }).join('<br>') + '</p>');
      }
      i++;
    }
    return out.join('\n');
  }

  function pad2(n){ return (n < 10 ? '0' : '') + n; }
  function todayIso(){
    var d = new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function dateToChinese(s){
    var m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})$/);
    return m ? (m[1] + '年' + m[2] + '月' + m[3] + '日') : '';
  }
  function todayChinese(){
    var d = new Date();
    return d.getFullYear() + '年' + pad2(d.getMonth() + 1) + '月' + pad2(d.getDate()) + '日';
  }
  function fmtSize(bytes){
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
    return (bytes / 1024 / 1024).toFixed(1) + ' MB';
  }
  function baseName(name){
    return String(name || '').replace(/\.[^.]+$/, '')
      .replace(/[（(](考试版|培训版|教学版|版)[）)]$/g, '')
      .replace(/[_]+/g, ' ').trim().slice(0, 60);
  }
  function showError(msg){
    els.errorBox.textContent = msg;
    els.errorBox.hidden = false;
  }
  function clearError(){ els.errorBox.hidden = true; els.errorBox.textContent = ''; }
  function setProgress(percent, text, stage){
    var p = Math.max(0, Math.min(100, Math.round(percent || 0)));
    els.progressBox.hidden = false;
    els.progressBar.style.width = p + '%';
    els.progressPercent.textContent = p + '%';
    if (text) els.progressText.textContent = text;
    if (stage) els.progressStage.textContent = stage;
  }
  function resetProgress(){ els.progressBox.hidden = true; els.progressBar.style.width = '0%'; els.progressPercent.textContent = '0%'; els.progressText.textContent = '准备中'; els.progressStage.textContent = '等待开始'; }

  function setFile(file){
    clearError();
    if (!file) return;
    if (!(file.type && file.type.indexOf('video/') === 0) && !/\.(mp4|mov|webm|mkv|avi)$/i.test(file.name || '')){
      showError('请选择视频文件（支持 MP4 / MOV / WebM 等格式）。');
      els.fileInput.value = '';
      return;
    }
    if (!file.size){ showError('这个视频文件是空的，请换一个文件。'); els.fileInput.value = ''; return; }
    if (file.size > MAX_BYTES){
      showError('视频超过 300 MB 上限（当前 ' + fmtSize(file.size) + '）。请先压缩或裁剪视频后再上传。');
      els.fileInput.value = '';
      return;
    }
    state.file = file;
    els.fileName.textContent = file.name;
    els.fileSize.textContent = fmtSize(file.size);
    els.fileMeta.hidden = false;
    if (!els.opName.value.trim()) els.opName.value = baseName(file.name);
    els.startBtn.disabled = state.busy;
  }
  function clearFile(){
    state.file = null;
    els.fileInput.value = '';
    els.fileMeta.hidden = true;
    els.startBtn.disabled = true;
  }

  function bind(){
    els.fileInput.addEventListener('change', function(){ setFile(els.fileInput.files && els.fileInput.files[0]); });
    els.fileClear.addEventListener('click', function(e){ e.preventDefault(); e.stopPropagation(); clearFile(); });
    ['dragenter','dragover'].forEach(function(evt){
      els.dropzone.addEventListener(evt, function(e){ e.preventDefault(); els.dropzone.classList.add('dragover'); });
    });
    ['dragleave','dragend','drop'].forEach(function(evt){
      els.dropzone.addEventListener(evt, function(e){ e.preventDefault(); els.dropzone.classList.remove('dragover'); });
    });
    els.dropzone.addEventListener('drop', function(e){
      if (state.busy) return;
      var f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) setFile(f);
    });
    els.startBtn.addEventListener('click', start);
    els.resetBtn.addEventListener('click', reset);
    els.tabs.forEach(function(tab){
      tab.addEventListener('click', function(){
        if (!state.result) return;
        state.tab = tab.getAttribute('data-tab');
        els.tabs.forEach(function(t){ var on = t === tab; t.classList.toggle('active', on); t.setAttribute('aria-selected', on ? 'true' : 'false'); });
        els.preview.innerHTML = renderMarkdown(state.result[tabKey(state.tab)]);
        scheduleDocxBuild();
      });
    });
    els.copyBtn.addEventListener('click', copyMarkdown);
    els.dlMdBtn.addEventListener('click', downloadMd);
    els.dlDocxBtn.addEventListener('click', downloadDocx);
  }

  function tabKey(tab){ return tab === 'rubric' ? 'rubric_md' : (tab === 'quality' ? 'quality_md' : 'sop_md'); }
  function tabLabel(tab){ return tab === 'rubric' ? '评分表' : (tab === 'quality' ? '解析质量报告' : 'SOP标准'); }
  function currentMd(){ return state.result ? (state.result[tabKey(state.tab)] || '') : ''; }
  function setBusy(busy){
    state.busy = busy;
    els.startBtn.disabled = busy || !state.file;
    els.startBtn.textContent = busy ? '解析中…' : '开始解析';
    els.resetBtn.disabled = busy;
    els.fileInput.disabled = busy;
    [els.templateSel, els.intervalSel, els.opName, els.dateInput].forEach(function(el){ el.disabled = busy; });
    els.copyBtn.disabled = busy; els.dlMdBtn.disabled = busy; els.dlDocxBtn.disabled = busy;
  }

  function metricHtml(items){
    return items.map(function(it){
      return '<div class="metric"><span class="mv">' + esc(it[0]) + '</span><span class="ml">' + esc(it[1]) + '</span></div>';
    }).join('');
  }
  function renderResult(result){
    state.result = result;
    state.tab = 'sop';
    var profileLabel = result.profile_id ? (result.profile_id + '模板') : '通用草稿';
    els.resultSub.textContent = result.title + ' · ' + profileLabel + ' · ' + new Date().toLocaleString('zh-CN');
    var m = result.metrics || {};
    var items = [
      [m.frames || 0, '抽帧数'],
      [(m.ocr_ok || 0) + ' / ' + ((m.ocr_ok || 0) + (m.ocr_failed || 0)), 'OCR 成功'],
      [m.labels || 0, '操作标签事件'],
      [m.slides || 0, 'PPT/文字块']
    ];
    if (m.slots_total) items.push([(m.slots_matched || 0) + ' / ' + m.slots_total, '时间槽匹配']);
    els.metrics.innerHTML = metricHtml(items);
    var warnings = result.warnings || [];
    if (warnings.length){
      els.warnBox.innerHTML = '<strong>需要注意（' + warnings.length + '）</strong><ul>' + warnings.map(function(w){ return '<li>' + esc(w) + '</li>'; }).join('') + '</ul>';
      els.warnBox.hidden = false;
    } else {
      els.warnBox.hidden = true; els.warnBox.innerHTML = '';
    }
    els.tabs.forEach(function(t){ var on = t.getAttribute('data-tab') === 'sop'; t.classList.toggle('active', on); t.setAttribute('aria-selected', on ? 'true' : 'false'); });
    els.preview.innerHTML = renderMarkdown(result.sop_md || '');
    els.emptyState.hidden = true;
    els.resultBox.hidden = false;
    els.resultActions.hidden = false;
    invalidateDocx();
    scheduleDocxBuild();
    resetProgress();
  }

  async function loadData(){
    var bad = function(url){ return fetch(url, {cache: 'no-store'}).then(function(r){ if (!r.ok) throw new Error(url + ' HTTP ' + r.status); return r; }); };
    var results = await Promise.all([bad('data/profile.json').then(function(r){ return r.json(); }), bad('data/sop.template.md').then(function(r){ return r.text(); }), bad('data/rubric.template.md').then(function(r){ return r.text(); })]);
    state.profile = results[0];
    state.templates = {sop: results[1], rubric: results[2]};
  }

  async function start(){
    if (state.busy || !state.file) return;
    clearError();
    if (!state.profile || !state.templates.sop || !state.templates.rubric){
      try { await loadData(); }
      catch(e){ showError('模板数据加载失败：' + (e && e.message ? e.message : e) + '。请通过 https 页面访问（或本地 http 服务），不要直接双击打开 HTML 文件。'); return; }
    }
    if (!window.SopgenPipeline || !window.Tesseract){
      showError('解析组件未加载成功，请刷新页面重试。');
      return;
    }
    if (state.file.size > MAX_BYTES){
      showError('视频超过 300 MB 上限，请压缩或裁剪后再上传。');
      return;
    }
    setBusy(true);
    state.result = null;
    els.emptyState.hidden = true;
    els.resultBox.hidden = true;
    els.resultActions.hidden = true;
    setProgress(1, '读取视频', '正在读取视频信息…');
    var useProfile = els.templateSel.value === 'profile';
    var options = {
      profile: useProfile ? state.profile : null,
      templates: state.templates,
      interval: parseFloat(els.intervalSel.value) || 0.85,
      dateDisplay: dateToChinese(els.dateInput.value) || todayChinese(),
      opType: els.opName.value.trim() || undefined,
      maxWidth: 1280,
      onProgress: function(p){
        var title = {probe: '读取视频', 'ocr-init': '加载 OCR 模型', ocr: '识别画面', analyze: '分析时间轴', render: '生成文档', done: '解析完成'}[p.stage] || '处理中';
        setProgress(p.percent, title, p.message || '');
      }
    };
    try {
      var result = await window.SopgenPipeline.extractAndParse(state.file, options);
      if (!result || !result.sop_md) throw new Error('解析未返回文档内容');
      renderResult(result);
    } catch (e){
      resetProgress();
      var msg = (e && e.message) ? e.message : String(e);
      if (/out of memory|memory/i.test(msg)) msg = '浏览器内存不足。请尝试更大的抽帧间隔、更小的视频，或关闭其他标签页后重试。';
      showError('解析失败：' + msg);
    } finally {
      setBusy(false);
      els.emptyState.hidden = !!state.result;
    }
  }

  function reset(){
    if (state.busy) return;
    clearError();
    clearFile();
    state.result = null;
    state.tab = 'sop';
    els.opName.value = '';
    els.templateSel.value = 'profile';
    els.intervalSel.value = '0.85';
    els.dateInput.value = todayIso();
    els.emptyState.hidden = false;
    els.resultBox.hidden = true;
    els.resultActions.hidden = true;
    invalidateDocx();
    els.resultSub.textContent = '上传视频后，结果会显示在这里';
    resetProgress();
  }

  function triggerDownload(url, filename){
    var a = document.createElement('a');
    a.href = url; a.download = filename; a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    setTimeout(function(){ a.remove(); }, 1200);
  }
  function downloadBlob(blob, filename){
    var url = URL.createObjectURL(blob);
    triggerDownload(url, filename);
    setTimeout(function(){ URL.revokeObjectURL(url); }, 800);
  }
  function downloadMd(){
    if (!state.result) return;
    if (!window.SopgenDocx){ showError('导出组件未加载成功，请刷新页面重试。'); return; }
    var blob = new Blob([currentMd()], {type: 'text/markdown;charset=utf-8'});
    downloadBlob(blob, window.SopgenDocx.safeName(state.result.title) + ' - ' + tabLabel(state.tab) + '.md');
  }
  function invalidateDocx(){
    if (state.docx && state.docx.url) { try { URL.revokeObjectURL(state.docx.url); } catch(e){} }
    state.docx = null;
    if (els.dlDocxFallback){ els.dlDocxFallback.hidden = true; els.dlDocxFallback.removeAttribute('href'); }
    if (els.docxNote){ els.docxNote.hidden = true; els.docxNote.textContent = ''; }
  }
  async function buildDocx(){
    if (!state.result) return null;
    if (!window.SopgenDocx || !window.docx) throw new Error('Word 导出组件未加载成功，请刷新页面重试');
    var md = currentMd();
    var filename = window.SopgenDocx.safeName(state.result.title) + ' - ' + tabLabel(state.tab) + '.docx';
    if (state.docx && state.docx.md === md && state.docx.filename === filename) return state.docx;
    var blob = await window.SopgenDocx.mdToBlob(md);
    if (state.docx && state.docx.url) { try { URL.revokeObjectURL(state.docx.url); } catch(e){} }
    var url = URL.createObjectURL(blob);
    state.docx = { md: md, filename: filename, blob: blob, url: url };
    if (els.dlDocxFallback){
      els.dlDocxFallback.href = url;
      els.dlDocxFallback.setAttribute('download', filename);
      els.dlDocxFallback.hidden = false;
    }
    if (els.docxNote){
      els.docxNote.textContent = 'Word 已生成。如果点击“下载 Word”没有开始下载，请点“直接保存 Word”备用链接。';
      els.docxNote.hidden = false;
    }
    return state.docx;
  }
  var docxBuildTimer = null;
  function scheduleDocxBuild(){
    if (docxBuildTimer) clearTimeout(docxBuildTimer);
    docxBuildTimer = setTimeout(function(){
      docxBuildTimer = null;
      if (!state.result || state.busy) return;
      buildDocx().catch(function(){});
    }, 60);
  }
  async function downloadDocx(){
    if (!state.result) return;
    if (!window.SopgenDocx || !window.docx){ showError('Word 导出组件未加载成功，请刷新页面重试。'); return; }
    els.dlDocxBtn.disabled = true;
    var old = els.dlDocxBtn.textContent;
    els.dlDocxBtn.textContent = '正在生成…';
    try {
      var item = await buildDocx();
      var isTouch = window.matchMedia && window.matchMedia('(pointer: coarse)').matches;
      if (isTouch && navigator.canShare && navigator.canShare({ files: [new File([item.blob], item.filename, { type: item.blob.type || 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })] })) {
        try {
          await navigator.share({ files: [new File([item.blob], item.filename, { type: item.blob.type || 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' })], title: item.filename });
          return;
        } catch(shareErr){ /* user cancelled or unsupported: fall through to download */ }
      }
      triggerDownload(item.url, item.filename);
    } catch(e){
      showError('生成 Word 文档失败：' + (e && e.message ? e.message : e));
    } finally {
      els.dlDocxBtn.textContent = old;
      els.dlDocxBtn.disabled = state.busy;
    }
  }
  async function copyMarkdown(){
    if (!state.result) return;
    var text = currentMd();
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) await navigator.clipboard.writeText(text);
      else throw new Error('no clipboard');
      els.copyBtn.textContent = '已复制';
    } catch(e){
      var ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); els.copyBtn.textContent = '已复制'; } catch(err){ els.copyBtn.textContent = '复制失败'; }
      ta.remove();
    }
    setTimeout(function(){ els.copyBtn.textContent = '复制 Markdown'; }, 1600);
  }

  async function init(){
    els.dateInput.value = todayIso();
    bind();
    try { await loadData(); }
    catch(e){
      showError('初始化失败：无法加载模板数据（' + (e && e.message ? e.message : e) + '）。请通过网站地址访问；如果直接打开了本地 HTML 文件，请改用本地 HTTP 服务或 GitHub Pages 链接。');
    }
    if (!window.Tesseract) showError('OCR 组件未加载成功，请检查网络或刷新页面。');
    if (!window.docx) showError('Word 导出组件未加载成功，请检查网络或刷新页面。');
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();