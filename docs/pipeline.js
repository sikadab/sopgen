(function(){
  'use strict';

  var DEFAULT_FIXES = [
    ['采皿', '采血'], ['注事顶', '注意事项'], ['事顶', '事项'], ['签薯', '签署'],
    ['一冫久性', '一次性'], ['冫久性', '次性'], ['静泳', '静脉'], ['止皿带', '止血带'],
    ['棉鉴', '棉签'], ['压追', '压迫'], ['患老', '患者'], ['核対', '核对'],
    ['氵台', '治'], ['济手', '洗手'], ['诜手', '洗手'], ['冼手', '洗手'],
    ['消击', '消毒'], ['注事頂', '注意事项'], ['免洗手消毒液]', '免洗手消毒液1瓶'],
    ['规沁', '规范'], ['规蕊', '规范'], ['规泄', '规范'], ['佩戴口音', '佩戴口罩'],
    ['止血市', '止血带'], ['评佑', '评估'], ['意匀', '混匀'], ['执行音', '执行单'],
    ['污手', '洗手']
  ];
  var DEFAULT_LABEL_PATTERNS = [
    '规范洗手','快速洗手','外科洗手法?','佩戴口罩?','戴口罩','戴手套','脱手套',
    '核对','查对','评估','告知','解释','消毒','穿刺','进针','采血','混匀',
    '拔针','按压','止血带','扎止血带','松拳','卧位','体位','用物准备','用物检查','药品准备',
    '整理用物','签署','测量','注射','输液','换药','吸氧','导尿','插管','吸痰',
    '心电监护','心肺复苏','除颤','雾化','留置针','标本送','操作前','操作后',
    '再次评估','身份信息','医嘱','条码','床头卡','腕带','注意事项','记录'
  ];
  var CLOCK_RE = /(\d{1,3})\s*[:：]\s*(\d{2})/;
  var META_RE = /^(操作者|标准化病人|指导老师)\s*[:：]|^重播$|^重播[:：]?$/;
  var UI_NOISE_RE = /^[\d口囗园阝]{0,2}(消息|文档|AI表格|工作台|通讯录|会议|钉盘|日历|待办|DING|宜搭|项目|邮箱|更多|应用中心|应用搭建)\d*$|^\d*e护助手$|^Q?搜索.*$|搜索.*Ctrl.*Shift.*|Ctrl\+Shift\+F|^河南省人.*$|^河鬲省.*$|^河南省医$|^HENAN.*$|^[A-Z]{3,}$|^PEOVLF.*$|^IIOSPITA.*$|^IIENAN.*$/i;
  var WATERMARK_RE = /^[\u4e00-\u9fff]{2,5}\s*\d{4,6}$/;
  var MATERIAL_WORDS = /免洗手消毒液|消毒液\d|治疗盘|棉签|吉尔碘|采血管|利器盒/;
  var PHASES = [
    ['（一）操作前准备', '一、操作前准备', 20],
    ['（二）评估与核对', '二、评估与核对', 20],
    ['（三）操作过程', '三、操作过程', 40],
    ['（四）操作后处理', '四、操作后处理', 20]
  ];

  function pad2(n){ return (n < 10 ? '0' : '') + n; }
  function fmtTime(sec){
    if (sec === null || sec === undefined || sec === '') return '—';
    var s = Math.round(Number(sec));
    if (!isFinite(s)) return '—';
    if (s < 0) s = 0;
    return pad2(Math.floor(s / 60)) + ':' + pad2(s % 60);
  }
  function fmtDuration(sec){
    if (sec === null || sec === undefined || sec === '') return '—';
    var s = Math.round(Number(sec));
    if (!isFinite(s)) return '—';
    var m = Math.floor(s / 60), r = s % 60;
    if (m >= 60) { var h = Math.floor(m / 60); m = m % 60; return h + '小时' + pad2(m) + '分' + pad2(r) + '秒'; }
    return m + '分' + pad2(r) + '秒';
  }
  function todayText(d){
    if (d) return d;
    var t = new Date();
    return t.getFullYear() + '年' + pad2(t.getMonth() + 1) + '月' + pad2(t.getDate()) + '日';
  }
  function compileFixes(profileFixes){
    var out = [], seen = {};
    var list = (profileFixes || []).concat(DEFAULT_FIXES);
    for (var i = 0; i < list.length; i++){
      var w = list[i][0];
      if (w && !seen[w]) { seen[w] = 1; out.push(list[i]); }
    }
    return out;
  }
  function normalizeDisplay(text, fixes){
    var t = String(text || '').replace(/\s+/g, '');
    for (var i = 0; i < fixes.length; i++) t = t.split(fixes[i][0]).join(fixes[i][1]);
    return t.trim();
  }
  function normalizeKey(text, fixes){
    var t = String(text || '').normalize('NFKC').replace(/\s+/g, '');
    for (var i = 0; i < fixes.length; i++) t = t.split(fixes[i][0]).join(fixes[i][1]);
    return t.toLowerCase().replace(/^[：:，,。.、;；!！?？]+|[：:，,。.、;；!！?？]+$/g, '');
  }
  function isNoiseLine(t, line, fw, fh){
    if (t.length < 2) return true;
    if (!/[\u4e00-\u9fffA-Za-z0-9]/.test(t)) return true;
    if (WATERMARK_RE.test(t) || (t.indexOf('9852') >= 0 && t.length <= 14)) return true;
    if (UI_NOISE_RE.test(t)) return true;
    if ((t.indexOf('人民医院') >= 0 || /HOSPITAL/i.test(t)) && t.length <= 16) return true;
    var cjk = (t.match(/[\u4e00-\u9fff]/g) || []).length;
    if (cjk === 0){
      var up = (t.match(/[A-Z]/g) || []).length;
      var lo = (t.match(/[a-z]/g) || []).length;
      if (up >= 4 && lo === 0 && t.length >= 5) return true;
    }
    if (fw >= 900){
      var x = Number(line.x || 0), w = Number(line.w || 0);
      if (x + w / 2 < fw * 0.145 && !/\d/.test(t) && t.length <= 8 && !/[:：]/.test(t)) return true;
    }
    if (t.length <= 3 && /\d/.test(t) && cjk <= 1) return true;
    return false;
  }
  function cleanPatternText(p){
    return String(p || '').replace(/[$.*+?^|()[\]{}]/g, '').replace(/\s+/g, '');
  }
  function buildLabelVocab(profile, pats, defaults, fixes){
    var raw = [];
    if (profile && profile.label_patterns) raw = raw.concat(profile.label_patterns);
    if (defaults) raw = raw.concat(defaults);
    if (pats) raw = raw.concat(pats);
    var slots = (profile && profile.time_slots) || {};
    Object.keys(slots).forEach(function(k){
      var ps = slots[k].patterns || [];
      for (var i = 0; i < ps.length; i++) raw.push(cleanPatternText(ps[i]));
    });
    var out = [], seen = {};
    for (var j = 0; j < raw.length; j++){
      var t = cleanPatternText(raw[j]);
      if (!t || !/[\u4e00-\u9fff]/.test(t)) continue;
      var key = normalizeKey(t, fixes);
      if (!key || seen[key]) continue;
      seen[key] = 1;
      out.push({text:t, key:key});
    }
    return out;
  }
  function matchLabelVocab(text, vocab, fixes){
    var key = normalizeKey(text, fixes);
    if (!key) return null;
    var best = null, bestScore = 0;
    for (var i = 0; i < vocab.length; i++){
      var v = vocab[i];
      var s = key === v.key ? 1 : sim(key, v.key);
      if (s > bestScore){ bestScore = s; best = v; }
    }
    var need = key.length <= 2 ? 0.99 : 0.72;
    if (best && bestScore >= need) return {text:best.text, key:best.key, score:bestScore};
    return null;
  }
  function classifyFrame(frame, fixes, labelRe, vocab){
    var w = frame.width, h = frame.height, clockParts = [], outLines = [];
    var rawLines = frame.lines || [];
    for (var i = 0; i < rawLines.length; i++){
      var ln = rawLines[i];
      var raw = String(ln.text || '');
      var text = normalizeDisplay(raw, fixes);
      var key = normalizeKey(raw, fixes);
      var x = Number(ln.x || 0), y = Number(ln.y || 0), bw = Number(ln.w || 0), bh = Number(ln.h || 0);
      var yRatio = h ? (y + bh / 2) / h : 0;
      var kind = 'text';
      if (!key) kind = 'noise';
      else if (isNoiseLine(text, {x:x,y:y,w:bw,h:bh}, w, h)) kind = 'noise';
      else if (META_RE.test(text) || key === '重播') kind = 'meta';
      else {
        var cm = text.match(CLOCK_RE);
        if (cm && yRatio >= 0.72){
          var rest = text.replace(CLOCK_RE, '').replace(/[/／|:：.\s\-]/g, '');
          if (rest.length <= 3){ kind = 'clock'; clockParts.push(text); }
        }
        if (kind === 'text'){
          var isLabel = (text.length <= 20 && yRatio >= 0.42 && labelRe.test(text)
            && !META_RE.test(text) && !MATERIAL_WORDS.test(text) && !/[，。、；,;]/.test(text));
          if (!isLabel && vocab && vocab.length && text.length >= 2 && text.length <= 20
              && yRatio >= 0.42 && yRatio <= 0.86 && /[\u4e00-\u9fff]/.test(text)
              && !META_RE.test(text) && !MATERIAL_WORDS.test(text) && !/[，。、；,;：:]/.test(text)){
            var cxRatio = w ? (x + bw / 2) / w : 0;
            if (Math.abs(cxRatio - 0.5) <= 0.22){
              var fixed = matchLabelVocab(text, vocab, fixes);
              if (fixed){ text = fixed.text; key = fixed.key; isLabel = true; }
            }
          }
          if (isLabel) kind = 'label';
        }
      }
      outLines.push({text:text,key:key,raw:raw,x:x,y:y,w:bw,h:bh,kind:kind});
    }
    return {
      idx: frame.idx, time: frame.time, ms: frame.time * 1000, width: w, height: h,
      file: frame.idx, clock_raw: clockParts.join(' '), lines: outLines, error: frame.error || null
    };
  }
  function sim(a, b){
    if (!a || !b) return 0;
    if (a === b) return 1;
    var la = a.length, lb = b.length;
    if (!la || !lb) return 0;
    var prev = new Array(lb + 1);
    for (var j = 0; j <= lb; j++) prev[j] = 0;
    for (var i = 1; i <= la; i++){
      var cur = [0];
      for (var k = 1; k <= lb; k++){
        cur[k] = a.charAt(i - 1) === b.charAt(k - 1) ? prev[k - 1] + 1 : Math.max(prev[k], cur[k - 1]);
      }
      prev = cur;
    }
    return 2 * prev[lb] / (la + lb);
  }
  function similar(a, b, threshold){
    if (a === b) return true;
    if (!a || !b) return false;
    var s = a.length <= b.length ? a : b, l = a.length <= b.length ? b : a;
    if (s.length >= 4 && l.indexOf(s) >= 0 && s.length / l.length >= 0.6) return true;
    return sim(a, b) >= threshold;
  }
  function extractEvents(frames){
    var events = [];
    for (var fi = 0; fi < frames.length; fi++){
      var fc = frames[fi], t = fc.time;
      var labels = fc.lines.filter(function(l){ return l.kind === 'label'; });
      if (!labels.length) continue;
      labels.sort(function(a,b){ return (Math.round(a.y / 12) - Math.round(b.y / 12)) || (a.x - b.x); });
      var text = labels.map(function(l){ return l.text; }).join(' ');
      var key = labels.map(function(l){ return l.key; }).join('');
      if (!key) continue;
      if (events.length && similar(key, events[events.length - 1].key, 0.7)){
        var ev = events[events.length - 1];
        ev.end = Math.max(ev.end, t); ev.frames.push(fc.idx);
        if (text.length > ev.text.length){ ev.text = text; ev.key = key; }
      } else {
        events.push({text:text,key:key,start:t,end:t,frames:[fc.idx],source:'label'});
      }
    }
    for (var i = 0; i < events.length; i++) events[i].end = Math.max(events[i].end, events[i].start);
    return events;
  }
  function slidesMatch(prevKeys, curKey){
    if (!prevKeys || !prevKeys.length) return false;
    var tail = prevKeys.slice(-2);
    for (var i = 0; i < tail.length; i++){
      var pk = tail[i];
      if (!pk) continue;
      if (pk.indexOf(curKey) >= 0 || curKey.indexOf(pk) >= 0) return true;
      if (sim(pk, curKey) >= 0.6) return true;
    }
    return false;
  }
  function aggregateGroup(frameLines, frameCount){
    var variants = [];
    for (var fi = 0; fi < frameLines.length; fi++){
      var lines = frameLines[fi];
      for (var li = 0; li < lines.length; li++){
        var l = lines[li], placed = false;
        for (var vi = 0; vi < variants.length; vi++){
          var v = variants[vi];
          if (l.key === v.key || similar(l.key, v.key, 0.82)){
            v.count++; v.ys.push(l.y); v.xs.push(l.x);
            if (l.text.length > v.text.length){ v.text = l.text; v.key = l.key; }
            placed = true; break;
          }
        }
        if (!placed) variants.push({key:l.key,text:l.text,count:1,ys:[l.y],xs:[l.x]});
      }
    }
    var minSupport = Math.max(1, Math.round(0.2 * Math.max(1, frameCount)));
    var kept = variants.filter(function(v){ return v.count >= minSupport; });
    var result = [];
    for (var a = 0; a < kept.length; a++){
      var v1 = kept[a], drop = false;
      for (var b = 0; b < kept.length; b++){
        if (a === b) continue;
        var o = kept[b];
        if (v1.key !== o.key && v1.key.indexOf(o.key) >= 0 && v1.key.length < o.key.length){ drop = true; break; }
      }
      if (!drop) result.push(v1);
    }
    result.forEach(function(v){
      v.y = v.ys.reduce(function(s,x){return s+x;},0) / v.ys.length;
      v.x = v.xs.reduce(function(s,x){return s+x;},0) / v.xs.length;
    });
    result.sort(function(a,b){ return (Math.round(a.y / 16) - Math.round(b.y / 16)) || (a.x - b.x); });
    return result.map(function(v){ return {text:v.text,key:v.key,y:Math.round(v.y*10)/10,x:Math.round(v.x*10)/10,support:v.count}; });
  }
  function classifySlide(lines){
    var text = lines.map(function(l){ return l.key; }).join('');
    if (text.indexOf('用物准备') >= 0 || (text.indexOf('治疗车上层') >= 0 && text.indexOf('治疗车下层') >= 0)
        || (text.indexOf('清洁治疗盘') >= 0 && (text.indexOf('利器盒') >= 0 || text.indexOf('医疗废物桶') >= 0))) return '用物准备';
    if (/注意事项|注事[顶頂]|掌握正确采集|严格执行查对|严禁在输液/.test(text) || text.indexOf('清理用物') >= 0) return '注意事项';
    if (text.indexOf('案例') >= 0 || ((text.indexOf('患者') >= 0 || text.indexOf('病人') >= 0) && text.indexOf('岁') >= 0 && text.indexOf('床') >= 0)) return '案例';
    if (text.indexOf('操作者') >= 0 || text.indexOf('指导老师') >= 0 || text.indexOf('标准化病人') >= 0) return '片头信息';
    return '其它';
  }
  function extractSlides(frames){
    var groups = [];
    for (var fi = 0; fi < frames.length; fi++){
      var fc = frames[fi], t = fc.time;
      var lines = fc.lines.filter(function(l){ return l.kind === 'text' && l.text.length >= 2; });
      if (!lines.length) continue;
      lines.sort(function(a,b){ return (Math.round(a.y / 14) - Math.round(b.y / 14)) || (a.x - b.x); });
      var joined = lines.map(function(l){ return l.key; }).join('');
      if (joined.length < 4) continue;
      if (groups.length && slidesMatch(groups[groups.length - 1].allKeys, joined)){
        var g = groups[groups.length - 1];
        g.end = Math.max(g.end, t); g.frames.push(fc.idx); g.frameLines.push(lines); g.allKeys.push(joined);
      } else {
        groups.push({start:t,end:t,frames:[fc.idx],frameLines:[lines],allKeys:[joined]});
      }
    }
    return groups.map(function(g, gi){
      var lines = aggregateGroup(g.frameLines, g.frameLines.length);
      var cat = classifySlide(lines);
      return {index:gi, category:cat, start:g.start, end:g.end, frame_start:Math.min.apply(null,g.frames),
        frame_end:Math.max.apply(null,g.frames), frames:g.frames.slice(0,40), lines:lines,
        text:lines.map(function(l){return l.text;}).join('')};
    }).filter(function(s){ return s.lines.length; });
  }
  function extractMeta(frames){
    var roles = {operator:{}, patient:{}, teachers:{}}, titles = {};
    var roleRe = {
      operator: /操作者\s*[:：]\s*(.+)/,
      patient: /标准化?(?:病人|患者)\s*[:：]\s*(.+)/,
      teachers: /指导老师\s*[:：]\s*(.+)/
    };
    var titleRe = /(技术|操作|护理|流程).*(?:考试版|培训版|教学版|版)[）)]?$/;
    for (var fi = 0; fi < frames.length; fi++){
      var lines = frames[fi].lines;
      for (var li = 0; li < lines.length; li++){
        var l = lines[li];
        if (l.kind === 'noise') continue;
        var t = l.text;
        Object.keys(roleRe).forEach(function(role){
          var m = t.match(roleRe[role]);
          if (m){
            var val = m[1].replace(/^[：: ]+|[：: ]+$/g, '');
            if (val.length >= 1 && val.length <= 40) roles[role][val] = (roles[role][val] || 0) + 1;
          }
        });
        if (t.length <= 30 && titleRe.test(t) && t.indexOf('注意事项') < 0) titles[t] = (titles[t] || 0) + 1;
      }
    }
    function top(obj){
      var best = null, n = 0;
      Object.keys(obj).forEach(function(k){ if (obj[k] > n){ n = obj[k]; best = k; } });
      return best;
    }
    return {operator:top(roles.operator), patient:top(roles.patient), teachers:top(roles.teachers), video_title:top(titles)};
  }
  function categoryLines(slides, category){
    var variants = [];
    slides.forEach(function(s){
      if (s.category !== category) return;
      s.lines.forEach(function(l){
        var placed = false;
        for (var i = 0; i < variants.length; i++){
          var v = variants[i];
          if (l.key === v.key || similar(l.key, v.key, 0.85)){
            v.count++;
            if (l.text.length > v.text.length){ v.text = l.text; v.key = l.key; }
            placed = true; break;
          }
        }
        if (!placed) variants.push({key:l.key,text:l.text,count:1,order:variants.length});
      });
    });
    return variants;
  }
  function extractMaterials(slides){
    var variants = categoryLines(slides, '用物准备');
    if (!variants.length) return null;
    var joined = variants.map(function(v){ return v.text; }).join('').replace(/\]/g, '1').replace(/．/g, '、');
    var iu = joined.indexOf('治疗车上层'); if (iu < 0) iu = joined.indexOf('上层');
    var il = joined.indexOf('治疗车下层'); if (il < 0) il = joined.indexOf('下层', iu >= 0 ? iu + 1 : 0);
    if (iu < 0 || il < 0 || il <= iu) return null;
    var upper = joined.slice(iu, il).replace(/^(治疗车上层|上层)[:：]?/, '');
    var lower = joined.slice(il).replace(/^(治疗车下层|下层)[:：]?/, '');
    upper = upper.split(/治疗车上层|用物准备|静脉采血/)[0];
    lower = lower.split(/用物准备|静脉采血/)[0];
    function splitItems(s){
      s = s.replace(/^[、，,；;。 ]+|[、，,；;。 ]+$/g, '');
      var items = [];
      s.split(/[、，,；;]/).forEach(function(raw){
        var it = raw.replace(/^[、，,；;。 ]+|[、，,；;。 ]+$/g, '');
        if (!it) return;
        it = it.replace(/〈/g,'（').replace(/》/g,'）').replace(/\]/g,'1');
        if (!/[\u4e00-\u9fff]/.test(it) || it.length < 2) return;
        if (/[^\u4e00-\u9fffA-Za-z0-9（）()\-—~～/、.．%+：:]/.test(it)) return;
        var k = normalizeKey(it, DEFAULT_FIXES);
        for (var i = 0; i < items.length; i++){
          var ik = normalizeKey(items[i], DEFAULT_FIXES);
          if (ik === k || ik.indexOf(k) >= 0) return;
        }
        items = items.filter(function(x){
          var xk = normalizeKey(x, DEFAULT_FIXES);
          return xk.indexOf(k) < 0;
        });
        items.push(it);
      });
      return items;
    }
    var up = splitItems(upper), lo = splitItems(lower);
    if (up.length < 3 || lo.length < 2) return null;
    return {'上层': up, '下层': lo};
  }
  function extractNotes(slides){
    var variants = categoryLines(slides, '注意事项');
    if (!variants.length) return null;
    var joined = variants.map(function(v){ return v.text; }).join('');
    joined = joined.replace(/^(静脉采血技术)?(注意事项|注事[顶頂]|静脉采皿注事[顶頂])[:：]?/, '');
    joined = joined.replace(/\]、/g, '1、');
    var m = joined.match(/\d+\s*[、.．]/);
    if (!m) return null;
    var body = joined.slice(m.index);
    var parts = body.split(/(?=\d+\s*[、.．])/);
    var items = [];
    parts.forEach(function(p){
      p = p.trim();
      if (!p) return;
      p = p.replace(/^\d+\s*[、.．]\s*/, '').replace(/^[；;。 ]+|[；;。 ]+$/g, '');
      if (p.length >= 8) items.push(/。$/.test(p) ? p : p + '。');
    });
    return items.length >= 3 ? items : null;
  }
  function extractCase(slides){
    var variants = categoryLines(slides, '案例');
    if (!variants.length) return null;
    var text = variants.map(function(v){ return v.text; }).join('');
    var m = text.match(/(?:患者|病人)\s*[:：]?/);
    if (!m) return null;
    text = text.slice(m.index + m[0].length).replace(/\s+/g, ' ').trim();
    return text.length >= 10 ? text : null;
  }
  function matchSlots(timeSlots, events, slides, fixes){
    fixes = fixes || DEFAULT_FIXES;
    var pool = events.map(function(e){ return {text:e.text, key:e.key, start:e.start, end:e.end, source:'label', frames:e.frames}; });
    slides.forEach(function(s){
      if (s.category && s.category !== '其它'){
        pool.push({text:s.category, key:normalizeKey(s.category, DEFAULT_FIXES), start:s.start, end:s.end, source:'slide', frames:s.frames.slice(0,1)});
      }
    });
    pool.sort(function(a,b){ return (a.start - b.start) || ((a.source === 'label' ? 0 : 1) - (b.source === 'label' ? 0 : 1)); });
    var results = {};
    Object.keys(timeSlots || {}).forEach(function(slot){
      var spec = timeSlots[slot];
      var pats = spec.patterns || [slot];
      var src = spec.source || 'any';
      var nth = parseInt(spec.nth || 1, 10);
      var rx, exrx = null;
      try { rx = new RegExp(pats.map(function(p){ return '(?:' + p + ')'; }).join('|'), 'i'); }
      catch(e){ rx = new RegExp(pats.map(function(p){ return p.replace(/[.^$*+?()|[\]\\{}]/g, '\\$&'); }).join('|'), 'i'); }
      if (spec.exclude && spec.exclude.length){
        try { exrx = new RegExp(spec.exclude.map(function(p){ return '(?:' + p + ')'; }).join('|'), 'i'); } catch(e){ exrx = null; }
      }
      var matches = pool.filter(function(e){
        return (src === 'any' || e.source === src) && rx.test(e.text || '') && !(exrx && exrx.test(e.text || ''));
      });
      if (!matches.length){
        var scored = [];
        for (var pi = 0; pi < pool.length; pi++){
          var pe = pool[pi];
          if (src !== 'any' && pe.source !== src) continue;
          if (exrx && exrx.test(pe.text || '')) continue;
          var bestScore = 0;
          for (var qi = 0; qi < pats.length; qi++){
            var lit = cleanPatternText(pats[qi]);
            if (!lit) continue;
            var pk = normalizeKey(lit, fixes);
            if (!pk) continue;
            var sc = pe.key === pk ? 1 : sim(pe.key, pk);
            var need = pk.length <= 2 ? 0.99 : 0.72;
            if (sc >= need && sc > bestScore) bestScore = sc;
          }
          if (bestScore > 0) scored.push({e:pe, score:bestScore});
        }
        scored.sort(function(a,b){ return b.score - a.score; });
        matches = scored.map(function(x){ return x.e; });
      }
      if (matches.length >= nth){
        var m = matches[nth - 1];
        results[slot] = {start:m.start, end:m.end, text:m.text, source:m.source, frames:m.frames.slice(0,1), nth:nth, total_matches:matches.length};
      } else results[slot] = null;
    });
    return results;
  }

  function makeReview(){
    var items = [];
    return {
      items: items,
      add: function(level, code, message){
        items.push({level:level, code:code, message:message});
      }
    };
  }
  function reviewWarnText(review){
    return review.items.filter(function(it){ return it.level === 'warn' || it.level === 'error'; })
      .map(function(it){ return '[' + it.level + '][' + it.code + '] ' + it.message; });
  }
  function phaseOf(text){
    var t = text || '';
    if (/整理|记录|签署|送检|操作后|注意事项|5分钟后|标本送|标本存放/.test(t)) return 3;
    if (/核对|评估|解释|告知|查对|身份|医嘱|条码|卧位|体位/.test(t)) return 1;
    if (/准备|洗手|口罩|手套|用物|治疗车|环境/.test(t)) return 0;
    if (/消毒|穿刺|进针|采血|混匀|拔针|按压|止血带|松拳|标本|操作/.test(t)) return 2;
    return 2;
  }

  function renderGeneric(opType, extraction, info, review){
    var events = extraction.events || [], slides = extraction.slides || [];
    var title = opType || info.type || '未命名操作';
    var dateTxt = info.date_display || todayText();
    var durTxt = fmtDuration(info.total_sec);
    var sourceDesc = info.source_desc || '—';
    var calibDesc = info.calib_desc || '采帧时间（未校准）';
    var frames = info.frames || 0, ocrOk = info.ocr_ok || 0, ocrFailed = info.ocr_failed || 0;
    var meta = extraction.meta || {};
    var bits = [];
    [['operator','操作者'],['patient','标准化病人'],['teachers','指导老师']].forEach(function(p){
      if (meta[p[0]]) bits.push(p[1] + meta[p[0]]);
    });
    var metaTxt = bits.length ? bits.join('；') : '—';
    var videoTitle = meta.video_title || title;
    var note = '本稿为 sopgen 对未内置模板的操作类型生成的通用自动解析草稿：仅包含视频画面中可识别的操作步骤标签与 PPT/画面文字；'
      + '操作目的、适用范围、操作前评估、注意事项、并发症预防以及评分细则（各单项分值与扣分标准）等需人工补充。'
      + '内容与时间点以人工复核为准，正式培训考核请以所在医院制度与官方评分表为准。';
    var s = [];
    s.push('# ' + title + '操作标准（自动解析草稿）'); s.push('');
    s.push('**依据**：' + sourceDesc + ' 视频《' + videoTitle + '》自动解析  ');
    s.push('**视频时长**：' + durTxt + '  ');
    s.push('**解析日期**：' + dateTxt + '  ');
    s.push('**视频人员信息**：' + metaTxt); s.push('');
    s.push('> 说明：' + note); s.push(''); s.push('---'); s.push('');
    s.push('## 一、解析说明'); s.push('');
    s.push('- 输入来源：' + sourceDesc);
    s.push('- 视频时长：' + durTxt);
    s.push('- 时间轴方式：' + calibDesc);
    s.push('- 抽帧与 OCR：共 ' + frames + ' 帧，OCR 成功 ' + ocrOk + ' 帧 / 失败 ' + ocrFailed + ' 帧');
    s.push('- 识别结果：操作步骤标签 ' + events.length + ' 个；PPT/画面文字块 ' + slides.length + ' 段'); s.push('');
    s.push('## 二、操作流程与视频时间点'); s.push('');
    s.push('| 序号 | 时间点 | 画面标签/步骤 |'); s.push('|---|---|---|');
    if (events.length){
      events.forEach(function(ev, i){ s.push('| ' + (i + 1) + ' | ' + fmtTime(ev.start) + ' | ' + ev.text.replace(/\|/g, '/') + ' |'); });
      s.push('');
      s.push('> 说明：上表步骤由画面中的操作提示标签自动切分，标签文字为 OCR 清洗结果，可能有个别形近字误差；具体操作要领与规范要求需人工补充。');
    } else {
      s.push('| — | — | 未识别到操作提示标签，待人工对照视频补充操作流程 |'); s.push('');
      s.push('> 说明：本视频未能识别到画面中的操作提示标签，上表仅保留占位行；请人工对照视频逐项补充步骤与时间点。');
    }
    s.push('');
    s.push('## 三、视频 PPT / 画面文字摘录'); s.push('');
    if (slides.length){
      slides.forEach(function(sl, i){
        s.push('### ' + (i + 1) + '. ' + fmtTime(sl.start) + '–' + fmtTime(sl.end) + '（' + (sl.category || '其它') + '）'); s.push('');
        var lines = sl.lines || [];
        if (lines.length) lines.forEach(function(ln){ s.push('- ' + String(ln.text || '').replace(/\|/g, '/')); });
        else s.push('- （该块无聚合文字）');
        s.push('');
      });
    } else { s.push('未识别到明显的 PPT/画面文字。'); s.push(''); }
    s.push('## 四、质量缺口与待人工补充'); s.push('');
    var warns = reviewWarnText(review);
    if (warns.length) warns.forEach(function(w){ s.push('- ' + w); });
    else s.push('- 自动解析未记录额外缺口，但通用草稿的规范性内容仍需人工补充。');
    s.push('- 需人工补充章节：操作目的、适用范围、操作前评估、用物准备（若未自动识别）、注意事项、关键要点与易错点、并发症预防与处理、评分细则（单项分值与扣分标准）。');
    s.push(''); s.push('## 五、来源与限制'); s.push('');
    s.push('- 来源：' + sourceDesc + '；视频《' + videoTitle + '》（' + durTxt + '）。');
    s.push('- 解析方式：浏览器内置 Tesseract.js 逐帧识别，操作标签多帧聚合，PPT 文字按相似度分块并聚合；时间轴：' + calibDesc + '。');
    s.push('- 本文档由 sopgen 网页版（浏览器静态版）于 ' + dateTxt + ' 自动生成，仅为通用解析草稿。');
    s.push('');
    var sopMd = s.join('\n');

    var byPhase = {0:[],1:[],2:[],3:[]};
    events.forEach(function(ev){ byPhase[phaseOf(ev.text)].push(ev); });
    var r = [];
    r.push('# ' + title + '操作评分标准（考生练习版·自动草稿）'); r.push('');
    r.push('**依据**：' + sourceDesc + ' 视频《' + videoTitle + '》(' + fmtTime(info.total_sec) + ') 自动解析  ');
    r.push('**适用对象**：参加' + title + '操作考核的护理人员（考生）  ');
    r.push('**解析日期**：' + dateTxt); r.push('');
    r.push('> 使用说明：本评分标准为 sopgen 通用自动草稿。分值框架为练习模板建议（操作前准备20分、评估与核对20分、操作过程40分、操作后处理20分，合计100分）；各步骤的单项标准分、操作要求（得分点）与扣分细则需由带教老师依据本院规范人工补充。视频中未展示官方评分表，正式考核以所在医院/科室下发的评分表和考官判定为准。表中“视频时间点”可用于回看视频对应片段。'); r.push('');
    r.push('---'); r.push('');
    r.push('## 一、考试流程速览'); r.push('');
    r.push('| 阶段 | 包含环节（自动归类，需人工核对） | 视频时间点 |'); r.push('|---|---|---|');
    PHASES.forEach(function(ph, pi){
      var evs = byPhase[pi];
      if (evs.length){
        var names = evs.map(function(e){ return e.text; }).join('→');
        var t0 = Math.min.apply(null, evs.map(function(e){return e.start;}));
        var t1 = Math.max.apply(null, evs.map(function(e){return e.end;}));
        r.push('| ' + ph[1] + ' | ' + names.replace(/\|/g, '/') + ' | ' + fmtTime(t0) + '–' + fmtTime(t1) + ' |');
      } else r.push('| ' + ph[1] + ' | — | — |');
    });
    r.push(''); r.push('> 说明：阶段归类按标签关键词自动完成，仅作练习框架；请人工核对每个步骤所属阶段是否合理。'); r.push('');
    r.push('## 二、评分标准总表（满分100分）'); r.push('');
    PHASES.forEach(function(ph, pi){
      r.push('### ' + ph[0] + '（' + ph[2] + '分）'); r.push('');
      r.push('| 序号 | 考核内容 | 标准分 | 操作要求（得分点） | 扣分细则 | 视频时间点 |');
      r.push('|---|---|---|---|---|---|');
      var evs = byPhase[pi];
      if (evs.length){
        evs.forEach(function(ev, j){
          r.push('| ' + (pi + 1) + '.' + (j + 1) + ' | ' + ev.text.replace(/\|/g, '/') + ' | ____ | （请依据视频与本院规范补充操作要求） | （请补充扣分标准） | ' + fmtTime(ev.start) + ' |');
        });
      } else r.push('| ' + (pi + 1) + '.1 | （未自动识别到本阶段步骤，请人工补充） | ____ | （请补充） | （请补充） | — |');
      r.push('');
    });
    r.push('**分值合计**'); r.push('');
    r.push('| 项目 | 分值 |'); r.push('|---|---|');
    PHASES.forEach(function(ph){ r.push('| ' + ph[1] + ' | ' + ph[2] + ' |'); });
    r.push('| **合计** | **100** |'); r.push('');
    r.push('## 三、评分规则与合格标准（练习建议，需人工确认）'); r.push('');
    r.push('1. 计分方法：满分100分，采用扣分制；各单项扣完为止，不出现负分；未完成的操作不得分。');
    r.push('2. 各阶段内的单项标准分需由带教老师依据本院评分标准分配，并保证各阶段单项分值之和等于该阶段分值（20/20/40/20）。');
    r.push('3. 关键项与一票否决项、时间要求与合格线请按所在医院规定补充。'); r.push('');
    r.push('## 四、考生练习方法（通用建议）'); r.push('');
    r.push('1. 对照“视频时间点”回看每个操作环节，把画面标签与本院规范核对后，在“操作要求”列入得分点。');
    r.push('2. 由同伴按补充完整后的评分表逐项打分，记录失分原因，针对薄弱环节重复练习。');
    r.push('3. 完整流程计时模拟，重点检查核对、无菌、查对、职业防护与操作后处理等关键环节。'); r.push('');
    r.push('## 五、打印用空白评分记录表'); r.push('');
    r.push('**考生姓名**：____________　**考核日期**：____________　**考官/评分人**：____________'); r.push('');
    r.push('| 项目 | 标准分 | 扣分 | 得分 | 主要失分原因 |'); r.push('|---|---|---|---|---|');
    PHASES.forEach(function(ph){ r.push('| ' + ph[1] + ' | ' + ph[2] + ' |  |  |  |'); });
    r.push('| **合计** | **100** |  |  |  |'); r.push('');
    r.push('**关键项失误记录**：  '); r.push('______________________________________________________________________________  ');
    r.push('**评语与改进建议**：  '); r.push('______________________________________________________________________________');
    return {sop_md:sopMd, rubric_md:r.join('\n'), title:title, profile_id:null};
  }

  function renderMaterialsTable(mat){
    var up = (mat && mat['上层']) || [], lo = (mat && mat['下层']) || [];
    return ['| 位置 | 物品 |', '|---|---|', '| 治疗车上层 | ' + (up.length ? up.join('、') : '—') + ' |', '| 治疗车下层 | ' + (lo.length ? lo.join('、') : '—') + ' |'].join('\n');
  }
  function renderProfile(profile, templates, extraction, info, review){
    var slots = extraction.slots || {}, fallbacks = profile.fallbacks || {}, fallbacksUsed = [];
    var metaEx = extraction.meta || {}, metaFb = fallbacks.meta || {}, metaUse = {};
    [['operator','操作者'],['patient','标准化病人'],['teachers','指导老师']].forEach(function(p){
      var key = p[0], label = p[1];
      var val = metaEx[key] || metaFb[key];
      if (!metaEx[key] && metaFb[key]){ fallbacksUsed.push(label); review.add('warn','fallback_meta_' + key,'视频中未识别到' + label + '信息，使用模板兜底值（请核对）'); }
      metaUse[key] = val || '—';
      if (!val) review.add('warn','meta_missing_' + key,'缺少' + label + '信息（已渲染为—）');
    });
    var materials = extraction.materials, fbMaterials = fallbacks.materials;
    if (!materials){ materials = fbMaterials; if (materials){ fallbacksUsed.push('用物清单'); review.add('warn','fallback_materials','用物清单未从视频 PPT 完整识别，使用模板兜底内容（请核对）'); } else review.add('warn','materials_missing','用物清单缺失且无模板兜底（已渲染为—）'); }
    var notes = extraction.notes, fbNotes = fallbacks.notes;
    if (notes && fbNotes){
      var got = notes.join('').length, exp = fbNotes.join('').length;
      if (notes.length < fbNotes.length || (exp && got < 0.7 * exp)){ review.add('warn','fallback_notes','注意事项从视频 PPT 识别不完整（' + notes.length + ' 条，兜底 ' + fbNotes.length + ' 条），使用模板兜底内容（请核对）'); notes = null; }
    }
    if (!notes){ notes = fbNotes; if (notes){ fallbacksUsed.push('注意事项'); review.add('warn','fallback_notes','注意事项未从视频 PPT 完整识别，使用模板兜底内容（请核对）'); } else review.add('warn','notes_missing','注意事项缺失且无模板兜底（已渲染为—）'); }
    var caseText = extraction.case;
    if (!caseText){ caseText = fallbacks.case; if (caseText){ fallbacksUsed.push('开篇案例'); review.add('warn','fallback_case','开篇案例未从视频识别，使用模板兜底内容（请核对）'); } }
    var displayTitle = profile.display_title || profile.id || info.type || '操作';
    var videoTitle = metaEx.video_title || profile.video_title || displayTitle;
    var dateTxt = info.date_display || todayText();
    var total = info.total_sec;
    if (total === null || total === undefined) review.add('warn','duration_missing','未获得视频总时长（已渲染为—）');
    var frames = info.frames || 0;
    var calibDesc = info.calib_desc || (info.calibrated ? ('播放器时间码分段校准（锚点 ' + (info.clock_anchors || 0) + ' 个）') : '采集/抽帧时间（未校准）');
    var fbTxt = fallbacksUsed.length ? ('其中' + fallbacksUsed.join('、') + '未能在视频中完整识别，使用了模板兜底内容并在解析质量报告中标注，请核对；') : '';
    var evidenceNote = '本文操作步骤、用物清单、注意事项由 sopgen 依据本次视频画面（操作提示标签、PPT 幻灯片）逐帧识别整理；视频时间点以' + calibDesc + '为准（个别时间点误差约 ±1 个抽帧间隔，约 ±' + Math.max(1, Math.ceil(Number(info.interval || 0.85))) + ' 秒）。' + fbTxt;
    var parseSummary = '对视频逐帧抓取画面（共 ' + frames + ' 帧），使用浏览器内置 Tesseract.js OCR 识别操作提示标签及 PPT 文字并经多帧聚合与形近字修正；时间轴采用' + calibDesc + '；缺失环节已在解析质量报告中列出，本文档由 sopgen 网页版（浏览器静态版）于 ' + dateTxt + ' 自动生成。';
    var metaStaff = '**操作者**：' + metaUse.operator + '　**标准化病人**：' + metaUse.patient + '　**指导老师**：' + metaUse.teachers;
    var metaStaffPlain = '操作者' + metaUse.operator + '；标准化病人' + metaUse.patient + '；指导老师' + metaUse.teachers;
    var materialsTable = materials ? renderMaterialsTable(materials) : '| 位置 | 物品 |\n|---|---|\n| 治疗车上层 | — |\n| 治疗车下层 | — |';
    var notesList = notes ? notes.map(function(n, i){ return (i + 1) + '. ' + String(n).trim(); }).join('\n') : '—';
    var simple = {
      title: displayTitle, video_title: videoTitle, date: dateTxt,
      duration: fmtDuration(total), duration_clock: fmtTime(total),
      meta_staff: metaStaff, meta_staff_plain: metaStaffPlain,
      source_path: profile.source_path || '—', source_desc: info.source_desc || '—',
      case_text: caseText || '—', materials_table: materialsTable, notes_list: notesList,
      evidence_note: evidenceNote, parse_summary: parseSummary,
      video_info_line: '视频信息：' + fmtTime(total) + '；' + (profile.source_path || '—') + '。操作者' + metaUse.operator + '；标准化病人' + metaUse.patient + '；指导老师' + metaUse.teachers
    };
    var missingSlots = [];
    function slot(name){
      var s = slots[name];
      if (!s){ if (missingSlots.indexOf(name) < 0) missingSlots.push(name); return null; }
      return s;
    }
    function valT(name){ var s = slot(name); return s ? fmtTime(s.start) : '—'; }
    function valTr(name){ var s = slot(name); if (!s) return '—'; var a = fmtTime(s.start); return (Number(s.end || s.start) - Number(s.start) >= 1) ? (a + '–' + fmtTime(s.end)) : a; }
    function valTs(names){ var parts = names.map(function(n){ return valT(n.trim()); }); return parts.length ? parts.join(' / ') : '—'; }
    function valRange(names){
      names = names.map(function(n){ return n.trim(); }).filter(Boolean);
      if (names.length < 2) return names.length ? valT(names[0]) : '—';
      var a = slot(names[0]), b = slot(names[names.length - 1]);
      return (a && b) ? (fmtTime(a.start) + '–' + fmtTime(b.start)) : '—';
    }
    function renderTemplate(tpl){
      return String(tpl || '').replace(/\{\{\s*([a-z_]+)(?::([^}]+))?\s*\}\}/g, function(m, kind, arg){
        if (kind === 't') return valT((arg || '').trim());
        if (kind === 'tr') return valTr((arg || '').trim());
        if (kind === 'ts') return valTs((arg || '').split('+'));
        if (kind === 'range') return valRange((arg || '').split('+'));
        if (arg === undefined && Object.prototype.hasOwnProperty.call(simple, kind)) return String(simple[kind]);
        return m;
      });
    }
    var sopMd = renderTemplate(templates.sop);
    var rubricMd = renderTemplate(templates.rubric);
    if (missingSlots.length) review.add('warn','slot_missing','模板时间槽未在视频中匹配到（已渲染为—）：' + missingSlots.join('、'));
    var leftovers = (sopMd + rubricMd).match(/\{\{[^}]*\}\}/g) || [];
    if (leftovers.length) review.add('error','unresolved_placeholders','存在未替换的占位符：' + Array.from(new Set(leftovers)).join('、'));
    return {sop_md:sopMd, rubric_md:rubricMd, title:displayTitle, profile_id:profile.id, missing_slots:missingSlots, fallbacks_used:fallbacksUsed, slots:slots, meta_used:metaUse, materials_used:materials, notes_used:notes, case_used:caseText};
  }

  function collectLines(data){
    var out = [];
    function add(l, bbox){
      var bb = bbox || (l && (l.bbox || l)) || {};
      var text = (l && (l.text || l.raw)) || '';
      if (!text) return;
      var x0 = Number(bb.x0 !== undefined ? bb.x0 : (bb.x !== undefined ? bb.x : 0));
      var y0 = Number(bb.y0 !== undefined ? bb.y0 : (bb.y !== undefined ? bb.y : 0));
      var x1 = Number(bb.x1 !== undefined ? bb.x1 : x0 + Number(bb.w || 0));
      var y1 = Number(bb.y1 !== undefined ? bb.y1 : y0 + Number(bb.h || 0));
      out.push({text:text, x:x0, y:y0, w:Math.max(0, x1 - x0), h:Math.max(0, y1 - y0), conf:(l && l.confidence) || 0});
    }
    if (Array.isArray(data.lines)){
      data.lines.forEach(function(l){ add(l, l.bbox); });
    } else if (Array.isArray(data.blocks)){
      data.blocks.forEach(function(b){
        (b.paragraphs || []).forEach(function(p){
          (p.lines || []).forEach(function(l){ add(l, l.bbox); });
        });
      });
    }
    if (!out.length && data.text){
      String(data.text).split(/\r?\n/).forEach(function(t, i){
        if (t.trim()) out.push({text:t.trim(), x:0, y:0.5, w:0, h:0, conf:0});
      });
    }
    return out;
  }
  function seekTo(video, t){
    return new Promise(function(resolve){
      var done = false, timer = null;
      function finish(){
        if (done) return; done = true;
        video.removeEventListener('seeked', finish);
        if (timer) clearTimeout(timer);
        resolve();
      }
      video.addEventListener('seeked', finish);
      timer = setTimeout(finish, 6000);
      try { video.currentTime = Math.max(0, Math.min(t, Math.max(0, video.duration - 0.05))); }
      catch(e){ finish(); }
    });
  }
  async function extractAndParse(file, options){
    options = options || {};
    var profile = options.profile || null;
    var templates = options.templates || {};
    var interval = Math.max(0.2, Number(options.interval || 0.85));
    var maxWidth = Math.max(480, Math.min(1920, Number(options.maxWidth || 1280)));
    var onProgress = options.onProgress || function(){};
    var url = URL.createObjectURL(file);
    var video = document.createElement('video');
    video.preload = 'auto'; video.muted = true; video.playsInline = true; video.src = url;
    var worker = null;
    try {
      onProgress({stage:'probe', percent:1, message:'读取视频信息'});
      await new Promise(function(resolve, reject){
        var done = false;
        function ok(){ if (done) return; done = true; resolve(); }
        video.addEventListener('loadedmetadata', ok);
        video.addEventListener('loadeddata', ok);
        video.addEventListener('error', function(){ if (!done){ done = true; reject(new Error('无法读取视频，请确认文件为常见 MP4 / MOV / WebM 格式')); } });
        setTimeout(ok, 8000);
      });
      var duration = Number(video.duration);
      if (!isFinite(duration) || duration <= 0){
        throw new Error('无法获得视频时长，可能需要先转换为常用 MP4 格式（部分浏览器录制的 WebM 缺少时长）');
      }
      video.currentTime = 0;
      var times = [];
      for (var t = 0; t < duration; t += interval) times.push(t);
      if (!times.length) times.push(0);
      if (times[times.length - 1] < duration - interval * 0.4 && duration > 0) times.push(Math.max(0, duration - 0.1));
      var vw = video.videoWidth || 1280, vh = video.videoHeight || 720;
      var tw = Math.min(vw, maxWidth), th = Math.max(2, Math.round(vh * tw / vw));
      var canvas = document.createElement('canvas');
      canvas.width = tw; canvas.height = th;
      var ctx = canvas.getContext('2d', {willReadFrequently:true});
      onProgress({stage:'ocr-init', percent:3, message:'加载中文 OCR 模型（首次约 5–15 秒）'});
      var base = new URL('.', location.href).href;
      worker = await Tesseract.createWorker(['chi_sim', 'eng'], 1, {
        workerPath: base + 'vendor/tesseract/worker.min.js',
        corePath: base + 'vendor/tesseract/core',
        langPath: base + 'vendor/tesseract/lang',
        gzip: true,
        logger: function(m){
          if (m && m.status === 'recognizing text') return;
          if (m && m.status){
            var pct = 3 + Math.round((Number(m.progress || 0)) * 7);
            if (options.onModelProgress) options.onModelProgress(pct, m.status);
          }
        }
      });
      await worker.setParameters({ preserve_interword_spaces: '1' });
      var rawFrames = [], ocrOk = 0, ocrFailed = 0;
      for (var fi = 0; fi < times.length; fi++){
        var tt = times[fi];
        if (fi === 0){ await seekTo(video, 0); }
        else { await seekTo(video, tt); }
        ctx.drawImage(video, 0, 0, tw, th);
        var percent = 10 + Math.round((fi / times.length) * 78);
        onProgress({stage:'ocr', percent:percent, message:'识别画面 ' + (fi + 1) + ' / ' + times.length + '（' + fmtTime(tt) + '）'});
        var lines = [], errMsg = null;
        try {
          var res = await worker.recognize(canvas, {}, {blocks:true, text:false});
          lines = collectLines(res && res.data ? res.data : res);
          ocrOk++;
        } catch(e){
          ocrFailed++; errMsg = String((e && e.message) || e);
        }
        rawFrames.push({idx:fi, time:tt, width:tw, height:th, lines:lines, error:errMsg});
        if (fi % 3 === 0) await new Promise(function(r){ setTimeout(r, 0); });
      }
      onProgress({stage:'analyze', percent:88, message:'清洗文字并分析时间轴'});
      var fixes = compileFixes(profile && profile.ocr_fixes);
      var pats = (profile && profile.label_patterns) || DEFAULT_LABEL_PATTERNS;
      var labelRe;
      try { labelRe = new RegExp(pats.map(function(p){ return '(?:' + p + ')'; }).join('|')); }
      catch(e){ labelRe = new RegExp(DEFAULT_LABEL_PATTERNS.join('|')); }
      var vocab = buildLabelVocab(profile, pats, DEFAULT_LABEL_PATTERNS, fixes);
      var frames = rawFrames.map(function(f){ return classifyFrame(f, fixes, labelRe, vocab); });
      var meta = extractMeta(frames);
      var events = extractEvents(frames);
      var slides = extractSlides(frames);
      var extraction = {
        meta: meta, events: events, slides: slides,
        materials: extractMaterials(slides), notes: extractNotes(slides), case: extractCase(slides),
        slots: {}
      };
      var dateDisplay = options.dateDisplay || todayText();
      var sourceDesc = '浏览器上传视频《' + (file.name || '视频') + '》';
      var anchors = 0;
      frames.forEach(function(f){ if (f.clock_raw && CLOCK_RE.test(f.clock_raw)) anchors++; });
      var info = {
        source_desc: sourceDesc, total_sec: duration, frames: times.length,
        ocr_ok: ocrOk, ocr_failed: ocrFailed, date_display: dateDisplay,
        calibrated: anchors >= 2, clock_anchors: anchors, max_anchor_gap_s: 0,
        calib_desc: '浏览器按视频时间点定位（抽帧间隔 ' + interval + ' 秒）', interval: interval
      };
      var review = makeReview();
      var rendered;
      if (profile){
        extraction.slots = matchSlots(profile.time_slots || {}, events, slides, fixes);
        rendered = renderProfile(profile, templates, extraction, info, review);
      } else {
        rendered = renderGeneric(options.opType || deriveOpType(file.name || '', meta.video_title), extraction, info, review);
      }
      var slotsTotal = profile ? Object.keys(profile.time_slots || {}).length : 0;
      var slotsMatched = profile ? Object.keys(extraction.slots).filter(function(k){ return !!extraction.slots[k]; }).length : 0;
      var missingSlots = rendered.missing_slots || [];
      var fallbacks = rendered.fallbacks_used || [];
      var warns = review.items.filter(function(it){ return it.level === 'warn' || it.level === 'error'; });
      var q = [];
      q.push('# 解析质量报告'); q.push('');
      q.push('- 生成方式：sopgen 网页版（浏览器静态版，Tesseract.js OCR + docx.js 生成）');
      q.push('- 解析时间：' + new Date().toLocaleString('zh-CN'));
      q.push('- 来源：' + sourceDesc);
      q.push('- 视频时长：' + fmtDuration(duration));
      q.push('- 抽帧：' + times.length + ' 帧，间隔 ' + interval + ' 秒；OCR 成功 ' + ocrOk + ' / 失败 ' + ocrFailed);
      q.push('- 时间轴：' + info.calib_desc + '；检测到播放器时钟文本的帧 ' + anchors + ' 个');
      q.push('- 模板：' + (profile ? (profile.display_title || profile.id) : '通用草稿'));
      if (profile) q.push('- 时间槽：已匹配 ' + slotsMatched + ' / ' + slotsTotal + '；缺失：' + (missingSlots.length ? missingSlots.join('、') : '无'));
      q.push('- 兜底内容：' + (fallbacks.length ? fallbacks.join('、') : '无'));
      q.push('- 识别到操作标签事件：' + events.length + ' 个；PPT/文字块：' + slides.length + ' 段');
      q.push('');
      q.push('## 提醒与缺口'); q.push('');
      if (warns.length) warns.forEach(function(it){ q.push('- [' + it.level + '][' + it.code + '] ' + it.message); });
      else q.push('- 自动解析未记录额外缺口，仍请人工核对医学内容与时间点。');
      q.push('');
      q.push('## 质量声明'); q.push('');
      q.push('- 浏览器版使用 Tesseract.js 中文模型，与 Windows 本机版使用的 Windows OCR 引擎不同，识别结果可能存在差异，请以人工复核为准。');
      q.push('- 操作步骤时间来自画面标签的自动匹配；未匹配到的环节渲染为“—”，不会编造时间。');
      q.push('- 正式培训考核请以所在医院制度与官方评分表为准。');
      var qualityMd = q.join('\n');
      var labelled = events.map(function(e){ return {text:e.text, start:e.start, end:e.end}; });
      onProgress({stage:'render', percent:96, message:'生成文档'});
      var result = {
        title: rendered.title || '操作', profile_id: rendered.profile_id || null,
        sop_md: rendered.sop_md, rubric_md: rendered.rubric_md, quality_md: qualityMd,
        metrics: {
          frames: times.length, ocr_ok: ocrOk, ocr_failed: ocrFailed,
          slots_total: slotsTotal, slots_matched: slotsMatched,
          missing_slots: missingSlots, fallbacks_used: fallbacks,
          clock_anchors: anchors, calibrated: anchors >= 2,
          labels: labelled.length, slides: slides.length
        },
        events: labelled, warnings: warns.map(function(it){ return '[' + it.level + '] ' + it.message; }),
        raw: {meta: meta, events: events, slides: slides, frames: frames}
      };
      onProgress({stage:'done', percent:100, message:'完成'});
      return result;
    } finally {
      try { video.pause(); } catch(e){}
      try { video.removeAttribute('src'); video.load(); } catch(e){}
      URL.revokeObjectURL(url);
      if (worker) { try { await worker.terminate(); } catch(e){} }
    }
  }
  function deriveOpType(filename, videoTitle){
    var s = videoTitle || filename || '';
    s = s.replace(/\.(mp4|mov|avi|mkv|webm)$/i, '');
    s = s.replace(/[（(](考试版|培训版|教学版|版)[）)]?\s*$/g, '');
    return s.trim() || '未命名操作';
  }

  window.SopgenPipeline = {
    extractAndParse: extractAndParse,
    fmtTime: fmtTime,
    fmtDuration: fmtDuration,
    normalizeKey: normalizeKey,
    compileFixes: compileFixes,
    _internal: {extractEvents:extractEvents, extractSlides:extractSlides, matchSlots:matchSlots, extractMeta:extractMeta}
  };
})();