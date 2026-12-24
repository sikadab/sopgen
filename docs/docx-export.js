(function(){
  'use strict';

  function inlineRuns(text, opts){
    opts = opts || {};
    var s = String(text === null || text === undefined ? '' : text).replace(/<br\s*\/?>/gi, ' ');
    var out = [];
    var re = /\*\*([^*]+)\*\*/g, last = 0, m;
    while ((m = re.exec(s))){
      if (m.index > last) out.push(makeRun(s.slice(last, m.index), false, opts));
      out.push(makeRun(m[1], true, opts));
      last = m.index + m[0].length;
    }
    if (last < s.length) out.push(makeRun(s.slice(last), false, opts));
    if (!out.length) out.push(makeRun('', false, opts));
    return out;
  }
  function makeRun(text, bold, opts){
    return new docx.TextRun({
      text: text.replace(/\s+$/g, ' '),
      bold: !!bold || !!opts.bold,
      italics: !!opts.italic,
      color: opts.color || undefined,
      font: 'Microsoft YaHei',
      size: opts.size || 21
    });
  }
  function parseTableRow(line){
    var s = line.trim();
    if (s.charAt(0) === '|') s = s.slice(1);
    if (s.charAt(s.length - 1) === '|') s = s.slice(0, -1);
    return s.split('|').map(function(c){ return c.trim(); });
  }
  function isTableSep(line){
    return /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(line);
  }
  function makeTable(rows, headerCount){
    var tableRows = rows.map(function(cells, ri){
      var isHeader = ri < headerCount;
      var tr = [];
      var maxCols = Math.max.apply(null, rows.map(function(r){ return r.length; }));
      for (var ci = 0; ci < maxCols; ci++){
        var cellText = cells[ci] !== undefined ? cells[ci] : '';
        tr.push(new docx.TableCell({
          shading: isHeader ? {type: docx.ShadingType.CLEAR, fill: 'E8F3EF', color: 'auto'} : undefined,
          margins: {top: 60, bottom: 60, left: 90, right: 90},
          width: {size: Math.floor(100 / maxCols), type: docx.WidthType.PERCENTAGE},
          children: [new docx.Paragraph({
            spacing: {before: 0, after: 0, line: 260},
            children: inlineRuns(cellText, {bold: isHeader, size: 19})
          })]
        }));
      }
      return new docx.TableRow({children: tr, tableHeader: isHeader});
    });
    return new docx.Table({
      rows: tableRows,
      width: {size: 100, type: docx.WidthType.PERCENTAGE},
      borders: {
        top: {style: docx.BorderStyle.SINGLE, size: 4, color: 'B7CAC3'},
        bottom: {style: docx.BorderStyle.SINGLE, size: 4, color: 'B7CAC3'},
        left: {style: docx.BorderStyle.SINGLE, size: 4, color: 'B7CAC3'},
        right: {style: docx.BorderStyle.SINGLE, size: 4, color: 'B7CAC3'},
        insideHorizontal: {style: docx.BorderStyle.SINGLE, size: 4, color: 'D5E1DC'},
        insideVertical: {style: docx.BorderStyle.SINGLE, size: 4, color: 'D5E1DC'}
      }
    });
  }
  function mdToDoc(md){
    var lines = String(md || '').replace(/\r\n?/g, '\n').split('\n');
    var children = [];
    var i = 0;
    while (i < lines.length){
      var line = lines[i];
      if (/^\s*\|/.test(line)){
        var tbl = [line];
        var j = i + 1;
        while (j < lines.length && /^\s*\|/.test(lines[j])){ tbl.push(lines[j]); j++; }
        var headerCount = 1;
        var rows = [];
        for (var k = 0; k < tbl.length; k++){
          if (isTableSep(tbl[k])) continue;
          rows.push(parseTableRow(tbl[k]));
        }
        if (rows.length){
          children.push(makeTable(rows, Math.min(headerCount, rows.length)));
          children.push(new docx.Paragraph({spacing:{before:120,after:60}, children:[]}));
        }
        i = j;
        continue;
      }
      var m;
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))){
        var level = Math.min(6, m[1].length);
        var heading = [docx.HeadingLevel.HEADING_1, docx.HeadingLevel.HEADING_2, docx.HeadingLevel.HEADING_3, docx.HeadingLevel.HEADING_4, docx.HeadingLevel.HEADING_5, docx.HeadingLevel.HEADING_6][level - 1];
        children.push(new docx.Paragraph({
          heading: heading,
          spacing: {before: level === 1 ? 120 : 220, after: 120},
          children: inlineRuns(m[2], {size: level === 1 ? 30 : (level === 2 ? 25 : 22), bold: true})
        }));
      } else if (/^\s*---+\s*$/.test(line) || /^\s*\*\*\*+\s*$/.test(line)){
        children.push(new docx.Paragraph({
          spacing: {before: 60, after: 60},
          border: {bottom: {style: docx.BorderStyle.SINGLE, size: 5, color: 'D5E1DC', space: 1}},
          children: []
        }));
      } else if ((m = line.match(/^\s*>\s?(.*)$/))){
        children.push(new docx.Paragraph({
          indent: {left: 360},
          spacing: {before: 60, after: 60, line: 300},
          shading: {type: docx.ShadingType.CLEAR, fill: 'F4F8F6', color: 'auto'},
          children: inlineRuns(m[1], {italic: true, color: '4D655F', size: 20})
        }));
      } else if ((m = line.match(/^\s*[-*+]\s+(.*)$/))){
        children.push(new docx.Paragraph({
          bullet: {level: 0},
          spacing: {before: 30, after: 30, line: 300},
          children: inlineRuns(m[1])
        }));
      } else if ((m = line.match(/^\s*(\d+)[.)]\s+(.*)$/))){
        children.push(new docx.Paragraph({
          indent: {left: 300},
          spacing: {before: 30, after: 30, line: 300},
          children: inlineRuns(m[1] + '. ' + m[2])
        }));
      } else if (/^\s*$/.test(line)){
        children.push(new docx.Paragraph({spacing:{before:0, after:80}, children:[]}));
      } else {
        children.push(new docx.Paragraph({
          spacing: {before: 40, after: 40, line: 310},
          children: inlineRuns(line)
        }));
      }
      i++;
    }
    return new docx.Document({
      creator: 'sopgen 网页版',
      title: 'sopgen 文档',
      styles: {
        default: {
          document: {
            run: {font: 'Microsoft YaHei', size: 21},
            paragraph: {spacing: {line: 310}}
          }
        }
      },
      sections: [{
        properties: {
          page: {
            margin: {top: 1000, right: 900, bottom: 900, left: 900}
          }
        },
        children: children
      }]
    });
  }
  async function mdToBlob(md){
    if (!window.docx || typeof window.docx.Document !== 'function'){
      throw new Error('docx.js 未加载，无法生成 Word 文档');
    }
    var doc = mdToDoc(md);
    return await window.docx.Packer.toBlob(doc);
  }
  function safeName(name){
    return String(name || '文档').replace(/[\\/:*?"<>|]/g, '_').replace(/\s+/g, ' ').trim().slice(0, 80) || '文档';
  }
  window.SopgenDocx = {mdToDoc:mdToDoc, mdToBlob:mdToBlob, safeName:safeName};
})();